"""Fetch an immutable public snapshot and parse GitHub's per-file hunks."""

import base64
import re
from dataclasses import replace

from .network import request
from .types import Change, CheckError, Pull, Snapshot

README_LIMIT = 64 * 1024
PATCH_LIMIT = 96 * 1024
MAX_FILES = 100
HUNK = re.compile(r"^@@ -(\d{1,10})(?:,(\d{1,10}))? \+(\d{1,10})(?:,(\d{1,10}))? @@.*$")
SHA = re.compile("[0-9a-f]{40}")


def readme_lines(raw: bytes):
    if len(raw) > README_LIMIT:
        raise CheckError("readme_size", "Root README exceeds 64 KiB.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        raise CheckError("readme_encoding", "Root README must use UTF-8.") from None
    if "\x00" in text or not text.strip():
        raise CheckError("readme_empty", "The root README is empty or binary.")
    return tuple(text.replace("\r\n", "\n").removesuffix("\n").split("\n"))


def root_readme(entries):
    for name in ("readme.md", "readme.rst", "readme.txt", "readme"):
        found = [item for item in entries if item["path"].lower() == name]
        if not found:
            continue
        if len(found) != 1 or found[0]["mode"] not in ("100644", "100755"):
            raise CheckError("readme_type", "Expected one regular root README file.")
        if found[0].get("size", 0) > README_LIMIT:
            raise CheckError("readme_size", "Root README exceeds 64 KiB.")
        return found[0]
    raise CheckError("no_readme", "No supported root README at the PR head.")


def parse_hunk(rows, file, previous, number):
    match = HUNK.fullmatch(rows[0])
    if not match:
        raise ValueError
    old, left, new, right = [int(v) if v is not None else 1 for v in match.groups()]
    old_end, new_end = old + left, new + right
    changes = []
    for row in rows[1:]:
        if row == "\\ No newline at end of file":
            continue
        prefix = row[:1]
        if prefix not in ("+", "-", " "):
            raise ValueError
        if prefix == "-":
            changes.append(Change("", previous, "removed", old, row[1:], number))
        if prefix == "+":
            changes.append(Change("", file, "added", new, row[1:], number))
        old += prefix != "+"
        new += prefix != "-"
    if old != old_end or new != new_end or any(c.line < 1 for c in changes):
        raise ValueError
    return changes


def parse_files(files, total, readme, budget=PATCH_LIMIT):
    """Keep whole, validated hunks only. Missing patches always affect coverage."""
    changes, notes = [], []
    complete = hunk = 0
    in_scope = total
    seen = set()
    if total > len(files):
        notes.append(f"{total - len(files)} changed files were not retrieved.")
    if len(files) > total:
        raise CheckError("snapshot_changed", "File count changed. Retry the check.")
    for item in files:
        name = item["filename"]
        if not name or name in seen:
            raise CheckError("invalid_files", "Invalid or duplicate GitHub file entry.")
        seen.add(name)
        if name == readme:
            in_scope -= 1
            continue
        patch = item.get("patch")
        if not patch:
            notes.append(f"{name}: no text patch available.")
            continue
        groups = re.split(r"(?m)(?=^@@ -)", patch.removesuffix("\n"))
        accepted, intact = [], True
        for group in filter(None, groups):
            size = len(group.encode("utf-8"))
            if size > budget:
                intact = False
                continue
            hunk += 1
            try:
                rows = parse_hunk(
                    group.removesuffix("\n").split("\n"),
                    name,
                    item.get("previous_filename", name),
                    hunk,
                )
            except ValueError:
                intact = False
                continue
            budget -= size
            accepted.extend(rows)
        added = sum(c.side == "added" for c in accepted)
        if (
            not intact
            or not accepted
            or added != item["additions"]
            or len(accepted) - added != item["deletions"]
        ):
            notes.append(f"{name}: missing, oversized or incomplete hunks.")
        else:
            complete += 1
        for c in accepted:
            changes.append(replace(c, id=f"C{len(changes) + 1}"))
    if not changes and in_scope:
        raise CheckError(
            "no_patch", "No complete code hunks available. Coverage is incomplete."
        )
    return tuple(changes), in_scope, complete, tuple(notes)


def _sha(value):
    if not isinstance(value, str) or not SHA.fullmatch(value):
        raise CheckError(
            "github_format", "GitHub did not supply a valid commit or tree ID."
        )
    return value


def _identity(pr, pull):
    for side in ("base", "head"):
        repo = pr[side]["repo"]
        if (
            not repo
            or repo.get("private") is not False
            or repo.get("visibility") != "public"
        ):
            raise CheckError(
                "repository_unavailable",
                "Both repositories must be public and accessible.",
            )
        Pull.parse(f"https://github.com/{repo['full_name']}/pull/1")
    if (
        pr["base"]["repo"]["full_name"].lower() != pull.repository.lower()
        or pr["number"] != pull.number
    ):
        raise CheckError("wrong_pr", "GitHub returned a different pull request.")
    return (
        _sha(pr["base"]["sha"]),
        _sha(pr["head"]["sha"]),
        pr["head"]["repo"]["full_name"],
        pr["changed_files"],
    )


async def fetch(pull: Pull, token, progress):
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = "Bearer " + token

    async def get(path):
        return await request("https://api.github.com/repos/" + path, headers)

    path = f"{pull.repository}/pulls/{pull.number}"
    try:
        if progress:
            progress("fetching_pr")
        first = _identity(await get(path), pull)
        base, head, repo, total = first
        if type(total) is not int or total < 0:
            raise ValueError
        if progress:
            progress("reading_readme")
        commit = await get(f"{repo}/git/commits/{head}")
        tree = await get(f"{repo}/git/trees/{_sha(commit['tree']['sha'])}")
        if tree.get("truncated"):
            raise CheckError("tree_size", "The root listing is incomplete.")
        entry = root_readme(tree["tree"])
        blob = await get(f"{repo}/git/blobs/{_sha(entry['sha'])}")
        if blob["encoding"] != "base64" or blob.get("truncated"):
            raise CheckError("readme_encoding", "Could not retrieve the full README.")
        raw = base64.b64decode("".join(blob["content"].split()), validate=True)
        lines = readme_lines(raw)
        if progress:
            progress("reading_diff")
        files = []
        for start in range(0, min(total, MAX_FILES), 25):
            page = await get(f"{path}/files?per_page=25&page={1 + start // 25}")
            if not isinstance(page, list):
                raise ValueError
            files.extend(page)
            if len(page) < 25:
                break
        if _identity(await get(path), pull) != first:
            raise CheckError(
                "snapshot_changed", "PR changed during retrieval. Run a new check."
            )
        parsed = parse_files(files, total, entry["path"])
        return Snapshot(pull, base, head, entry["path"], lines, *parsed)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        raise CheckError(
            "github_format", "GitHub returned incomplete snapshot data."
        ) from None

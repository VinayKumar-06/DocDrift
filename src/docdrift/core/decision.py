"""Deterministic evidence matching and final authority over model proposals."""

from collections import defaultdict
from dataclasses import asdict
import json
import re

from .types import Change, CheckError, Finding, Hint, Snapshot

TOKEN = re.compile(r"--[a-zA-Z][\w-]*|[a-zA-Z_][\w-]*|\d+|[^\w\s]|\w+")
ENV = re.compile(r"[A-Z][A-Z0-9_]{2,}")
PORT = re.compile(r"(?i)\b(?:[\w-]*port|listen|localhost|127\.0\.0\.1)\b")
FIELDS = {
    "line",
    "original",
    "suggestion",
    "reason",
    "evidence_file",
    "evidence_id",
    "confidence",
}
RANK = {"high": 0, "medium": 1, "low": 2}
MAX_HINTS = 300
PIN = (
    r"(?P<package>[a-zA-Z0-9](?:[a-zA-Z0-9_.-]*[a-zA-Z0-9])?)"
    r"==(?P<version>[0-9]+(?:\.[0-9]+)*)"
)
REQUIREMENTS_FILE = re.compile(r"requirements(?:[-_.][a-zA-Z0-9_.-]+)?\.txt")
REQUIREMENT_PIN = re.compile(rf"[ \t]*{PIN}(?:[ \t]+#[^\n]*)?[ \t]*")
PIP_COMMAND = re.compile(
    rf"(?:^[ \t]*(?:\$[ \t]+)?|`)(?:python3?[ \t]+-m[ \t]+)?"
    rf"pip[ \t]+install[ \t]+{PIN}(?=[ \t]*(?:`|$))"
)


def category(text, token=""):
    if token.isdigit() and PORT.search(text):
        return "port"
    if ENV.fullmatch(token) and (
        ("_" in token) or re.search(r"(?i)env|export|=", text)
    ):
        return "environment"
    if re.search(
        r"(?i)\b(GET|PUT|POST|PATCH|DELETE)\s+/|/api/|\b(route|endpoint)\b", text
    ):
        return "endpoint"
    if re.search(
        r"(?i)\b(npm|pip|pnpm|yarn|cargo|python3?|docker|scripts)\b|--[a-z]", text
    ):
        return "command"
    return "example" if "`" in text else "other"


def _tokens(text):
    return [m.group() for m in TOKEN.finditer(text)]


def _spans(text):
    return [
        m
        for m in TOKEN.finditer(text)
        if m.group()[0].isalnum() or m.group().startswith(("_", "--"))
    ]


def _requirement_pin(change: Change):
    name = change.file.rsplit("/", 1)[-1]
    if len(change.text) <= 1500 and REQUIREMENTS_FILE.fullmatch(name):
        return REQUIREMENT_PIN.fullmatch(change.text)
    return None


def _pip_pin_update(line: str, old: Change, new: Change):
    """Only transfer an exact version between matching package names."""
    if (
        old.file != new.file or old.hunk != new.hunk
        or (old.side, new.side) != ("removed", "added")
    ):
        return None
    before, after = _requirement_pin(old), _requirement_pin(new)
    if not before or not after:
        return None
    commands = list(PIP_COMMAND.finditer(line))
    if len(commands) != 1:
        return None
    doc = commands[0]
    if (doc["package"], doc["version"]) != (before["package"], before["version"]):
        return None
    if after["package"] != before["package"] or after["version"] == before["version"]:
        return None
    start, end = doc.span("version")
    return line[:start] + after["version"] + line[end:]


def _pip_pin_hints(snapshot: Snapshot):
    docs = defaultdict(list)
    for n, line in enumerate(snapshot.lines, 1):
        if len(line) <= 2000:
            commands = list(PIP_COMMAND.finditer(line))
            if len(commands) == 1:
                doc = commands[0]
                docs[(doc["package"], doc["version"])].append((n, line))
    if not docs:
        return []

    pairs = defaultdict(lambda: {"removed": [], "added": []})
    added_pins = set()
    for change in snapshot.changes:
        if pin := _requirement_pin(change):
            key = (change.file, change.hunk, pin["package"])
            pairs[key][change.side].append((change, pin["version"]))
            if change.side == "added":
                added_pins.add((pin["package"], pin["version"]))

    result = []
    for (_, _, package), sides in pairs.items():
        if len(sides["removed"]) != 1 or len(sides["added"]) != 1:
            continue
        old, version = sides["removed"][0]
        new, _ = sides["added"][0]
        if (package, version) in added_pins:
            continue
        for n, line in docs.get((package, version), ()):
            replacement = _pip_pin_update(line, old, new)
            if replacement is not None:
                result.append(Hint(n, old.id, new.id, "command", replacement))
                if len(result) >= MAX_HINTS:
                    return result
    return result


def hints(snapshot: Snapshot):
    """Match exact substitutions within a hunk, including whole pip version pins."""
    docs = defaultdict(list)
    for n, line in enumerate(snapshot.lines, 1):
        if len(line) <= 2000:
            for m in _spans(line):
                docs[m.group()].append((n, m.start(), m.end()))
    index = defaultdict(lambda: {"added": [], "removed": []})
    for change in snapshot.changes:
        if len(change.text) > 1500 or _requirement_pin(change):
            continue
        spans = _spans(change.text)
        if len(spans) > 60:
            continue
        for m in spans:
            key = (change.hunk, change.text[: m.start()], change.text[m.end() :])
            index[key][change.side].append((change, m.group()))
    result = _pip_pin_hints(snapshot)
    if len(result) >= MAX_HINTS:
        return tuple(result)
    work = 0
    for (_, before, after), sides in index.items():
        if len(sides["removed"]) != 1 or len(sides["added"]) != 1:
            continue
        old, a = sides["removed"][0]
        new, b = sides["added"][0]
        if a == b or not (before + after).strip():
            continue
        for n, start, end in docs.get(a, ()):
            work += 1
            if work > 20000 or len(result) >= MAX_HINTS:
                return tuple(result)
            line = snapshot.lines[n - 1]
            if b in _tokens(line) or line.count(a) != 1:
                continue
            kind = category(line + " " + old.text, a)
            if kind == "port":
                if not (
                    PORT.search(line)
                    and PORT.search(old.text)
                    and b.isdigit()
                    and 0 < int(b) <= 65535
                ):
                    continue
            elif kind == "environment":
                if not ENV.fullmatch(b):
                    continue
            elif kind == "command":
                if not (
                    a.startswith("--")
                    or re.search(r"\b(run|npm|yarn|pnpm|pip|cargo)\b", line)
                ):
                    continue
            elif kind == "endpoint":
                if "/" not in line or "/" not in old.text:
                    continue
            else:
                continue
            result.append(Hint(n, old.id, new.id, kind, line[:start] + b + line[end:]))
    return tuple(result)


def model_input(snapshot, matches, limit=262144):
    payload = {
        "readme": list(enumerate(snapshot.lines, 1)),
        "changes": [asdict(c) for c in snapshot.changes],
        "hints": [asdict(h) for h in matches],
    }

    def serialize():
        return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)

    text = serialize()
    if len(text.encode()) > limit:
        payload["hints"] = []
        text = serialize()
    if len(text.encode()) > limit:
        raise CheckError(
            "prompt_size", "Numbered input exceeds the configured model budget."
        )
    return text


def _safe(text):
    return (
        isinstance(text, str)
        and 0 < len(text) <= 2000
        and text.strip()
        and all(
            c == "\t"
            or (
                ord(c) >= 32
                and not 0xD800 <= ord(c) <= 0xDFFF
                and c not in "\x7f\u0085\u2028\u2029\u202e"
            )
            for c in text
        )
    )


def _high_scope(line, earlier, later, kind):
    """Require shared identifying context beyond a bare value for high confidence."""
    common = set(_tokens(earlier)) & set(_tokens(later)) & set(_tokens(line))
    if kind == "port":
        return any(PORT.fullmatch(v) for v in common)
    if kind == "environment":
        return bool(
            re.search(r"(?i)env|export|=", earlier)
            and re.search(r"(?i)env|export|=|\$", line)
        )
    if kind == "endpoint":
        return any(
            x.lower() in ("get", "post", "put", "delete", "patch", "api")
            for x in common
        )
    return any(x in common for x in ("npm", "yarn", "pnpm", "pip", "cargo", "docker"))


def _literal_scope(original, fix, change, changes):
    """Apply these constraints to all model proposals, including non-hint edits."""
    before, after = _tokens(original), _tokens(fix)
    if before == after:
        return False
    if len(before) != len(after):
        return True
    replacements = [(a, b) for a, b in zip(before, after) if a != b]
    for old, new in replacements:
        if new in before and (
            new.isdigit() or ENV.fullmatch(new) or new.startswith("--")
        ):
            return False
        if old.isdigit() and (PORT.search(original) or PORT.search(change.text)):
            if not (
                PORT.search(original)
                and PORT.search(change.text)
                and new.isdigit()
                and 0 < int(new) <= 65535
            ):
                return False

            def service_names(text):
                return {
                    v.lower()
                    for v in PORT.findall(text)
                    if v.lower().endswith("port") and v.lower() != "port"
                }

            doc, code = service_names(original), service_names(change.text)
            if doc and code and doc.isdisjoint(code):
                return False
        if len(replacements) == 1 and any(
            c.hunk == change.hunk and c.side == "added" and old in _tokens(c.text)
            for c in changes
        ):
            return False
    return True


def _candidate(item, snapshot, evidence, matches):
    if type(item) is not dict or set(item) != FIELDS:
        return None
    n = item["line"]
    if type(n) is not int or not 1 <= n <= len(snapshot.lines):
        return None
    if (
        not all(_safe(item[k]) for k in FIELDS - {"line"})
        or item["confidence"] not in RANK
    ):
        return None
    original = snapshot.lines[n - 1]
    change = evidence.get(item["evidence_id"])
    fix = item["suggestion"]
    if (
        original != item["original"]
        or original.strip() == fix.strip()
        or not change
        or change.file != item["evidence_file"]
        or not change.text.strip()
    ):
        return None
    linked = [m for m in matches if m.line == n and change.id in (m.added, m.removed)]
    if linked:
        exact = [m for m in linked if m.replacement == fix]
        if len(exact) != 1 or len({m.replacement for m in matches if m.line == n}) != 1:
            return None
        pair = exact[0]
        old, new = evidence[pair.removed], evidence[pair.added]
        exact_pin = _pip_pin_update(original, old, new) == fix
        if not exact_pin and not _literal_scope(original, fix, change, snapshot.changes):
            return None
        strong = exact_pin or _high_scope(original, old.text, new.text, pair.category)
        confidence = "high" if strong else "medium"
        return Finding(
            n,
            original,
            fix,
            item["reason"],
            confidence,
            pair.category,
            "paired_change",
            new,
            old,
        )

    if not _literal_scope(original, fix, change, snapshot.changes):
        return None

    # Less regular edits still need support for every new literal. A deletion
    # alone cannot justify inventing a replacement. Reject new markup and URLs.
    old_tokens, new_tokens = _tokens(original), _tokens(fix)
    if old_tokens == new_tokens or re.findall(r"https?://\S+", original) != re.findall(
        r"https?://\S+", fix
    ):
        return None
    prefix = 0
    while (
        prefix < min(len(old_tokens), len(new_tokens))
        and old_tokens[prefix] == new_tokens[prefix]
    ):
        prefix += 1
    while (
        len(old_tokens) > prefix
        and len(new_tokens) > prefix
        and old_tokens[-1] == new_tokens[-1]
    ):
        old_tokens.pop()
        new_tokens.pop()
    removed, added = old_tokens[prefix:], new_tokens[prefix:]
    if not removed or len(added) > 20 or len(removed) > 20:
        return None
    source = _tokens(change.text)
    if change.side == "removed":
        if (
            added
            or not _contains(source, removed)
            or any(
                c.side == "added" and _contains(_tokens(c.text), removed)
                for c in snapshot.changes
            )
        ):
            return None
        kind = category(original, removed[0])
        basis = "single_change"
    else:
        if not added or not _contains(source, added):
            return None
        support = [
            c
            for c in snapshot.changes
            if c.hunk == change.hunk
            and c.side == "removed"
            and _contains(_tokens(c.text), removed)
        ]
        if len(support) != 1 or _contains(source, removed):
            return None
        if any(x in added for x in (";", "|", "&", ">", "<", "$", "`", "\\")):
            return None
        kind = category(original + " " + change.text, removed[0])
        # Retain both citations for verified multi-token substitutions.
        return Finding(
            n,
            original,
            fix,
            item["reason"],
            "low",
            kind,
            "paired_change",
            change,
            support[0],
        )
    return Finding(n, original, fix, item["reason"], "medium", kind, basis, change)


def _contains(tokens, part):
    return any(
        tokens[i : i + len(part)] == part for i in range(len(tokens) - len(part) + 1)
    )


def validate(snapshot, matches, items):
    evidence = {c.id: c for c in snapshot.changes}
    chosen, conflicts = {}, set()
    rejected = 0
    for item in items:
        candidate = _candidate(item, snapshot, evidence, matches)
        if candidate is None:
            rejected += 1
            continue
        previous = chosen.get(candidate.line)
        if previous and previous.suggestion != candidate.suggestion:
            conflicts.add(candidate.line)
        elif not previous or RANK[candidate.confidence] < RANK[previous.confidence]:
            chosen[candidate.line] = candidate
    if items and not chosen:
        raise CheckError(
            "model_unsupported", "No proposed finding passed evidence validation."
        )
    notes = []
    if rejected:
        notes.append(f"{rejected} unsupported model proposals discarded.")
    if conflicts:
        notes.append(f"Conflicting suggestions withheld for {len(conflicts)} lines.")
    valid = [v for n, v in chosen.items() if n not in conflicts]
    return tuple(sorted(valid, key=lambda f: (RANK[f.confidence], f.line))), tuple(
        notes
    )


def rule_candidates(snapshot, matches):
    """Conservative, local literal checks. Never infer a change from a bare number."""
    changes = {c.id: c for c in snapshot.changes}
    results = []
    for hint in matches:
        line = snapshot.lines[hint.line - 1]
        old, new = changes[hint.removed], changes[hint.added]
        exact_pin = _pip_pin_update(line, old, new) == hint.replacement
        if not exact_pin and not _literal_scope(
            line, hint.replacement, new, snapshot.changes
        ):
            continue
        if re.search(
            r"(?i)\b(previously|formerly|legacy|old|deprecated|before|optional|alternative|example|historical)\b",
            line,
        ):
            continue
        if len({h.replacement for h in matches if h.line == hint.line}) != 1:
            continue
        if hint.category == "command" and not (
            exact_pin
            or new.file.endswith("package.json")
            or "--" in line
            or _high_scope(line, old.text, new.text, "command")
        ):
            continue
        if hint.category == "environment" and not re.search(
            r"(?i)env|export|=", old.text
        ):
            continue
        if hint.category == "endpoint" and not _high_scope(
            line, old.text, new.text, "endpoint"
        ):
            continue
        if exact_pin:
            a = _requirement_pin(old)["version"]
            b = _requirement_pin(new)["version"]
            reason = f"The pinned version changed from {a} to {b} in {new.file}."
        else:
            a, b = next(
                (a, b) for a, b in zip(_tokens(old.text), _tokens(new.text)) if a != b
            )
            reason = f"The {hint.category} changed from {a} to {b} in {new.file}."
        results.append(
            dict(
                line=hint.line,
                original=line,
                suggestion=hint.replacement,
                evidence_id=new.id,
                evidence_file=new.file,
                confidence="medium",
                reason=reason,
            )
        )
    return results

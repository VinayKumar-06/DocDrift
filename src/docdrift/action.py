"""Publisher runs only in a trusted workflow_run job and never uses a PR checkout."""

import asyncio
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlencode

from .core import CheckError, Config, Pull, check
from .core.network import request

MARKER = "<!-- docdrift:root-readme:v1 -->"


def block(text):
    return "\n".join("    " + s.replace("@", "@\u200b") for s in str(text).split("\n"))


def render(r):
    lines = [
        MARKER,
        "## DocDrift · README review",
        f"Checked `{r.head_sha[:12]}` · {r.files_fully_checked}/{r.files_in_scope} files",
    ]
    if r.sync_score is None:
        lines.extend(
            [
                "**Partial check. Some changes could not be reviewed.**",
                block("\n".join(r.coverage_notes)[:1800]),
            ]
        )
    else:
        lines.append(f"**{r.sync_score}% sync** · {len(r.findings)} findings")
    if r.provider == "rules":
        lines.append("Rules only. This check covers literal substitutions.")
    for f in r.findings:
        c = f.evidence
        content = [
            f"### README line {f.line} · {f.confidence} confidence",
            block(f.reason),
            "Current line",
            block(f.original),
            "Suggested replacement",
            block(f.suggestion),
            "Code evidence",
        ]
        for e in [f.paired_evidence, c]:
            if e:
                content.append(block(f"{e.file} L{e.line} ({e.side})\n{e.text}"))
        if len("\n\n".join(lines + content).encode()) > 59000:
            lines.append(
                "Additional evidence exceeds the comment limit. Run the CLI for the full report."
            )
            break
        lines.extend(content)
    return "\n\n".join(lines)


def select_pr(run, prs):
    matches = [
        p
        for p in prs
        if p["state"] == "open"
        and p["head"]["sha"] == run["head_sha"]
        and p["head"]["ref"] == run["head_branch"]
        and p["head"]["repo"]
        and p["head"]["repo"]["id"] == run["head_repository"]["id"]
    ]
    return matches[0] if len(matches) == 1 else None


def owned(comments):
    for c in comments:
        if (
            c["user"]["login"] == "github-actions[bot]"
            and c["user"]["type"] == "Bot"
            and (c["body"] or "").startswith(MARKER + "\n")
        ):
            return int(c["id"])


async def publish(event, env):
    run = event["workflow_run"]
    repo = env["GITHUB_REPOSITORY"]
    Pull.parse(f"https://github.com/{repo}/pull/1")
    if (
        env["GITHUB_EVENT_NAME"] != "workflow_run"
        or event["repository"]["full_name"] != repo
        or run["repository"]["id"] != event["repository"]["id"]
        or run["event"] != "pull_request"
        or run["path"] != ".github/workflows/docdrift.yml"
        or run["conclusion"] != "success"
        or not run.get("head_repository")
        or not re.fullmatch("[0-9a-f]{40}", run["head_sha"])
    ):
        return "Skipped unverified notification."
    token = env["GITHUB_TOKEN"]

    async def gh(path, body=None, method=None):
        return await request(
            "https://api.github.com/repos/" + repo + "/" + path,
            {"Authorization": "Bearer " + token},
            payload=body,
            method=method,
            cap=8000000,
        )

    spec = await gh("actions/workflows/docdrift.yml")
    if spec["id"] != run["workflow_id"] or spec["path"] != run["path"]:
        return "Skipped different source workflow."
    head = run["head_repository"]["owner"]["login"] + ":" + run["head_branch"]
    candidates = await gh(
        "pulls?" + urlencode(dict(head=head, state="open", per_page=100))
    )
    pr = select_pr(run, candidates) if len(candidates) < 100 else None
    if not pr:
        return "Skipped stale or ambiguous notification."
    n = int(pr["number"])
    config = (
        None
        if env.get("LLM_PROVIDER") == "rules"
        else Config.from_env({k: v for k, v in env.items() if v})
    )
    result = await check(
        f"https://github.com/{repo}/pull/{n}", config, github_token=token
    )
    if result.head_sha != run["head_sha"]:
        return "Skipped superseded head."
    target = f"issues/{n}/comments"
    for page in range(1, 101):
        comments = await gh(f"{target}?per_page=50&page={page}")
        existing = owned(comments)
        if existing or len(comments) < 50:
            break
    else:
        raise CheckError("comments", "Too many comments to safely locate the report.")
    latest = await gh(f"pulls/{n}")
    if not select_pr(run, [latest]) or latest["base"]["sha"] != result.base_sha:
        return "Skipped PR updated during analysis."
    await gh(
        f"issues/comments/{existing}" if existing else target,
        {"body": render(result)},
        "PATCH" if existing else "POST",
    )
    return "Updated DocDrift report." if existing else "Created DocDrift report."


async def main():
    try:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        status = await publish(event, os.environ)
        print(status)
        if "GITHUB_STEP_SUMMARY" in os.environ:
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
                print(status, file=out)
    except CheckError as exc:
        print(exc.code, str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

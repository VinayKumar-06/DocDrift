"""JSON on stdout, progress and sanitized failures on stderr."""

import argparse
import asyncio
from dataclasses import asdict
import json
import os
import sys

from . import __version__
from .core import CheckError, Config, Pull, check, test_connection
from .core.decision import hints
from .core.github import fetch


def progress(stage):
    print(stage, file=sys.stderr, flush=True)


async def run(args):
    if args.probe:
        config = Config.from_env()
        usage = await test_connection(config)
        return {
            "connection": "passed",
            "provider": config.provider,
            "model": config.model,
            "usage": usage,
        }
    pull = Pull.parse(args.url)
    token = os.getenv("GITHUB_TOKEN")
    if args.inspect:
        async with asyncio.timeout(90):
            snapshot = await fetch(pull, token, progress)
        return {
            "stage": "inspection_only",
            "repository": pull.repository,
            "pr": pull.number,
            "head_sha": snapshot.head_sha,
            "readme": snapshot.readme_path,
            "lines": len(snapshot.lines),
            "files_in_scope": snapshot.files_in_scope,
            "files_fully_checked": snapshot.files_fully_checked,
            "coverage_notes": snapshot.omissions,
            "changed_lines": len(snapshot.changes),
            "hints": len(hints(snapshot)),
        }
    return asdict(
        await check(
            args.url,
            None if args.rules else Config.from_env(),
            github_token=token,
            progress=progress,
        )
    )


def main():
    parser = argparse.ArgumentParser(
        prog="docdrift", description="Check a public PR's root README."
    )
    parser.add_argument("--version", action="version", version=__version__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--inspect", action="store_true", help="Read GitHub data without a model call"
    )
    modes.add_argument(
        "--rules",
        action="store_true",
        help="Check unambiguous literals without a model",
    )
    modes.add_argument(
        "--probe",
        action="store_true",
        help="Send a small, possibly billable model test",
    )
    parser.add_argument(
        "url", nargs="?", help="https://github.com/owner/repository/pull/123"
    )
    args = parser.parse_args()
    if args.probe == bool(args.url):
        parser.error("Supply one pull request URL, or --probe without a URL.")
    try:
        result = asyncio.run(run(args))
    except CheckError as error:
        print(
            json.dumps(
                {
                    "code": error.code,
                    "message": str(error),
                    "retry_after": error.retry_after,
                }
            ),
            file=sys.stderr,
        )
        return 2
    except TimeoutError:
        print(
            json.dumps({"code": "deadline", "message": "GitHub inspection timed out."}),
            file=sys.stderr,
        )
        return 2
    print(json.dumps(result, indent=2))
    return 3 if result.get("stage") == "partial" else 0


if __name__ == "__main__":
    sys.exit(main())

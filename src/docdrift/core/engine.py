"""Run the same checks from an HTTP worker, command line or GitHub Action."""

import asyncio
from collections.abc import Callable
from time import monotonic

from docdrift import __version__
from . import github, providers
from .decision import hints, model_input, validate
from .types import CheckError, Pull, Report, Snapshot

Progress = Callable[[str], None]


async def analyze(
    snapshot: Snapshot,
    config: providers.Config | None,
    *,
    progress: Progress | None = None,
    started=None,
    prompt_limit=262144,
) -> Report:
    """Analyze a previously retrieved snapshot. Also used for offline evaluation inputs."""
    start = monotonic() if started is None else started
    if not snapshot.lines or not any(line.strip() for line in snapshot.lines):
        raise CheckError("readme_empty", "No nonblank README lines.")
    if progress:
        progress("matching")
    matches = hints(snapshot)
    items, usage = [], {}
    if config is None:
        from .decision import rule_candidates

        items = rule_candidates(snapshot, matches)
    elif snapshot.changes:
        text = model_input(snapshot, matches, prompt_limit)
        if progress:
            progress("analyzing")
        items, usage = await providers.generate(config, text)
    if progress:
        progress("validating")
    findings, warnings = validate(snapshot, matches, items)
    notes = snapshot.omissions + warnings
    if config is None and (len(items) > 30 or len(matches) >= 300):
        notes += ("Rule match limit reached.",)
        findings = findings[:30]
    if (
        snapshot.files_fully_checked != snapshot.files_in_scope
        and not snapshot.omissions
    ):
        notes += ("File coverage is incomplete.",)
    if not snapshot.changes and snapshot.files_in_scope:
        raise CheckError("no_patch", "There is no usable change evidence.")
    count = sum(bool(line.strip()) for line in snapshot.lines)
    stage = "partial" if notes else "complete"
    score = None if notes else (100 * (count - len(findings))) // count
    return Report(
        snapshot.pull,
        snapshot.base_sha,
        snapshot.head_sha,
        snapshot.readme_path,
        count,
        config.provider if config else "rules",
        config.model if config else "Literal changes",
        __version__,
        stage,
        findings,
        notes,
        snapshot.files_in_scope,
        snapshot.files_fully_checked,
        score,
        round((monotonic() - start) * 1000),
        usage,
    )


async def check(
    url: str,
    config: providers.Config | None,
    *,
    github_token: str | None = None,
    progress: Progress | None = None,
    prompt_limit=262144,
) -> Report:
    pull = Pull.parse(url)
    started = monotonic()
    try:
        async with asyncio.timeout(90):
            snapshot = await github.fetch(pull, github_token, progress)
            return await analyze(
                snapshot,
                config,
                progress=progress,
                started=started,
                prompt_limit=prompt_limit,
            )
    except TimeoutError:
        raise CheckError(
            "deadline", "The check exceeded its 90-second deadline."
        ) from None

"""Replay labelled PR-sized changes. A match requires line, citation and exact fix."""

import argparse
import asyncio
import hashlib
import json
import math
from pathlib import Path
from statistics import median
from time import perf_counter

from docdrift import __version__
from docdrift.core import Snapshot, Pull, Config, CheckError, analyze
from docdrift.core.github import parse_files, readme_lines


def snapshot(i, c):
    after = c["after"]
    patch = (
        "@@ -1 +1 @@\n-" + c["before"] + "\n+" + after
        if after
        else "@@ -1 +0,0 @@\n-" + c["before"]
    )
    file = dict(
        filename=c["file"], patch=patch, additions=int(bool(after)), deletions=1
    )
    return Snapshot(
        Pull("evaluation/labelled", i),
        hashlib.sha1(c["before"].encode()).hexdigest(),
        hashlib.sha1(after.encode()).hexdigest(),
        "README.md",
        readme_lines(c["readme"].encode()),
        *parse_files([file], 1, "README.md"),
    )


async def run(ai):
    config = Config.from_env() if ai else None
    raw = Path(__file__).with_name("cases.json").read_bytes()
    cases = json.loads(raw)
    assert len({c["id"] for c in cases}) == len(cases) == 20
    tp = fp = fn = failed = partial = 0
    details = []
    times = []
    for i, c in enumerate(cases, 1):
        start = perf_counter()
        expected = {(n, c["file"], 1, fix) for n, fix in c["expected"]}
        try:
            r = await analyze(snapshot(i, c), config)
            predicted = {
                (f.line, f.evidence.file, f.evidence.line, f.suggestion)
                for f in r.findings
            }
            stage = r.stage
            partial += stage == "partial"
        except CheckError as err:
            stage = err.code
            failed += 1
            predicted = set()
        elapsed = (perf_counter() - start) * 1000
        times.append(elapsed)
        tp += len(expected & predicted)
        fp += len(predicted - expected)
        fn += len(expected - predicted)
        details.append(
            dict(
                id=c["id"],
                stage=stage,
                ms=round(elapsed, 4),
                missed=sorted(expected - predicted),
                extra=sorted(predicted - expected),
            )
        )
    report = dict(
        engine=__version__,
        provider=config.provider if ai else "rules",
        model=config.model if ai else None,
        case_sha256=hashlib.sha256(raw).hexdigest(),
        scope="Authored single-file PR cases, parse through validation, excluding GitHub I/O",
        cases=len(cases),
        clean=sum(not c["expected"] for c in cases),
        failed=failed,
        partial=partial,
        tp=tp,
        fp=fp,
        fn=fn,
        precision=tp / (tp + fp) if tp + fp else None,
        recall=tp / (tp + fn) if tp + fn else None,
        false_alarms_per_pr=fp / len(cases),
        median_ms=round(median(times), 4),
        p95_ms=round(sorted(times)[math.ceil(0.95 * len(times)) - 1], 4),
        details=details,
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--ai", action="store_true", help="Use configured model. May incur 20 charges."
    )
    asyncio.run(run(parser.parse_args().ai))

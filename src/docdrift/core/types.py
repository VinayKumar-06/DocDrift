"""Immutable input and result records shared by all entry points."""

from dataclasses import dataclass
import re


class CheckError(Exception):
    def __init__(self, code: str, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.code = code
        self.retry_after = retry_after


@dataclass(frozen=True)
class Pull:
    repository: str
    number: int

    @classmethod
    def parse(cls, url: str):
        pattern = (
            r"https://github\.com/([a-zA-Z0-9][a-zA-Z0-9-]{0,38})/"
            r"([a-zA-Z0-9_.-]{1,100})/pull/([1-9][0-9]{0,9})/?"
        )
        match = re.fullmatch(pattern, url) if isinstance(url, str) else None
        if not match or match[2] in (".", "..") or match[1].endswith("-"):
            raise CheckError(
                "invalid_url", "Enter https://github.com/owner/repo/pull/123."
            )
        return cls(f"{match[1]}/{match[2]}", int(match[3]))


@dataclass(frozen=True)
class Change:
    id: str
    file: str
    side: str
    line: int
    text: str
    hunk: int


@dataclass(frozen=True)
class Snapshot:
    pull: Pull
    base_sha: str
    head_sha: str
    readme_path: str
    lines: tuple[str, ...]
    changes: tuple[Change, ...]
    files_in_scope: int
    files_fully_checked: int
    omissions: tuple[str, ...] = ()


@dataclass(frozen=True)
class Hint:
    line: int
    removed: str
    added: str
    category: str
    replacement: str


@dataclass(frozen=True)
class Finding:
    line: int
    original: str
    suggestion: str
    reason: str
    confidence: str
    category: str
    decision_basis: str
    evidence: Change
    paired_evidence: Change | None = None


@dataclass(frozen=True)
class Report:
    pull: Pull
    base_sha: str
    head_sha: str
    readme_path: str
    nonblank_lines: int
    provider: str
    model: str
    engine_version: str
    stage: str
    findings: tuple[Finding, ...]
    coverage_notes: tuple[str, ...]
    files_in_scope: int
    files_fully_checked: int
    sync_score: int | None
    elapsed_ms: int
    usage: dict[str, int]

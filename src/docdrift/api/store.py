"""Single-process, session-scoped SQLite storage. All writes are short transactions."""

from contextlib import contextmanager
import json
import secrets
import sqlite3
import time
from pathlib import Path

from fastapi import HTTPException
from docdrift import __version__


def now():
    return int(time.time() * 1000)


def ident():
    return secrets.token_hex(16)


class Store:
    def __init__(self, path):
        self.path = path
        Path(path).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                db.executescript(Path(__file__).with_name("schema.sql").read_text())
            elif version != 1:
                raise RuntimeError("Unsupported database version")
            db.execute(
                """UPDATE checks SET stage='failed',finished_at=?,error_code='interrupted',
                error_message='Server restarted. Please run the check again.'
                WHERE finished_at IS NULL AND stage!='queued'""",
                (now(),),
            )

    @contextmanager
    def db(self, write=False):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def one(self, sql, *args):
        with self.db() as db:
            row = db.execute(sql, args).fetchone()
            if row is None:
                raise HTTPException(404, "Record unavailable.")
            return dict(row)

    def rows(self, sql, *args):
        with self.db() as db:
            return list(map(dict, db.execute(sql, args)))

    def write(self, sql, *args):
        with self.db(True) as db:
            return db.execute(sql, args).rowcount

    def limit(self, scope, keys, maximum, seconds):
        ts = now() // 1000
        start = ts - ts % seconds
        with self.db(True) as db:
            for key in keys:
                n = db.execute(
                    """INSERT INTO rate_windows VALUES(?,?,?,1)
                    ON CONFLICT(scope,bucket_digest,window_start) DO UPDATE SET requests=requests+1
                    RETURNING requests""",
                    (scope, key, start),
                ).fetchone()[0]
                if n > maximum:
                    raise HTTPException(
                        429,
                        "Request limit reached. Please try again later.",
                        headers={"Retry-After": str(start + seconds - ts)},
                    )

    def enqueue(self, sid, pull, connection, config):
        cid = ident()
        with self.db(True) as db:
            if (
                db.execute(
                    "SELECT count(*) FROM checks WHERE finished_at IS NULL"
                ).fetchone()[0]
                >= 32
            ):
                raise HTTPException(
                    429, "Queue full. Try again shortly.", headers={"Retry-After": "30"}
                )
            db.execute(
                """INSERT INTO checks(id,session_id,repository,pr_number,stage,
                provider,model,connection_id,engine_version,created_at,endpoint_id)
                VALUES(?,?,?,?,'queued',?,?,?,?,?,?)""",
                (
                    cid,
                    sid,
                    pull.repository,
                    pull.number,
                    config.provider if config else "rules",
                    config.model if config else "Literal changes",
                    connection,
                    __version__,
                    now(),
                    config.endpoint_id if config else None,
                ),
            )
        return cid

    def claim(self):
        with self.db(True) as db:
            row = db.execute("""UPDATE checks SET stage='fetching_pr' WHERE id=(
                SELECT id FROM checks WHERE stage='queued' ORDER BY created_at LIMIT 1)
                RETURNING *""").fetchone()
            return dict(row) if row else None

    def finish(self, cid, report):
        with self.db(True) as db:
            if not db.execute(
                """UPDATE checks SET base_sha=?,head_sha=?,readme_path=?,
                nonblank_lines=?,files_in_scope=?,files_fully_checked=?,stage=?,coverage_note=?,
                finished_at=?,usage=? WHERE id=?""",
                (
                    report.base_sha,
                    report.head_sha,
                    report.readme_path,
                    report.nonblank_lines,
                    report.files_in_scope,
                    report.files_fully_checked,
                    report.stage,
                    "\n".join(report.coverage_notes) or None,
                    now(),
                    json.dumps(report.usage),
                    cid,
                ),
            ).rowcount:
                return
            for f in report.findings:
                fid = ident()
                c = f.evidence
                db.execute(
                    """INSERT INTO findings VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,'open',0)""",
                    (
                        fid,
                        cid,
                        f.line,
                        f.original,
                        f.suggestion,
                        f.reason,
                        f.confidence,
                        f.category,
                        f.decision_basis,
                        c.file,
                        c.side,
                        c.line,
                        c.text,
                    ),
                )
                if c := f.paired_evidence:
                    db.execute(
                        "INSERT INTO paired_evidence VALUES(?,?,?,?,?)",
                        (fid, c.file, c.side, c.line, c.text),
                    )

    def report(self, sid, cid):
        r = self.one(
            """SELECT s.*,c.error_message,c.usage FROM check_summary s
            JOIN checks c ON c.id=s.id WHERE s.id=? AND s.session_id=?""",
            cid,
            sid,
        )
        r.pop("session_id")
        r["usage"] = json.loads(r["usage"] or "{}")
        r["findings"] = self.rows(
            """SELECT f.*,p.evidence_file AS pair_file,
            p.evidence_line AS pair_line,p.evidence_text AS pair_text,p.evidence_side AS pair_side
            FROM findings f LEFT JOIN paired_evidence p ON p.finding_id=f.id
            WHERE check_id=? ORDER BY CASE confidence WHEN 'high' THEN 0 WHEN 'medium' THEN 1
            ELSE 2 END,line""",
            cid,
        )
        r["breakdown"] = self.rows(
            "SELECT * FROM finding_breakdown WHERE check_id=?", cid
        )
        return r

    def review(self, sid, fid, revision, status=None):
        with self.db(True) as db:
            f = db.execute(
                """SELECT f.* FROM findings f JOIN checks c ON f.check_id=c.id
                WHERE f.id=? AND c.session_id=?""",
                (fid, sid),
            ).fetchone()
            if not f:
                raise HTTPException(404, "Finding unavailable.")
            if f["revision"] != revision:
                raise HTTPException(409, "Review changed. Reload this report.")
            if status is None:
                prev = db.execute(
                    "SELECT old_status FROM review_events WHERE finding_id=? AND revision=?",
                    (fid, revision),
                ).fetchone()
                if not prev:
                    raise HTTPException(409, "Nothing to undo.")
                status = prev[0]
            if f["review_status"] != status:
                db.execute(
                    "INSERT INTO review_events VALUES(?,?,?,?,?)",
                    (fid, revision + 1, f["review_status"], status, now()),
                )
                db.execute(
                    "UPDATE findings SET revision=revision+1,review_status=? WHERE id=?",
                    (status, fid),
                )
        return self.report(sid, f["check_id"])

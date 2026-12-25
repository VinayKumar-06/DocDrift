-- DocDrift v1 logical model. Run on an empty SQLite database.
-- Enable foreign keys separately on every application connection.
PRAGMA foreign_keys = ON;
BEGIN;

-- Session IDs are digests of random browser tokens. Times are UTC epoch milliseconds.
CREATE TABLE sessions (
    id TEXT PRIMARY KEY NOT NULL,
    expires_at INTEGER NOT NULL
);

-- A preset resolves to an immutable, operator-approved endpoint. Never store a raw key.
CREATE TABLE provider_connections (
    id TEXT PRIMARY KEY NOT NULL,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    provider TEXT NOT NULL CHECK (provider IN ('openai','gemini','anthropic','xai','custom')),
    endpoint_id TEXT NOT NULL CHECK (length(trim(endpoint_id)) > 0),
    model TEXT NOT NULL CHECK (length(trim(model)) > 0),
    key_version INTEGER NOT NULL CHECK (key_version > 0),
    nonce BLOB NOT NULL CHECK (typeof(nonce) = 'blob' AND length(nonce) = 12),
    ciphertext BLOB NOT NULL CHECK (typeof(ciphertext) = 'blob' AND length(ciphertext) > 16),
    created_at INTEGER NOT NULL,
    tested_at INTEGER NOT NULL,
    UNIQUE(key_version, nonce),
    UNIQUE(session_id, provider, endpoint_id, model)
);

CREATE TABLE checks (
    id TEXT PRIMARY KEY NOT NULL,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    repository TEXT NOT NULL COLLATE NOCASE,
    pr_number INTEGER NOT NULL CHECK (pr_number > 0),
    base_sha TEXT,
    head_sha TEXT,
    readme_path TEXT,
    nonblank_lines INTEGER CHECK (nonblank_lines > 0),
    stage TEXT NOT NULL CHECK (stage IN (
        'queued', 'fetching_pr', 'reading_readme', 'reading_diff',
        'matching', 'analyzing', 'validating', 'complete', 'partial', 'failed'
    )),
    coverage_note TEXT,
    error_code TEXT,
    retry_at INTEGER,
    -- Preserve the public configuration even after key removal.
    provider TEXT NOT NULL CHECK (provider IN ('openai','gemini','anthropic','xai','custom','rules')),
    usage TEXT,
    error_message TEXT,
    endpoint_id TEXT,
    model TEXT NOT NULL CHECK (length(trim(model)) > 0),
    -- NULL selects the server preset. A missing non-NULL reference fails closed.
    -- Store an opaque identifier without a foreign key so deletion preserves reports.
    connection_id TEXT,
    files_in_scope INTEGER CHECK (files_in_scope >= 0),
    files_fully_checked INTEGER CHECK (files_fully_checked >= 0),
    engine_version TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    finished_at INTEGER CHECK (finished_at >= created_at),
    CHECK ((files_in_scope IS NULL) = (files_fully_checked IS NULL)),
    CHECK (files_fully_checked <= files_in_scope),
    CHECK (stage <> 'complete' OR
        (files_in_scope IS NOT NULL AND files_fully_checked = files_in_scope)),
    CHECK ((stage IN ('complete', 'partial', 'failed')) = (finished_at IS NOT NULL)),
    CHECK ((stage = 'failed') = (error_code IS NOT NULL)),
    CHECK ((stage = 'partial') = (coverage_note IS NOT NULL)),
    CHECK (stage NOT IN ('complete','partial') OR
        (base_sha IS NOT NULL AND head_sha IS NOT NULL AND
         readme_path IS NOT NULL AND nonblank_lines IS NOT NULL))
);
CREATE INDEX checks_history ON checks(session_id, created_at DESC);
CREATE INDEX checks_trend ON checks(session_id, repository, created_at DESC);
CREATE INDEX checks_queue ON checks(stage, created_at);

-- Ensure a queued check refers to a connection owned by the same session.
CREATE TRIGGER check_connection_owner BEFORE INSERT ON checks
WHEN NEW.connection_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM provider_connections
    WHERE id = NEW.connection_id AND session_id = NEW.session_id
      AND provider = NEW.provider AND model = NEW.model
)
BEGIN
    SELECT RAISE(ABORT, 'Connection unavailable');
END;

CREATE TRIGGER check_config_immutable
BEFORE UPDATE OF session_id, connection_id, provider, model ON checks
BEGIN
    SELECT RAISE(ABORT, 'Check configuration is immutable');
END;

-- Exactly one proposed replacement per README line in a given check.
CREATE TABLE findings (
    id TEXT PRIMARY KEY NOT NULL,
    check_id TEXT NOT NULL REFERENCES checks(id) ON DELETE CASCADE,
    line INTEGER NOT NULL CHECK (line > 0),
    original TEXT NOT NULL CHECK (length(trim(original)) > 0),
    suggestion TEXT NOT NULL CHECK (length(trim(suggestion)) > 0 AND
        instr(suggestion, char(10)) = 0 AND instr(suggestion, char(13)) = 0
        AND suggestion <> original),
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    confidence TEXT NOT NULL CHECK (confidence IN ('low','medium','high')),
    category TEXT NOT NULL CHECK (category IN
        ('command','port','environment','endpoint','example','other')),
    decision_basis TEXT NOT NULL CHECK (decision_basis IN
        ('paired_change','single_change','contextual')),
    evidence_file TEXT NOT NULL CHECK (length(evidence_file) > 0),
    evidence_side TEXT NOT NULL CHECK (evidence_side IN ('added','removed')),
    evidence_line INTEGER NOT NULL CHECK (evidence_line > 0),
    evidence_text TEXT NOT NULL CHECK (length(evidence_text) > 0),
    review_status TEXT NOT NULL DEFAULT 'open'
        CHECK (review_status IN ('open','fixed','ignored','wrong')),
    revision INTEGER NOT NULL DEFAULT 0 CHECK (revision >= 0),
    CHECK (confidence <> 'high' OR decision_basis = 'paired_change'),
    CHECK (decision_basis <> 'contextual' OR confidence = 'low'),
    UNIQUE(check_id, line)
);

-- Optional opposite side of a matched change. The primary citation stays on findings.
CREATE TABLE paired_evidence (
    finding_id TEXT PRIMARY KEY NOT NULL REFERENCES findings(id) ON DELETE CASCADE,
    evidence_file TEXT NOT NULL CHECK (length(evidence_file) > 0),
    evidence_side TEXT NOT NULL CHECK (evidence_side IN ('added','removed')),
    evidence_line INTEGER NOT NULL CHECK (evidence_line > 0),
    evidence_text TEXT NOT NULL CHECK (length(evidence_text) > 0)
);

CREATE TRIGGER validate_pair BEFORE INSERT ON paired_evidence
WHEN NOT EXISTS (
    SELECT 1 FROM findings WHERE id = NEW.finding_id
      AND decision_basis = 'paired_change' AND evidence_side <> NEW.evidence_side
)
BEGIN
    SELECT RAISE(ABORT, 'Expected opposite side of a paired change');
END;

-- History and undo are append-only. Undo adds a transition to the prior status.
CREATE TABLE review_events (
    finding_id TEXT NOT NULL REFERENCES findings(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL CHECK (revision > 0),
    old_status TEXT NOT NULL CHECK (old_status IN ('open','fixed','ignored','wrong')),
    new_status TEXT NOT NULL CHECK (new_status IN ('open','fixed','ignored','wrong')),
    changed_at INTEGER NOT NULL,
    PRIMARY KEY (finding_id, revision),
    CHECK (old_status <> new_status)
);

-- The app increments counters atomically and prunes expired windows.
CREATE TABLE rate_windows (
    scope TEXT NOT NULL,
    bucket_digest TEXT NOT NULL,
    window_start INTEGER NOT NULL,
    requests INTEGER NOT NULL CHECK (requests >= 0),
    PRIMARY KEY (scope, bucket_digest, window_start)
);

-- A complete check is scored from its original findings, independent of review.
CREATE VIEW check_summary AS
SELECT c.id, c.session_id, c.repository, c.pr_number, c.base_sha, c.head_sha,
       c.readme_path, c.nonblank_lines, c.stage, c.coverage_note, c.error_code,
       c.retry_at, c.provider, c.model, c.files_in_scope, c.files_fully_checked,
       c.engine_version, c.created_at, c.finished_at, count(f.id) AS finding_count,
       count(CASE WHEN f.review_status <> 'open' THEN 1 END) AS reviewed_count,
       CASE WHEN c.stage = 'complete'
            THEN CAST(100.0 * (c.nonblank_lines - count(f.id)) / c.nonblank_lines AS INTEGER)
       END AS sync_score,
       c.finished_at - c.created_at AS elapsed_ms
FROM checks AS c
LEFT JOIN findings AS f ON f.check_id = c.id
GROUP BY c.id;

-- Draw each distribution from the same validated finding rows as the report.
CREATE VIEW finding_breakdown AS
SELECT check_id, category, confidence, review_status, count(*) AS finding_count
FROM findings
GROUP BY check_id, category, confidence, review_status;

PRAGMA user_version=1;
COMMIT;

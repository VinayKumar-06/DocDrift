import { useState, useEffect } from "react";
import {
  ArrowRight,
  Check,
  CheckCircle2,
  Copy,
  Download,
  ExternalLink,
  LoaderCircle,
  Share2,
  Undo2,
  XCircle,
} from "lucide-react";
import {
  api,
  date,
  done,
  copy,
  names,
  stages,
  url,
  type Notice,
  type Row,
  type Report,
  type Finding,
} from "./api";
export function Trend({ repo }: { repo: string }) {
  const [points, set] = useState<Row[]>([]),
    [error, fail] = useState("");
  useEffect(() => {
    api<Row[]>("repositories/" + repo + "/trend")
      .then(set)
      .catch((e) => fail(e.message));
  }, [repo]);
  return (
    <div className="panel blockpad mb-5">
      <h3>{repo} · Sync trend</h3>
      {error && <p role="alert">{error}</p>}
      {points.length ? (
        <>
          <div className="trend">
            {points.map((p) => (
              <a
                key={p.id}
                href={"#report/" + p.id}
                title={date(p.created_at) + " · " + p.model}
                aria-label={
                  date(p.created_at) +
                  " " +
                  p.model +
                  " " +
                  (p.sync_score ?? p.stage)
                }
              >
                <b>{p.sync_score === null ? "—" : p.sync_score + "%"}</b>
                <i style={{ height: (p.sync_score ?? 0) * 0.8 + 2 }} />
                <small>#{p.pr_number}</small>
              </a>
            ))}
          </div>
          <small>Oldest to newest · Gaps indicate incomplete checks.</small>
          <details>
            <summary>View dates and models</summary>
            {points.map((p) => (
              <p key={p.id}>
                <a href={"#report/" + p.id}>
                  {date(p.created_at)} · #{p.pr_number} · {p.model} ·{" "}
                  {p.sync_score === null ? p.stage : p.sync_score + "%"}
                </a>
              </p>
            ))}
          </details>
        </>
      ) : (
        <small>No completed runs yet.</small>
      )}
    </div>
  );
}
function source(r: Report, path: string, line: number, side = "added") {
  const file = path.split("/").map(encodeURIComponent).join("/");
  return side === "removed"
    ? url(r) + "/files"
    : "https://github.com/" +
        r.repository +
        "/blob/" +
        r.head_sha +
        "/" +
        file +
        "#L" +
        line;
}
function summary(r: Report) {
  return [
    r.repository + " #" + r.pr_number + " · DocDrift",
    r.model +
      " · " +
      (r.sync_score === null ? "Partial check" : r.sync_score + "% sync") +
      " · " +
      r.findings.length +
      " findings",
    r.reviewed_count +
      " reviewed · " +
      r.files_fully_checked +
      "/" +
      r.files_in_scope +
      " files checked",
    url(r),
  ].join("\n");
}
function exportReport(r: Report) {
  const block = (s: string) =>
    s
      .split("\n")
      .map((l) => "    " + l)
      .join("\n");
  const parts = [
    "# DocDrift report",
    block(summary(r)),
    block(r.head_sha),
    block(r.coverage_note || ""),
  ];
  for (const f of r.findings)
    parts.push(
      "## Line " + f.line + " · " + f.confidence + " · " + f.review_status,
      block(
        [
          f.original,
          f.suggestion,
          f.reason,
          f.evidence_file + " L" + f.evidence_line,
          f.pair_text || "",
          f.evidence_text,
        ].join("\n"),
      ),
    );
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([parts.join("\n\n")], { type: "text/markdown" }),
  );
  a.download = "DocDrift-PR-" + r.pr_number + ".md";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
export function Results({
  r,
  show,
  notify,
  rerun,
}: {
  r: Report;
  show: (r: Report) => void;
  notify: Notice;
  rerun: () => void;
}) {
  const [confidence, rank] = useState(""),
    [status, filter] = useState(""),
    [category, group] = useState(""),
    [saving, set] = useState("");
  const title = (
    <div className="titleRow">
      <h2>
        <a href={url(r)} rel="noreferrer" target="_blank">
          {r.repository} #{r.pr_number} <ExternalLink />
        </a>
      </h2>
      <button className="secondary" onClick={rerun}>
        New check
      </button>
    </div>
  );
  if (!done(r))
    return (
      <section>
        {title}
        <div className="panel blockpad">
          <h2 className="flex gap-3 items-center" role="status">
            <LoaderCircle className="animate-spin" />
            {stages[r.stage]}
          </h2>
          <p className="muted mt-3">
            {names[r.provider]} · You can leave this page and reopen the check
            from History.
          </p>
        </div>
      </section>
    );
  if (r.stage === "failed")
    return (
      <section>
        {title}
        <div role="alert" className="error">
          <XCircle />
          {r.error_message}{" "}
          {r.retry_at ? "Retry after " + date(r.retry_at) : ""}
        </div>
      </section>
    );
  const shown = r.findings.filter(
    (f) =>
      (!status || f.review_status === status) &&
      (!confidence || f.confidence === confidence) &&
      (!category || f.category === category),
  );
  const counts = r.findings.reduce<Record<string, number>>(
    (a, f) => ({ ...a, [f.category]: (a[f.category] || 0) + 1 }),
    {},
  );
  async function review(f: Finding, status?: string) {
    set(f.id);
    try {
      show(
        await api<Report>(
          "findings/" + f.id + (status ? "" : "/undo"),
          status ? "PATCH" : "POST",
          { revision: f.revision, status },
        ),
      );
      notify(status ? "Marked " + status : "Review undone");
    } catch (e) {
      notify((e as Error).message);
    } finally {
      set("");
    }
  }
  async function share() {
    if (!navigator.share) return copy(summary(r), notify);
    try {
      await navigator.share({ title: "DocDrift", text: summary(r) });
    } catch (e) {
      if ((e as Error).name !== "AbortError") await copy(summary(r), notify);
    }
  }
  const clean = r.sync_score === 100 && !r.findings.length;
  return (
    <section>
      {title}
      {r.coverage_note && (
        <div className="error">Partial coverage · {r.coverage_note}</div>
      )}
      <div className="panel blockpad relative overflow-hidden">
        {clean && (
          <div className="confetti" aria-hidden>
            {Array.from({ length: 18 }, (_, i) => (
              <i
                key={i}
                style={{
                  left: ((i * 23) % 100) + "%",
                  animationDelay: (i % 4) * 0.09 + "s",
                }}
              />
            ))}
          </div>
        )}
        <div className="score">
          <div
            className="meter"
            style={{
              background:
                "conic-gradient(var(--green) " +
                (r.sync_score || 0) +
                "%,var(--line) 0)",
            }}
          >
            <b>{r.sync_score === null ? "—" : r.sync_score + "%"}</b>
          </div>
          <div className="grow">
            <h2>
              {clean
                ? r.provider === "rules"
                  ? "No literal drift found"
                  : "No drift found"
                : r.findings.length + " findings"}
            </h2>
            <p className="muted">
              {names[r.provider]} · {r.model} · {r.files_fully_checked}/
              {r.files_in_scope} files checked ·{" "}
              {(r.elapsed_ms / 1000).toFixed(1)}s
            </p>
            {r.provider === "rules" && (
              <small>
                Only exact changes were checked. Connect AI for a contextual
                review.
              </small>
            )}
          </div>
        </div>
        <details>
          <summary>How the sync score works</summary>
          <p>
            Percentage of nonblank README lines without a finding, rounded down.
            This check flagged {r.finding_count} of {r.nonblank_lines} lines.
            Partial checks have no score. A new check verifies fixes.
          </p>
          {Object.entries(r.usage).map(([k, v]) => (
            <p key={k}>
              {k.replace("_", " ")} · {v}
            </p>
          ))}
        </details>
        <div className="controls">
          <button className="secondary" onClick={share}>
            <Share2 />
            Share summary
          </button>
          <button
            className="secondary"
            onClick={() => {
              exportReport(r);
              notify("Markdown export started");
            }}
          >
            <Download />
            Export Markdown
          </button>
          {!!r.findings.length && (
            <button
              className="primary"
              onClick={() =>
                copy(r.findings.map((f) => f.suggestion).join("\n"), notify)
              }
            >
              <Copy />
              Copy all fixes
            </button>
          )}
        </div>
      </div>
      {!!r.findings.length && (
        <>
          <div className="titleRow mt-7">
            <h2>
              {r.reviewed_count} of {r.findings.length} reviewed
            </h2>
            <progress
              max={r.findings.length}
              value={r.reviewed_count}
              aria-label="Review progress"
            />
          </div>
          <div className="grid gap-2 mb-5">
            {Object.entries(counts).map(([k, n]) => (
              <button
                key={k}
                className="chart"
                aria-pressed={category === k}
                onClick={() => group(category === k ? "" : k)}
              >
                <span>{k}</span>
                <i style={{ width: (n / r.findings.length) * 100 + "%" }} />
                <b>{n}</b>
              </button>
            ))}
          </div>
          <div className="controls mb-5">
            {[
              [confidence, rank, ["high", "medium", "low"], "confidence"],
              [
                status,
                filter,
                ["open", "fixed", "ignored", "wrong"],
                "statuses",
              ],
            ].map(([v, fn, values, label]: any) => (
              <select
                key={label}
                className="secondary"
                aria-label={"Filter " + label}
                value={v}
                onChange={(e) => fn(e.target.value)}
              >
                <option value="">All {label}</option>
                {values.map((t: string) => (
                  <option key={t}>{t}</option>
                ))}
              </select>
            ))}
            <button
              className="textbtn"
              onClick={() => {
                rank("");
                filter("");
                group("");
              }}
            >
              Reset filters
            </button>
          </div>
          {shown.length === 0 && (
            <p role="status">No findings match your filters.</p>
          )}
          {shown.map((f) => (
            <article
              className={
                "panel blockpad mb-5 " +
                (f.review_status === "fixed" ? "snap" : "") +
                (f.id === r.findings.find((x) => x.review_status === "open")?.id
                  ? " lead"
                  : "")
              }
              key={f.id}
            >
              <div className="titleRow">
                <strong>
                  {r.readme_path} · Line {f.line}
                </strong>
                <span className="muted">
                  {f.confidence} confidence · {f.review_status}
                </span>
              </div>
              <div className="compare">
                <div>
                  <a
                    className="accent underline"
                    href={source(r, r.readme_path, f.line)}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Current line ↗
                  </a>
                  <pre>{f.original}</pre>
                </div>
                <div>
                  Suggested fix<pre>{f.suggestion}</pre>
                </div>
              </div>
              <p className="my-4">{f.reason}</p>
              <details open>
                <summary>Code evidence</summary>
                <div className="evidence">
                  {f.pair_text && (
                    <>
                      <div>
                        <a
                          className="accent underline"
                          href={url(r) + "/files"}
                          target="_blank"
                          rel="noreferrer"
                        >
                          {f.pair_file} · L{f.pair_line} ↗
                        </a>
                        <pre>− {f.pair_text}</pre>
                      </div>
                      <ArrowRight />
                    </>
                  )}
                  <div>
                    <a
                      className="accent underline"
                      href={source(
                        r,
                        f.evidence_file,
                        f.evidence_line,
                        f.evidence_side,
                      )}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {f.evidence_file} · L{f.evidence_line} ↗
                    </a>
                    <pre>
                      {f.evidence_side === "removed" ? "− " : "+ "}
                      {f.evidence_text}
                    </pre>
                  </div>
                </div>
              </details>
              <div className="controls">
                <button
                  className="primary"
                  onClick={() => copy(f.suggestion, notify)}
                >
                  <Copy />
                  Copy fix
                </button>
                {["fixed", "ignored", "wrong"].map((s) => (
                  <button
                    key={s}
                    disabled={!!saving || f.review_status === s}
                    className="secondary"
                    onClick={() => review(f, s)}
                  >
                    {s === "fixed" && <Check />}
                    {s === "fixed"
                      ? "Mark fixed"
                      : s === "ignored"
                        ? "Ignore"
                        : "Wrong"}
                  </button>
                ))}
                {f.revision > 0 && (
                  <button
                    className="secondary"
                    disabled={!!saving}
                    onClick={() => review(f)}
                  >
                    <Undo2 />
                    Undo
                  </button>
                )}
                {saving === f.id && "Saving…"}
              </div>
            </article>
          ))}
          {r.reviewed_count === r.findings.length && (
            <p className="flex gap-2">
              <CheckCircle2 />
              Review complete. Run another check after updating the README.
            </p>
          )}
        </>
      )}
    </section>
  );
}

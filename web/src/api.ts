export type Row = {
  id: string;
  repository: string;
  pr_number: number;
  stage: string;
  created_at: number;
  sync_score: number | null;
  finding_count: number;
  reviewed_count: number;
  provider: string;
  model: string;
};
export type Finding = {
  id: string;
  line: number;
  original: string;
  suggestion: string;
  reason: string;
  confidence: string;
  category: string;
  evidence_text: string;
  evidence_line: number;
  evidence_file: string;
  evidence_side: string;
  pair_line?: number;
  pair_file?: string;
  pair_text?: string;
  pair_side?: string;
  review_status: string;
  revision: number;
};
export type Report = Row & {
  nonblank_lines: number;
  head_sha: string;
  base_sha: string;
  findings: Finding[];
  error_message?: string;
  coverage_note?: string;
  readme_path: string;
  files_in_scope: number;
  files_fully_checked: number;
  elapsed_ms: number;
  usage: Record<string, number>;
  retry_at?: number;
};
export type Settings = {
  server: null | { model: string; provider: string };
  presets: { id: string; endpoint: string }[];
};
export type Connection = { id: string; provider: string; model: string };
export const names: Record<string, string> = {
  openai: "OpenAI",
  xai: "Grok",
  anthropic: "Claude",
  gemini: "Gemini",
  custom: "Custom",
  rules: "Rules only",
};
export const stages: Record<string, string> = {
  queued: "Waiting for a worker",
  fetching_pr: "Reading pull request",
  reading_readme: "Numbering README lines",
  reading_diff: "Reading code changes",
  matching: "Matching code and docs",
  analyzing: "Asking the selected model",
  validating: "Verifying evidence",
  complete: "Complete",
  partial: "Partial",
  failed: "Failed",
};
export const done = (r: Row) =>
  ["complete", "partial", "failed"].includes(r.stage);
export const url = (r: Row) =>
  "https://github.com/" + r.repository + "/pull/" + r.pr_number;
export async function api<T>(
  path: string,
  method = "GET",
  data?: unknown,
): Promise<T> {
  const res = await fetch("/api/" + path, {
    method,
    headers: { "Content-Type": "application/json", "X-DocDrift": "1" },
    body: data === undefined ? undefined : JSON.stringify(data),
    signal: AbortSignal.timeout(55000),
  });
  const json = await res.json().catch(() => null);
  if (!res.ok || !json)
    throw Error(
      (json?.detail || "Cannot reach DocDrift.") +
        (res.headers.get("retry-after")
          ? " Retry in " + res.headers.get("retry-after") + " seconds."
          : ""),
    );
  return json;
}
export async function copy(text: string, notify: (s: string) => void) {
  try {
    await navigator.clipboard.writeText(text);
    notify("Copied to clipboard");
  } catch {
    notify("Clipboard access blocked. Select the text to copy it.");
  }
}
export function date(t: number) {
  return new Date(t).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}
export type Notice = (s: string) => void;

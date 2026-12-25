import { useEffect, useState, useRef, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import {
  GitPullRequest,
  History,
  Workflow,
  Settings2,
  Moon,
  Sun,
  Command,
  ArrowRight,
  ArrowDown,
  Clipboard,
  ArrowUpRight,
  X,
  ChevronDown,
  Keyboard,
  AlertTriangle,
  BookOpenCheck,
  RefreshCw,
} from "lucide-react";
import {
  api,
  done,
  date,
  names,
  stages,
  type Report,
  type Row,
  type Connection,
  type Settings,
} from "./api";
import { Art } from "./Art";
import { Results, Trend } from "./Results";
import { Providers, Setup } from "./Setup";
import "@fontsource-variable/inter";
import "@fontsource-variable/space-grotesk";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "./style.css";

const pages = [
  { id: "check", label: "Check", I: GitPullRequest },
  { id: "history", label: "History", I: History },
  { id: "setup", label: "Action setup", I: Workflow },
  { id: "models", label: "Models", I: Settings2 },
];
const go = (path: string) => {
  if (location.hash === "#" + path) window.scrollTo(0, 0);
  else location.hash = path;
};
const route = () => location.hash.slice(1) || "check";
const valid = (s: string) =>
  /^https:\/\/github\.com\/[a-z\d-]{1,39}\/[a-z\d_.-]{1,100}\/pull\/[1-9]\d{0,9}\/?$/i.test(
    s,
  );
function App() {
  const [page, setPage] = useState(route),
    [dark, theme] = useState(() => localStorage.theme !== "light");
  const [url, setUrl] = useState(""),
    [error, fail] = useState(""),
    [busy, wait] = useState(false),
    [report, show] = useState<Report>(),
    [query, search] = useState(""),
    [rows, list] = useState<Row[]>([]),
    [cursor, more] = useState(""),
    [repo, selectRepo] = useState("");
  const [ready, setReady] = useState(false);
  const [cfg, configure] = useState<Settings>({ presets: [], server: null }),
    [saved, save] = useState<Connection[]>([]),
    [choice, choose] = useState<string>(localStorage.connection || "rules");
  const [toast, notify] = useState(""),
    [command, filter] = useState(""),
    [refresh, bump] = useState(0);
  const dialog = useRef<HTMLDialogElement>(null),
    box = useRef<HTMLInputElement>(null);
  const reportId = page.startsWith("report/") ? page.slice(7) : "";
  const options = [
    { id: "rules", label: "Rules only" },
    ...(cfg.server
      ? [
          {
            id: "server",
            label: names[cfg.server.provider] + " · " + cfg.server.model,
          },
        ]
      : []),
    ...saved.map((c) => ({
      id: c.id,
      label: names[c.provider] + " · " + c.model,
    })),
  ];
  function change(id: string) {
    choose(id);
    localStorage.connection = id;
  }
  async function loadModels() {
    const config = await api<Settings>("providers");
    const active = await api<Connection[]>("connections");
    configure(config);
    save(active);
    if (!localStorage.connection && config.server) change("server");
    else if (
      (localStorage.connection === "server" && !config.server) ||
      (localStorage.connection &&
        !["server", "rules"].includes(localStorage.connection) &&
        !active.some((c) => c.id === localStorage.connection))
    )
      change("rules");
  }
  useEffect(() => {
    loadModels()
      .catch((e) => fail(e.message))
      .finally(() => setReady(true));
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    localStorage.theme = dark ? "dark" : "light";
  }, [dark]);
  useEffect(() => {
    if (toast) {
      let t = setTimeout(() => notify(""), 3300);
      return () => clearTimeout(t);
    }
  }, [toast]);
  useEffect(() => {
    function nav() {
      setPage(route());
      fail("");
      search("");
      selectRepo("");
      show(undefined);
      window.scrollTo({ top: 0, behavior: "instant" });
      document.querySelector("main")?.focus({ preventScroll: true });
    }
    function key(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        palette();
        return;
      }
      if (
        dialog.current?.open ||
        /INPUT|SELECT|TEXTAREA/.test((e.target as Element)?.tagName) ||
        e.ctrlKey ||
        e.metaKey ||
        e.altKey
      )
        return;
      if (e.key === "/") {
        e.preventDefault();
        go("check");
        setTimeout(() => box.current?.focus(), 60);
      }
      if (e.key === "?") palette();
    }
    window.addEventListener("hashchange", nav);
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("hashchange", nav);
      window.removeEventListener("keydown", key);
    };
  }, []);
  function palette() {
    filter("");
    dialog.current?.showModal();
    dialog.current?.querySelector("input")?.focus();
  }
  useEffect(() => {
    if (!ready) return;
    let stop = false,
      t: number;
    async function poll() {
      try {
        if (reportId) {
          const r = await api<Report>("checks/" + encodeURIComponent(reportId));
          if (stop) return;
          show(r);
          if (!done(r)) t = window.setTimeout(poll, 1000);
        } else if (page === "history" || page === "check") {
          const r = await api<{ items: Row[]; next: string }>(
            "checks?q=" + encodeURIComponent(query),
          );
          if (stop) return;
          list(r.items);
          more(r.next);
          if (r.items.some((x) => !done(x))) t = window.setTimeout(poll, 2500);
        }
      } catch (e) {
        if (!stop) fail((e as Error).message);
      }
    }
    t = window.setTimeout(poll, query ? 250 : 140);
    return () => {
      stop = true;
      clearTimeout(t);
    };
  }, [page, query, refresh, ready]);
  async function loadMore() {
    wait(true);
    try {
      const r = await api<{ items: Row[]; next: string }>(
        "checks?q=" + encodeURIComponent(query) + "&cursor=" + cursor,
      );
      list([...rows, ...r.items]);
      more(r.next);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  async function submit(e: FormEvent) {
    e.preventDefault();
    fail("");
    if (!valid(url)) {
      fail(
        "Enter a public PR link like https://github.com/owner/repo/pull/123",
      );
      box.current?.focus();
      return;
    }
    wait(true);
    try {
      let r = await api<Row>("checks", "POST", { url, connection_id: choice });
      go("report/" + r.id);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  async function paste() {
    try {
      const value = (await navigator.clipboard.readText()).trim();
      setUrl(value);
      fail(valid(value) ? "" : "Clipboard does not contain a GitHub PR link.");
    } catch {
      fail("Use ⌘V or Ctrl+V to paste your link.");
    }
    box.current?.focus();
  }
  const commands = [
    ...pages.map((p) => ({ title: p.label, action: () => go(p.id) })),
    { title: "Toggle light / dark theme", action: () => theme(!dark) },
    {
      title: "Focus PR link   /",
      action: () => {
        go("check");
        setTimeout(() => box.current?.focus(), 60);
      },
    },
  ].filter((c) => c.title.toLowerCase().includes(command.toLowerCase()));
  const alert = error && (
    <div role="alert" className="error">
      <AlertTriangle />
      {error}
      <button
        type="button"
        className="icon"
        onClick={() => {
          fail("");
          bump((i) => i + 1);
        }}
        aria-label="Dismiss and refresh"
      >
        <X />
      </button>
    </div>
  );
  return (
    <>
      <header className="mast">
        <div className="wrap bar">
          <a
            className="logo"
            href="#check"
            onClick={() => window.scrollTo(0, 0)}
          >
            <svg width="38" height="38" viewBox="0 0 40 40" aria-hidden>
              <path
                d="M3 9 16 2h10l11 7-13 7H14zM3 15l11 7h10l13-7v6l-13 7H14L3 21zM3 27l11 7h10l13-7v5l-13 7H14L3 32z"
                fill="currentColor"
              />
            </svg>
            DocDrift
          </a>
          <nav>
            {pages.map(({ id, label, I }) => (
              <a
                key={id}
                onClick={() => {
                  if (page === id) window.scrollTo(0, 0);
                }}
                href={"#" + id}
                aria-current={
                  page === id || (reportId && id === "check")
                    ? "page"
                    : undefined
                }
              >
                <I />
                {label}
              </a>
            ))}
          </nav>
          <div className="flex gap-2 items-center">
            <button
              className="icon"
              aria-label="Toggle theme"
              onClick={() => theme(!dark)}
            >
              {dark ? <Sun /> : <Moon />}
            </button>
            <button
              className="shortcut"
              onClick={palette}
              aria-label="Command palette"
            >
              <Command /> K
            </button>
          </div>
        </div>
      </header>
      <main
        tabIndex={-1}
        className={page === "check" ? "wrap story" : "wrap workspace"}
      >
        {page !== "check" && alert}
        {page === "check" && (
          <>
            <div className="headingBlock">
              <p className="eyebrow">
                <span className="slashes" /> README DRIFT DETECTOR
              </p>
              <h1>
                Keep docs <br />
                <em>in sync.</em>
              </h1>
              <p className="intro">
                Find outdated README lines in a GitHub pull request and see
                exactly how to fix them.
              </p>
            </div>
            <div className="stage">
              <Art />
            </div>
            <div className="formBlock">
              <form onSubmit={submit} className="checkform">
                <label className="sr-only" htmlFor="link">
                  GitHub pull request
                </label>
                <div className="entry">
                  <div className="input">
                    <svg
                      aria-hidden
                      width="23"
                      height="23"
                      viewBox="0 0 24 24"
                      fill="currentColor"
                    >
                      <path d="M12 .7a11.5 11.5 0 0 0-3.63 22.41c.58.11.79-.25.79-.56l-.01-2.14c-3.21.7-3.89-1.36-3.89-1.36-.52-1.34-1.28-1.7-1.28-1.7-1.05-.71.08-.7.08-.7 1.16.08 1.77 1.2 1.77 1.2 1.03 1.76 2.69 1.25 3.35.95.1-.74.4-1.25.73-1.54-2.56-.29-5.25-1.28-5.25-5.69 0-1.26.45-2.29 1.19-3.1-.12-.29-.52-1.46.11-3.05 0 0 .97-.31 3.17 1.18a11 11 0 0 1 5.78 0c2.2-1.49 3.16-1.18 3.16-1.18.64 1.59.24 2.76.12 3.05a4.48 4.48 0 0 1 1.19 3.1c0 4.42-2.7 5.39-5.27 5.68.42.36.79 1.05.79 2.13l-.01 3.17c0 .31.21.67.8.56A11.5 11.5 0 0 0 12 .7Z" />
                    </svg>
                    <input
                      id="link"
                      ref={box}
                      type="text"
                      spellCheck="false"
                      autoComplete="off"
                      placeholder="Paste a public GitHub PR link"
                      value={url}
                      onChange={(e) => {
                        setUrl(e.target.value.trim());
                        fail("");
                      }}
                      onPaste={(e) => {
                        const s = e.clipboardData.getData("text").trim();
                        if (valid(s)) {
                          e.preventDefault();
                          setUrl(s);
                          fail("");
                          notify("Pull request link detected");
                        }
                      }}
                    />
                    {url ? (
                      <button
                        type="button"
                        className="icon"
                        aria-label="Clear URL"
                        onClick={() => {
                          setUrl("");
                          fail("");
                          box.current?.focus();
                        }}
                      >
                        <X />
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="paste"
                        title="Paste from clipboard"
                        aria-label="Paste from clipboard"
                        onClick={paste}
                      >
                        <Clipboard />
                      </button>
                    )}
                  </div>
                  <button className="primary" disabled={busy || !ready}>
                    {busy ? "Starting…" : "Check PR"}
                    <ArrowRight />
                  </button>
                </div>
                {alert}
                <div className="modelbar">
                  <div className="pick">
                    <Settings2 />
                    <select
                      value={choice}
                      aria-label="Analysis method"
                      onChange={(e) => change(e.target.value)}
                    >
                      {options.map((x) => (
                        <option key={x.id} value={x.id}>
                          {x.label}
                        </option>
                      ))}
                    </select>
                    <ChevronDown />
                  </div>
                  <span className="model-divider" aria-hidden />
                  <a href="#models">
                    {saved.length ? "Manage models" : "Connect AI"}
                    <ArrowUpRight />
                  </a>
                </div>
                {choice !== "rules" && (
                  <p className="model-notice">
                    The selected provider receives README text and code changes.
                  </p>
                )}
              </form>
            </div>
            <div className="chapterCue">
              <button
                onClick={() => {
                  const section = document.getElementById("recent");
                  section?.focus({ preventScroll: true });
                  section?.scrollIntoView({ block: "center" });
                }}
              >
                <ArrowDown /> Recent checks
              </button>
              <span>01 / 03</span>
            </div>
          </>
        )}
        {(page === "check" || page === "history") && (
          <section id="recent" tabIndex={-1} className="recent">
            {page === "check" && (
              <p className="eyebrow">
                <span className="slashes" />
                02 / ACTIVITY
              </p>
            )}
            <div className="titleRow">
              {page === "history" ? (
                <h1>Check history</h1>
              ) : (
                <h2>
                  Recent checks<span className="accent">.</span>
                </h2>
              )}
              {page === "check" ? (
                <a href="#history">
                  View history <ArrowRight />
                </a>
              ) : (
                <button
                  className="secondary"
                  onClick={() => bump((n) => n + 1)}
                >
                  <RefreshCw />
                  Refresh
                </button>
              )}
            </div>
            {page === "history" && (
              <>
                <input
                  type="search"
                  className="field mb-5"
                  placeholder="Search by repository or #PR"
                  aria-label="Search history"
                  value={query}
                  onChange={(e) => {
                    selectRepo("");
                    search(e.target.value);
                  }}
                />
                {(repo || rows.length > 0) && (
                  <Trend
                    key={
                      (repo || rows[0].repository) +
                      rows.map((r) => r.id + r.stage).join("")
                    }
                    repo={repo || rows[0].repository}
                  />
                )}
              </>
            )}
            {!rows.length ? (
              <div className="empty">
                <div className="emptyIcon">
                  <BookOpenCheck />
                </div>
                <div>
                  <h3>{query ? "No matching checks" : "No checks yet"}</h3>
                  <p>
                    {query
                      ? "Try another repository or pull request number."
                      : "Your first report will appear here after you check a pull request."}
                  </p>
                </div>
              </div>
            ) : (
              <div className="panel rows">
                {rows.slice(0, page === "check" ? 4 : undefined).map((r) => (
                  <div key={r.id} className="row">
                    <a href={"#report/" + r.id}>
                      <GitPullRequest />
                      <div className="grow min-w-0">
                        <strong>
                          {r.repository}{" "}
                          <span className="muted">#{r.pr_number}</span>
                        </strong>
                        <small>
                          {date(r.created_at)} · {names[r.provider]}
                        </small>
                      </div>
                      <div className="right">
                        <b>
                          {r.sync_score === null
                            ? stages[r.stage]
                            : r.sync_score + "% sync"}
                        </b>
                        {done(r) && r.stage !== "failed" && (
                          <small>{r.finding_count} findings</small>
                        )}
                      </div>
                      <ArrowUpRight />
                    </a>
                    {page === "history" && (
                      <button
                        className="secondary"
                        onClick={() => selectRepo(r.repository)}
                      >
                        Trend
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
            {page === "history" && cursor && (
              <button
                className="secondary mt-4"
                onClick={loadMore}
                disabled={busy}
              >
                Load more
              </button>
            )}
          </section>
        )}
        {page === "check" && (
          <section className="automate">
            <p className="eyebrow">
              <span className="slashes" />
              03 / AUTOMATION
            </p>
            <h2>
              Run on every <br />
              pull request<span className="accent">.</span>
            </h2>
            <p className="intro">
              Set up the GitHub Action to keep one review comment updated as the
              code changes.
            </p>
            <a className="primary" href="#setup">
              <Workflow />
              Set up GitHub Action
              <ArrowUpRight />
            </a>
            <button
              className="toTop"
              onClick={() => {
                window.scrollTo(0, 0);
                box.current?.focus({ preventScroll: true });
              }}
            >
              Back to top <ArrowDown />
            </button>
          </section>
        )}
        {reportId &&
          (report ? (
            <Results
              r={report}
              show={show}
              notify={notify}
              rerun={() => {
                setUrl(
                  "https://github.com/" +
                    report.repository +
                    "/pull/" +
                    report.pr_number,
                );
                go("check");
              }}
            />
          ) : (
            !error && <p role="status">Opening report…</p>
          ))}
        {page === "models" && (
          <Providers
            cfg={cfg}
            saved={saved}
            refresh={loadModels}
            change={change}
            notify={notify}
          />
        )}
        {page === "setup" && <Setup notify={notify} />}
      </main>
      <footer className="wrap">
        <span>
          DocDrift <b>/</b> README checks
        </span>
        <button onClick={palette}>
          <Keyboard /> Shortcuts <kbd>?</kbd>
        </button>
      </footer>
      <dialog
        ref={dialog}
        aria-label="Command palette"
        onClick={(e) => {
          if (e.target === dialog.current) dialog.current.close();
        }}
      >
        <div className="p-5">
          <div className="flex gap-2">
            <input
              className="field"
              placeholder="Search commands"
              aria-label="Search commands"
              value={command}
              onChange={(e) => filter(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && commands.length) {
                  dialog.current?.close();
                  commands[0].action();
                }
              }}
            />
            <button
              className="icon"
              aria-label="Close"
              onClick={() => dialog.current?.close()}
            >
              <X />
            </button>
          </div>
          {commands.map((c) => (
            <button
              className="cmd"
              key={c.title}
              onClick={() => {
                dialog.current?.close();
                c.action();
              }}
            >
              {c.title}
            </button>
          ))}
          {!commands.length && <p>No commands found.</p>}
          <small>⌘ / Ctrl + K opens commands · Esc closes</small>
        </div>
      </dialog>
      <div role="status" aria-live="polite">
        {toast && <div className="toast">{toast}</div>}
      </div>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);

import { useState, useEffect, useRef } from "react";
import { Copy, Download, Trash2, KeyRound } from "lucide-react";
import {
  api,
  copy,
  names,
  type Connection,
  type Notice,
  type Settings,
} from "./api";

export function Providers({
  cfg,
  saved,
  refresh,
  change,
  notify,
}: {
  cfg: Settings;
  saved: Connection[];
  refresh: () => Promise<void>;
  change: (id: string) => void;
  notify: Notice;
}) {
  const [name, pick] = useState("gemini"),
    [model, edit] = useState(""),
    [key, set] = useState(""),
    [proof, tested] = useState(""),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  const secret = useRef("");
  function clear() {
    secret.current = "";
    tested("");
    set("");
  }
  useEffect(() => {
    if (proof) {
      const t = setTimeout(() => {
        clear();
        fail("Test expired. Enter the key again.");
      }, 120000);
      return () => clearTimeout(t);
    }
  }, [proof]);
  async function submit() {
    wait(true);
    fail("");
    try {
      if (proof) {
        const { id } = await api<{ id: string }>("connections", "POST", {
          provider: name,
          model,
          key: secret.current,
          receipt: proof,
        });
        clear();
        change(id);
        await refresh();
        notify("Encrypted connection saved");
        location.hash = "check";
      } else {
        const { receipt } = await api<{ receipt: string }>(
          "connections/test",
          "POST",
          { provider: name, model, key },
        );
        secret.current = key;
        set("");
        tested(receipt);
      }
    } catch (e) {
      clear();
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  async function remove(id: string) {
    if (
      !confirm("Remove this saved key? Existing reports will stay available.")
    )
      return;
    try {
      await api("connections/" + id, "DELETE");
      await refresh();
      notify("Connection removed");
    } catch (e) {
      fail((e as Error).message);
    }
  }
  return (
    <section>
      <p className="eyebrow">MODEL SETTINGS</p>
      <h1>Connect a model</h1>
      <p className="intro">
        Use your own API key for contextual reviews, or stay with rules only.
      </p>
      <form
        className="panel blockpad mt-7"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <label>
            Provider
            <select
              className="field"
              disabled={busy || !!proof}
              value={name}
              onChange={(e) => {
                pick(e.target.value);
                edit("");
                clear();
              }}
            >
              {cfg.presets.map((p) => (
                <option value={p.id} key={p.id}>
                  {names[p.id]}
                </option>
              ))}
            </select>
          </label>
          <label>
            Model ID
            <input
              className="field"
              required
              disabled={busy || !!proof}
              value={model}
              onChange={(e) => edit(e.target.value)}
              placeholder="Exact model ID from your provider"
            />
          </label>
        </div>
        {!proof ? (
          <label className="block mt-4">
            API key
            <input
              className="field"
              required
              autoComplete="off"
              disabled={busy}
              type="password"
              value={key}
              onChange={(e) => set(e.target.value)}
              placeholder="Enter API key"
            />
          </label>
        ) : (
          <p role="status" className="accent mt-4">
            Connection verified. Save within two minutes.
          </p>
        )}
        <p className="muted my-4 break-all">
          {cfg.presets.find((p) => p.id === name)?.endpoint}
        </p>
        <p>
          Testing sends a small JSON request without repository data and may
          incur a charge. Saved keys are encrypted on the server and tied to
          this browser session. Saving the same provider and model replaces its
          key.
        </p>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        <div className="controls">
          <button className="primary" disabled={busy}>
            <KeyRound />
            {busy ? "Working…" : proof ? "Save encrypted" : "Test connection"}
          </button>
          {proof && (
            <button type="button" className="secondary" onClick={clear}>
              Cancel
            </button>
          )}
        </div>
      </form>
      <h2 className="mt-8 mb-3">Saved connections</h2>
      {!saved.length && (
        <p className="muted">No provider keys saved in this browser.</p>
      )}
      {saved.map((c) => (
        <div className="panel blockpad titleRow" key={c.id}>
          {names[c.provider]} · {c.model}
          <button className="secondary" onClick={() => remove(c.id)}>
            <Trash2 />
            Remove
          </button>
        </div>
      ))}
    </section>
  );
}
export function Setup({ notify }: { notify: Notice }) {
  const [done, set] = useState<number[]>(() =>
    JSON.parse(localStorage.steps || "[]"),
  );
  const [yaml, load] = useState<Record<string, string>>({});
  useEffect(() => {
    for (const name of ["docdrift.yml", "docdrift-publish.yml"])
      fetch("/setup/" + name)
        .then((res) => {
          if (!res.ok) throw Error();
          return res.text();
        })
        .then((t) => load((old) => ({ ...old, [name]: t })))
        .catch(() => notify("Build the Action bundle before installation."));
  }, []);
  const steps = [
    "Extract the Action bundle into your repository root. Include the hidden .github directory.",
    "In GitHub Settings → Environments, create docdrift. Restrict deployments to your default branch. Add LLM_API_KEY as an environment secret.",
    "Add LLM_PROVIDER and LLM_MODEL as environment variables. Choose openai, gemini, anthropic or xai and the exact model ID.",
    "Merge the workflows and bundled Action into the default branch. Open a pull request and check the Actions tab for the notification and publisher runs.",
  ];
  return (
    <section>
      <p className="eyebrow">GITHUB ACTION</p>
      <h1>Review every pull request</h1>
      <p className="intro">
        Install two workflows. Only the trusted publisher uses your model key.
      </p>
      <div className="panel blockpad mt-7">
        <div className="titleRow">
          <h2>{done.length} of 4 steps</h2>
          <progress aria-label="Setup progress" value={done.length} max={4} />
        </div>
        {steps.map((s, i) => (
          <label className="step" key={i}>
            <input
              type="checkbox"
              checked={done.includes(i)}
              onChange={() => {
                const next = done.includes(i)
                  ? done.filter((n) => n !== i)
                  : [...done, i];
                set(next);
                localStorage.steps = JSON.stringify(next);
              }}
            />
            {s}
          </label>
        ))}
        <a className="primary mt-5" href="/setup/DocDrift-Action.zip" download>
          <Download />
          Download Action bundle
        </a>
      </div>
      <h2 className="mt-7 mb-3">Workflow files</h2>
      <p className="muted mb-3">
        The publisher also needs the bundled .github/docdrift directory. Never
        paste an API key into YAML.
      </p>
      {Object.entries(yaml).map(([name, text]) => (
        <details className="panel blockpad mb-3" key={name}>
          <summary>{name}</summary>
          <button className="secondary" onClick={() => copy(text, notify)}>
            <Copy />
            Copy workflow
          </button>
          <pre>{text}</pre>
        </details>
      ))}
      {["LLM_PROVIDER", "LLM_MODEL", "LLM_API_KEY"].map((s) => (
        <button
          key={s}
          className="secondary mr-2 mb-2"
          onClick={() => copy(s, notify)}
        >
          <Copy />
          {s}
        </button>
      ))}
    </section>
  );
}

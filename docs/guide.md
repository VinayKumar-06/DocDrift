# Using DocDrift

Extract the release ZIP, open a terminal in the DocDrift folder and run the following command.

```sh
sh start.sh
```

Open [DocDrift on this computer](http://127.0.0.1:8766). Python 3.12 or newer and package registry access are needed for first-time setup. The release includes a built web client. A checkout without it needs Node.js 22 and npm. Stop the server with Ctrl+C. The URL is local to this computer.

1. Paste a link such as [psf/requests#7616](https://github.com/psf/requests/pull/7616) and select **Check PR**.
2. **Rules only** checks literal substitutions without sending code to a model. Commands, route names, ports and environment variables are the main targets. A clean rules check cannot rule out changes in meaning.
3. For an AI review, open **Models**, select a provider, enter an enabled API model ID and its API key. Test the connection and choose **Save encrypted**. Testing can incur a small API charge. Model checks send the README and changed lines to the selected provider. Choose a connection on the Check page. A failed model check never silently switches providers or falls back to local rules.
4. Review findings against the code. Copy fixes or export Markdown. Fixed, ignored and wrong are review states with undo. They never alter a previously measured score. Run another check to verify a fix.
5. Search History by repository or PR number. The browser session expires after 30 days. Summaries can be shared as text. Report URLs remain private to this browser.

Use **Ctrl/⌘ + K** for commands, **/** for the PR input, **?** for shortcut help and Escape to dismiss the palette. Both themes support reduced motion.

### Explore the 3D interface

Version 1.1 updates the web interface and keeps the same checking engine. Scroll from the checker to recent reviews and Action setup. On wide screens the layers stay in view as they separate, rotate and reconnect. On narrow screens the model moves with the page so the input stays easy to reach.

Drag horizontally or focus the model and use the arrow keys. Press **Home** to reset rotation. **Pause motion** freezes the animation and saves that preference in this browser. With reduced motion enabled, the model starts paused. The checker loads independently of the 3D renderer and can run with the lighter CSS illustration if WebGL 2 is unavailable.

## What the numbers mean

The sync meter rounds down the percentage of nonblank README lines with no validated finding. Partial checks have no score. A high score can still hide one significant problem. File coverage describes retrieved patches. The model may misunderstand valid evidence. Verify commands before using them.

GitHub supplies commit IDs, the root file at the head SHA, and numbered additions and deletions. The engine discards nonexistent citations, unsupported fixes and conflicting replacements. Missing hunks cause a partial result or an explicit failure. A missing README, private or deleted fork, GitHub rate limit, bad API key and invalid model JSON each prevent a clean result.

## Configuration

The local launcher loads an optional trusted .env file. Copy .env.example before editing it. Never commit secrets. Shared defaults are optional. For a public service, read [Deployment](../deploy/README.md) first.

| Setting | Use |
| --- | --- |
| LLM_PROVIDER | openai, gemini, anthropic, xai or custom |
| LLM_MODEL | Exact API model ID |
| LLM_API_KEY | Optional shared server secret or CLI credential |
| LLM_BASE_URL | Approved HTTPS API root for custom providers only |
| LLM_PROTOCOL | chat or responses for a custom provider |
| GITHUB_TOKEN | Optional GitHub read token for increased API capacity |
| DOCDRIFT_MASTER_KEY | Base64 encoding of 32 random bytes. Required for HTTPS deployments |
| DOCDRIFT_DATA | Persistent directory containing SQLite. Local default is .data/local |
| DOCDRIFT_ORIGIN | Exact client origin with scheme and port |
| DOCDRIFT_DAILY_CALLS | Daily limit on accepted shared-model jobs. Default is 50 |

Only model IDs supported by the provider and protocol can be used. OpenAI and xAI use Responses, Gemini uses compatible Chat Completions, and Claude uses native Messages. An API subscription or credits may be required. The app checks a connection with a separate short request before saving it. Guard the deployment secret separately from database backups. The running server must be able to decrypt selected keys. Local mode generates a master key in a private file. Local data should stay on a trusted computer.

The web API accepts five checks and five connection probes per session and client address per ten minutes. It uses two asynchronous jobs, a 32-job queue limit, a 4 KiB request limit, a 64 KiB README limit, up to 100 files, a 96 KiB diff budget, a 256 KiB model input limit and a 90-second execution deadline. The optional provider probe makes a real call. Scope restrictions, connection testing, receipt verification, review revisions and persistence live in src/docdrift/api. The shared engine lives in src/docdrift/core.

## Install the GitHub Action

Open **Action setup** in the app. Download the bundle and extract it into the target repository's root. Review the .github directory before merging it. The two workflows call the copy of the same Python engine included in .github/docdrift. You can also build the bundle from source with `python3 scripts/bundle.py` and extract `dist/setup/DocDrift-Action.zip`.

Create an environment called **docdrift** restricted to the trusted default branch. Set the environment secret **LLM_API_KEY** and variables **LLM_PROVIDER** and **LLM_MODEL**. For a keyless literal check use **LLM_PROVIDER=rules** and omit the key and model. GitHub Actions permissions must allow PR comments.

The pull_request notification has no checkout, secrets or write permissions. A workflow_run publisher checks out the bundled Action at its own trusted workflow SHA, verifies the originating workflow and PR, and fetches changes through the GitHub API. It never executes checked PR code or uses artifacts from it. It updates one comment identified by bot identity and marker. Ambiguous or stale PRs are skipped. GitHub job permissions, fork approvals and environment protection still apply. See [GitHub workflow security](https://docs.github.com/en/actions/reference/security/secure-use).

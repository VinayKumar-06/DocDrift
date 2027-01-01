<p align="center">
  <img src="docs/assets/cover.jpg" width="100%" alt="DocDrift — Keep docs in sync. A README drift detector for GitHub pull requests.">
</p>

<p align="center">
  <strong>Catch outdated README instructions before a pull request merges.</strong><br>
  See the exact line, the code that changed and a replacement you can copy.
</p>

<p align="center">
  <a href="https://github.com/VinayKumar-06/DocDrift/actions/workflows/tests.yml"><img alt="DocDrift CI" src="https://github.com/VinayKumar-06/DocDrift/actions/workflows/tests.yml/badge.svg?branch=main"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-c1fa39?style=flat&amp;labelColor=222527"></a>
  <a href="eval/cases.json"><img alt="20 labelled cases" src="https://img.shields.io/badge/labelled_cases-20-c1fa39?style=flat&amp;labelColor=222527"></a>
</p>

<p align="center">
  <a href="#quick-start"><strong>Quick start</strong></a>　·　
  <a href="#github-action"><strong>GitHub Action</strong></a>　·　
  <a href="docs/guide.md"><strong>Model setup</strong></a>　·　
  <a href="https://github.com/VinayKumar-06/DocDrift/releases"><strong>Releases</strong></a>
</p>

## What does a warning look like?

A pull request changes the default port in `server.py`. Someone following the README would still connect to the old port. DocDrift pairs the change with the instruction that needs updating.

**Code evidence** · [`server.py`, line 1](eval/cases.json)

```diff
- PORT = 3000
+ PORT = 8080
```

**Suggested fix** · `README.md`, line 3

```diff
- Port: 3000
+ Port: 8080
```

This example comes from the [labelled port-default case](eval/cases.json). The [rules replay](eval/rules-results.json) checks the line, evidence file, evidence line and replacement text together.

## Quick start

Use a public GitHub pull request. **Rules mode needs no model key.** Start with the [prebuilt app](https://github.com/VinayKumar-06/DocDrift/releases/latest) and run `sh start.sh` inside the extracted DocDrift folder, or build from source with Python 3.12+ and Node.js 22 on macOS or Linux.

```sh
git clone https://github.com/VinayKumar-06/DocDrift.git
cd DocDrift
sh start.sh
```

Open [localhost on port 8766](http://127.0.0.1:8766), paste a [public PR link](https://github.com/psf/requests/pull/7616) and select **Check PR**. The first run downloads dependencies. Use **Ctrl/⌘ + K** for shortcuts.

| Choose a mode | What it checks | Where the code goes |
| --- | --- | --- |
| **Rules only** | Literal changes to ports, flags, routes, commands, pinned pip versions and variable names | Reads GitHub and compares locally |
| **Model-assisted** | Additional contradictions that need context | Sends the numbered README and patch data to your selected provider |

Connect OpenAI, Gemini, Claude, Grok or a configured OpenAI-compatible endpoint under **Models**. Saved API keys are encrypted on the server. [Configure a provider and review limits →](docs/guide.md#configuration)

<details>
<summary><strong>Use the command line without building the frontend</strong></summary>

From the repository root, run the following.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
docdrift --rules https://github.com/psf/requests/pull/7616
```

Read the JSON on stdout and progress on stderr. Exit code 0 means the check completed, 2 means it failed and 3 means coverage was partial. A completed check may contain findings.

</details>

## Review a pull request

- **Trace each finding.** Compare the original line and proposed replacement beside the changed code. The shared engine rejects nonexistent lines and unsupported citations.
- **Review at your pace.** Filter by status or confidence, copy fixes, undo a decision or export Markdown. Marking a finding fixed never edits your repository.
- **Track changes.** Search past checks and inspect the score trend for a repository. A partial diff is labelled and receives no sync score.

<p align="center">
  <a href="docs/assets/desktop.jpg"><img src="docs/assets/desktop.jpg" width="74%" alt="Desktop checker with the pull request input and 3D assembly"></a>
  &nbsp;
  <a href="docs/assets/mobile.jpg"><img src="docs/assets/mobile.jpg" width="21.6%" alt="DocDrift checker at a 375 pixel mobile viewport"></a>
</p>

## GitHub Action

Download the [Action bundle](https://github.com/VinayKumar-06/DocDrift/releases/latest/download/DocDrift-Action.zip) or run `python3 scripts/bundle.py` to build it locally.

1. Extract the ZIP at the root of the target repository. Review and commit the included `.github` files to its default branch.
2. Create a GitHub environment named `docdrift` restricted to that trusted branch. Set the environment variable `LLM_PROVIDER` to `rules` for keyless checks.
3. Open a PR. The publisher needs permission to write pull request comments. Later runs update the same comment.

The `pull_request` workflow only sends a notification. The separate publisher loads trusted code from the default branch and reads the PR through GitHub’s API. [Setup and model secrets](docs/guide.md#install-the-github-action) · [Workflow files](examples/workflows) · [Security policy](SECURITY.md)

## How accurate is it?

The rules engine returned **10 correct findings, 0 false alarms and 3 misses** across 20 authored cases, eight of them clean. This small regression set measures specific examples. Performance on unfamiliar repositories can differ.

| Precision | Recall | False alarms per case | Median local time |
| ---: | ---: | ---: | ---: |
| 100% | 76.9% | 0 | 0.0574 ms |

Timing covers parsing through validation in memory. It excludes GitHub requests, model calls and queue time. Misses include a removed flag, a multi-token command and a variable example. [Inspect the results](eval/rules-results.json) or [run the evaluation](CONTRIBUTING.md).

## Project guide

[Python engine](src/docdrift/core) · [FastAPI and SQLite](src/docdrift/api) · [React and Three.js](web/src) · [Deployment](deploy/README.md) · [Changelog](CHANGELOG.md)

Found a false alarm or a missed change? [Share a small example](https://github.com/VinayKumar-06/DocDrift/issues/new?template=accuracy.yml) or [contribute a regression test](CONTRIBUTING.md).

DocDrift is open source under the [MIT license](LICENSE). Bundled fonts, icons and libraries retain their [original notices](docs/licenses).

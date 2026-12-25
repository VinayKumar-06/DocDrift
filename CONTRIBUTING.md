# Contributing to DocDrift

A good first contribution is a small example of an incorrect or missed warning. [Open an accuracy report](https://github.com/VinayKumar-06/DocDrift/issues/new?template=accuracy.yml) with a public example, the README line, the exact code change and the expected result. Report vulnerabilities [privately](SECURITY.md).

## Run the checks

Use Python 3.12 or newer and Node.js 22. From the project root on macOS or Linux, run the following.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[web,test]'
for suite in core api action; do python -m unittest discover -s "tests/$suite" || exit 1; done
python eval/run.py
python scripts/bundle.py
(cd web && npm ci && npm run build)
sh start.sh
```

Keep the API running. In a second terminal, run the browser tests against the built client.

```sh
cd web
npx playwright install chromium
TEST_ORIGIN=http://127.0.0.1:8766 npm test
```

The browser suite starts fresh sessions at 375 and 1280 pixels. Rebuild the client after UI changes. The evaluation command prints a JSON report and needs no API key.

## Send a change

1. Fork the repository, branch from main and make one focused change. Explain the user-facing effect.
2. Add a regression test near the affected code. For a new matching rule include a similar example that should stay quiet.
3. If the evaluation set changes, explain the labels and regenerate the baseline with `python eval/run.py > eval/rules-results.json`. Review changed misses and false alarms individually.
4. For visual changes, check keyboard controls, reduced motion, light and dark themes, and a narrow viewport.
5. Open a pull request with your test output. Keep tokens, databases, local configuration and generated builds out of commits.

Contributions are distributed under the project’s [MIT license](LICENSE). Please keep feedback specific, constructive and respectful.

"""Package an explicit allowlist. Never copy .env, local databases or private keys."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import sys
import json

root = Path(__file__).resolve().parents[1]
version = json.loads((root / "web/package.json").read_text())["version"]
out = Path(sys.argv[1]) if len(sys.argv) > 1 else root / f"dist/DocDrift-{version}.zip"
out.parent.mkdir(parents=True, exist_ok=True)
names = [
    ".gitignore",
    ".dockerignore",
    ".env.example",
    "README.md",
    "pyproject.toml",
    "action.yml",
    "Dockerfile",
    "start.sh",
    "LICENSE",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "CHANGELOG.md",
    ".gitattributes",
    "deploy/README.md",
    "web/index.html",
    "web/tsconfig.json",
    "web/vite.config.ts",
    "web/playwright.config.ts",
    "web/package.json",
    "web/package-lock.json",
    "eval/cases.json",
    "eval/rules-results.json",
    "eval/run.py",
]
for pattern in [
    ".github/**/*.yml",
    ".github/*.md",
    "docs/*.md",
    "docs/assets/*.jpg",
    "examples/workflows/*.yml",
    "src/docdrift/**/*.py",
    "src/docdrift/api/*.sql",
    "tests/**/*.py",
    "web/src/*",
    "web/tests/*.ts",
    "web/dist/**/*",
    "dist/setup/*",
    "scripts/*.py",
    "docs/licenses/*.txt",
    "docs/licenses/README.md",
]:
    names.extend(str(p.relative_to(root)) for p in root.glob(pattern) if p.is_file())
assert "web/dist/index.html" in names and "dist/setup/DocDrift-Action.zip" in names
with ZipFile(out, "w", ZIP_DEFLATED) as z:
    for name in sorted(set(names)):
        z.write(root / name, "DocDrift/" + name)
with ZipFile(out) as z:
    assert z.testzip() is None
    print(out, len(z.namelist()), "files")

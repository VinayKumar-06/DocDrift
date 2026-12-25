"""Build portable, reviewable workflows, without any third-party token or repository upload."""

from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from shutil import copyfile

root = Path(__file__).resolve().parents[1]
out = root / "dist/setup"
out.mkdir(parents=True, exist_ok=True)
with ZipFile(out / "DocDrift-Action.zip", "w", ZIP_DEFLATED) as z:
    for f in sorted((root / "examples/workflows").glob("*.yml")):
        copyfile(f, out / f.name)
        z.write(f, ".github/workflows/" + f.name)
    for f in [
        root / "LICENSE",
        root / "action.yml",
        root / "src/docdrift/__init__.py",
        root / "src/docdrift/action.py",
        *sorted((root / "src/docdrift/core").glob("*.py")),
    ]:
        if f.name != "vault.py":
            z.write(f, ".github/docdrift/" + str(f.relative_to(root)))

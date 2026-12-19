"""Stage the UI and Python package outside the checkout, then build both archives."""

import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
dist = root / "dist"
frontend = root / "frontend" / "dist"
if not all(
    (frontend / name).is_file() for name in ("index.html", "docs.html", "third-party-licenses.txt")
):
    raise SystemExit("Run pnpm --dir frontend run build first")
with tempfile.TemporaryDirectory() as temp:
    staging = Path(temp)
    for name in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copy2(root / name, staging / name)
    shutil.copytree(root / "src", staging / "src", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(frontend, staging / "src" / "tracelens" / "static")
    for path in (root / "examples").glob("*/*"):
        if (
            path.name
            in {"main.py", "baseline.py", "candidate.py", "candidate_fixed.py", "tracelens.toml"}
            and path.is_file()
            and not path.is_symlink()
        ):
            dest = staging / "src/tracelens" / path.relative_to(root)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
    subprocess.run(["uv", "build", "--out-dir", str(dist)], cwd=staging, check=True)
    with zipfile.ZipFile(max(dist.glob("*.whl"), key=lambda path: path.stat().st_mtime)) as wheel:
        assert "tracelens/static/index.html" in wheel.namelist()
        assert "tracelens/static/docs.html" in wheel.namelist()
        assert "tracelens/examples/checkout/tracelens.toml" in wheel.namelist()

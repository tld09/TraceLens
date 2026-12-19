"""Build a self-contained, per-user Windows launcher using .NET Framework and CPython."""

import csv
import hashlib
import io
import os
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
import zipfile
from importlib.metadata import distribution
from pathlib import Path

from packaging.requirements import Requirement

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = Path(sys.base_prefix)
SITE = Path("Lib/site-packages")
UI = ROOT / "frontend/dist"
OUTPUT = ROOT / "dist/TraceLens.exe"
SDK = "Microsoft.Web.WebView2.1.0.2903.40.nupkg"
SDK_HASH = "ef128016dd1e51c59178c827ed5b8aa3322c57afa8675d930f8109505542ad74"


def webview(folder):
    package = ROOT / ".tools" / SDK
    if not package.exists():
        package.parent.mkdir(exist_ok=True)
        url = "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/1.0.2903.40/"
        urllib.request.urlretrieve(url + SDK.lower(), package)
    if hashlib.sha256(package.read_bytes()).hexdigest() != SDK_HASH:
        raise SystemExit("WebView2 SDK checksum mismatch")
    with zipfile.ZipFile(package) as sdk:
        for member in (
            "lib/net462/Microsoft.Web.WebView2.Core.dll",
            "lib/net462/Microsoft.Web.WebView2.WinForms.dll",
            "runtimes/win-x64/native/WebView2Loader.dll",
            "LICENSE.txt",
            "NOTICE.txt",
        ):
            target = folder / Path(member).name
            target.write_bytes(sdk.read(member))
            # Avoid generating a new per-user runtime for unchanged SDK binaries.
            os.utime(target, (946684800, 946684800))
            yield target, Path("WebView2") / target.name


def packages():
    pending = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    seen = set()
    while pending:
        req = Requirement(pending.pop())
        if req.marker and not req.marker.evaluate():
            continue
        dist = distribution(req.name)
        if dist.name in seen:
            continue
        seen.add(dist.name)
        pending.extend(dist.requires or [])
        for file in dist.files or []:
            if ".." not in file.parts and file.suffix != ".pyc":
                yield Path(dist.locate_file(file)), SITE / file


def files():
    for name in (
        "python.exe",
        "LICENSE.txt",
        "python3.dll",
        "python312.dll",
        "vcruntime140.dll",
        "vcruntime140_1.dll",
    ):
        yield BASE / name, Path(name)
    for name in ("DLLs", "Lib", "tcl"):
        for path in (BASE / name).rglob("*"):
            rel = path.relative_to(BASE)
            if set(rel.parts) & {
                "site-packages",
                "__pycache__",
                "idlelib",
                "ensurepip",
                "turtledemo",
            }:
                continue
            if path.is_file() and not path.name.startswith("_test"):
                if path.suffix.lower() in {".pem", ".key", ".sqlite", ".sqlite3", ".env"}:
                    raise SystemExit(f"Unexpected runtime file {rel}. Build with clean CPython.")
                yield path, rel
    yield from packages()
    yield ROOT / "LICENSE", Path("TraceLens-LICENSE.txt")
    yield HERE / "server.py", Path("server.py")
    for path in (ROOT / "src/tracelens").glob("*.py"):
        yield path, SITE / "tracelens" / path.name
    for path in UI.rglob("*"):
        if path.is_file():
            yield path, SITE / "tracelens/static" / path.relative_to(UI)
    for path in (ROOT / "examples").glob("*/*"):
        if path.name in {
            "main.py",
            "baseline.py",
            "candidate.py",
            "candidate_fixed.py",
            "tracelens.toml",
        }:
            yield path, path.relative_to(ROOT)


def build():
    if sys.platform != "win32" or sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32:
        raise SystemExit("Use 64-bit Python 3.12 on Windows")
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    required = ("index.html", "docs.html", "tracelens.ico", "third-party-licenses.txt")
    if not all((UI / name).is_file() for name in required):
        raise SystemExit("Build the frontend with its icon and notices first")
    OUTPUT.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUTPUT.parent) as temp:
        folder = Path(temp).resolve()
        archive = folder / "app.zip"
        desktop = list(webview(folder))
        included = {}
        for src, relative in [*desktop, *files()]:
            included.setdefault(relative.as_posix(), src)
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
            for name, src in sorted(included.items()):
                # Checkouts and dependency installs have different filesystem timestamps.
                info = zipfile.ZipInfo(name, date_time=(2000, 1, 1, 0, 0, 0))
                data = src.read_bytes()
                if name.endswith(".dist-info/RECORD"):
                    # The environment's console wrappers contain absolute paths.
                    # Only list files actually shipped in the embedded runtime.
                    record = io.StringIO(newline="")
                    writer = csv.writer(record)
                    for row in csv.reader(io.StringIO(data.decode("utf-8"))):
                        if row and (SITE / row[0]).as_posix() in included:
                            writer.writerow(row)
                    data = record.getvalue().encode("utf-8")
                z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=5)
        key = hashlib.sha256(archive.read_bytes()).hexdigest()[:20]
        launcher = folder / "Launcher.cs"
        launcher.write_text(
            (HERE / "Launcher.cs").read_text(encoding="utf-8").replace("BUILD_HASH", key),
            encoding="utf-8-sig",
        )
        subprocess.run(
            [
                csc,
                "/nologo",
                "/target:winexe",
                "/platform:x64",
                "/optimize+",
                "/reference:System.IO.Compression.dll",
                "/reference:System.IO.Compression.FileSystem.dll",
                "/reference:System.Drawing.dll",
                "/reference:System.Windows.Forms.dll",
                f"/reference:{folder / 'Microsoft.Web.WebView2.Core.dll'}",
                f"/reference:{folder / 'Microsoft.Web.WebView2.WinForms.dll'}",
                "/codepage:65001",
                f"/win32icon:{UI / 'tracelens.ico'}",
                f"/resource:{archive},app.zip",
                f"/out:{folder / OUTPUT.name}",
                launcher,
                HERE / "Desktop.cs",
            ],
            check=True,
        )
        (folder / OUTPUT.name).replace(OUTPUT)
        print(f"{OUTPUT} ({OUTPUT.stat().st_size:,} bytes) runtime {key}")


if __name__ == "__main__":
    build()

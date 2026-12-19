"""Build a local Mac/Linux verification kit from the release wheel and uv.lock."""

import hashlib
import re
import subprocess
import tomllib
import urllib.request
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
dist = root / "dist"
cache = root / ".tools/kitdeps"


def build():
    cache.mkdir(parents=True, exist_ok=True)
    (wheel,) = dist.glob("tracelens-*.whl")
    requirements = subprocess.check_output(
        [
            "uv",
            "export",
            "--locked",
            "--no-dev",
            "--no-emit-project",
            "--no-header",
            "--no-annotate",
        ],
        cwd=root,
        text=True,
    )
    packages = set(re.findall(r"^([\w-]+)==", requirements, flags=re.M)) - {"colorama"}
    version = wheel.name.split("-")[1]
    requirements += (
        f"\ntracelens=={version} --hash=sha256:{hashlib.sha256(wheel.read_bytes()).hexdigest()}\n"
    )
    lock = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    files = {wheel.name: wheel}
    for package in lock["package"]:
        if package["name"] not in packages:
            continue
        selected = []
        for item in package["wheels"]:
            name = item["url"].rsplit("/", 1)[1]
            if not (
                name.endswith("-none-any.whl")
                or re.search(
                    r"-cp(31[2345])-cp\1-(?:macosx|manylinux|musllinux).*(?:x86_64|aarch64|arm64)\.whl$",
                    name,
                )
            ):
                continue
            path = cache / name
            if not path.exists():
                with urllib.request.urlopen(item["url"], timeout=90) as response:
                    data = response.read()
                if "sha256:" + hashlib.sha256(data).hexdigest() != item["hash"]:
                    raise ValueError(f"Unexpected download for {name}")
                path.write_bytes(data)
            if "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest() != item["hash"]:
                raise ValueError(f"Invalid cached file {name}")
            selected.append(name)
            files[name] = path
        if not selected:
            raise ValueError(f"No portable wheel for {package['name']}")
        packages.remove(package["name"])
    if packages:
        raise ValueError(f"Missing dependencies {packages}")
    out = dist / f"TraceLens-{version}-Mac-Linux.zip"
    with zipfile.ZipFile(out, "w") as archive:

        def add(name, data):
            archive.writestr(zipfile.ZipInfo("TraceLens/" + name), data)

        add("requirements.txt", requirements.encode())
        for name, path in sorted(files.items()):
            add("wheels/" + name, path.read_bytes())
        for name in (
            "scripts/verify.sh",
            "scripts/smoke.py",
            "LICENSE",
            "README.md",
            "SECURITY.md",
        ):
            add(Path(name).name, (root / name).read_bytes().replace(b"\r\n", b"\n"))
        add(
            "START.txt",
            b"""TraceLens local preview for macOS and Linux
Use standard CPython 3.12 through 3.15 with venv and pip.
Open a terminal in this extracted directory and run

    sh verify.sh --demo

The offline check installs a temporary environment and runs the bundled
broken and fixed examples. Expect 7 and 0 violations. Open the printed
local address and try Run comparison. Only run trusted code. Press Ctrl+C
to stop the server. The temporary environment and history are discarded.
For verification without the interactive workspace use sh verify.sh.
Nothing is uploaded. See SECURITY.md and README.md before using real projects.
""",
        )
    print(out, len(files), "wheels")


if __name__ == "__main__":
    build()

"""Read-only Git adapter. Resolve names to commits before creating archives."""

import stat
import subprocess
import zipfile
from pathlib import Path

from .execution import inside
from .models import Data


def git(root: Path, *args: str) -> str:
    p = subprocess.run(
        ["git", "--no-optional-locks", "-C", str(root), *args],
        # The desktop server's stdin is its shutdown pipe. Git must never inherit it.
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        capture_output=True,
        encoding="utf8",
        errors="replace",
        timeout=60,
    )
    if p.returncode:
        raise ValueError(p.stderr.strip() or "Git operation failed")
    return p.stdout.strip()


def resolve(root: Path, ref: str) -> str:
    return git(root, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")


def references(root: Path) -> Data:
    return dict(
        branches=git(root, "branch", "--format=%(refname:short)").splitlines(),
        commits=git(root, "log", "-80", "--format=%h %s").splitlines(),
        changed=git(root, "status", "--short").splitlines(),
    )


def materialize(root: Path, ref: str, directory: Path) -> tuple[Path, str]:
    if Path(git(root, "rev-parse", "--show-toplevel")).resolve() != root.resolve():
        raise ValueError("Select the repository root")
    if ref == "WORKTREE":
        return root, "WORKTREE"
    oid = resolve(root, ref)
    archive = directory.with_suffix(".zip")
    git(root, "archive", "--format=zip", "-o", str(archive), oid)
    directory.mkdir()
    with zipfile.ZipFile(archive) as z:
        for member in z.infolist():
            if stat.S_ISLNK(member.external_attr >> 16):
                raise ValueError(
                    "Git archive contains a symlink. Use a project copy without links."
                )
            inside(directory, member.filename)
            z.extract(member, directory)
    return directory, ref + " @ " + oid[:10] + " " + git(root, "log", "-1", "--format=%s", oid)

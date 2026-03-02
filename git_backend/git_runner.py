# git_backend/git_runner.py
from __future__ import annotations
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

@dataclass(frozen=True)
class GitResult:
    args: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str

class GitError(RuntimeError):
    def __init__(self, message: str, result: GitResult | None = None) -> None:
        super().__init__(message)
        self.result = result

def run_git(repo_root: Path, args: Sequence[str]) -> GitResult:
    cmd = ["git", *args]

    kwargs = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

    p = subprocess.run(
        cmd,
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        shell=False,
        **kwargs,
    )
    return GitResult(tuple(cmd), p.returncode, p.stdout, p.stderr)

def run_git_ok(repo_root: Path, args: Sequence[str]) -> GitResult:
    res = run_git(repo_root, args)
    if res.returncode != 0:
        msg = res.stderr.strip() or res.stdout.strip() or f"Git command failed: {' '.join(res.args)}"
        raise GitError(msg, res)
    return res

def is_git_repo(path: Path) -> bool:
    if not path.exists() or not path.is_dir():
        return False
    res = run_git(path, ["rev-parse", "--is-inside-work-tree"])
    return res.returncode == 0 and res.stdout.strip().lower() == "true"
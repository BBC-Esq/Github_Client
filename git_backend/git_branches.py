# git_backend/git_branches.py
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from git_backend.git_runner import run_git_ok, GitError
from git_backend.git_sync import is_dirty, stash_push, stash_pop

@dataclass(frozen=True)
class BranchList:
    current: str
    local: List[str]
    remote: List[str]

def get_current_branch(repo_root: Path) -> str:
    res = run_git_ok(repo_root, ["rev-parse", "--abbrev-ref", "HEAD"])
    return res.stdout.strip()

def list_local_branches(repo_root: Path) -> List[str]:
    res = run_git_ok(repo_root, ["for-each-ref", "refs/heads", "--format=%(refname:short)"])
    lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
    return sorted(lines, key=lambda s: s.lower())

def list_remote_branches(repo_root: Path, remote_name: str = "origin") -> List[str]:
    res = run_git_ok(repo_root, ["for-each-ref", f"refs/remotes/{remote_name}", "--format=%(refname:short)"])
    lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
    lines = [ln for ln in lines if not ln.endswith("/HEAD")]
    return sorted(lines, key=lambda s: s.lower())

def get_branches(repo_root: Path) -> BranchList:
    current = get_current_branch(repo_root)
    local = list_local_branches(repo_root)
    remote = list_remote_branches(repo_root, "origin")
    return BranchList(current=current, local=local, remote=remote)

def ensure_local_branch_from_remote(repo_root: Path, local_branch: str, remote_ref: str) -> None:
    run_git_ok(repo_root, ["switch", "--track", "-c", local_branch, remote_ref])

def switch_branch(repo_root: Path, target: str, allow_stash: bool) -> str:
    dirty = is_dirty(repo_root)
    stash_made = False
    if dirty:
        if not allow_stash:
            raise GitError(
                "You have local uncommitted changes.\n\n"
                "Stash or publish your changes before switching branches.",
                None,
            )
        stash_made = stash_push(repo_root, "RepoPublisher autosave (branch switch)")

    try:
        run_git_ok(repo_root, ["switch", target])
    except GitError:
        branches = get_branches(repo_root)
        origin_ref = f"origin/{target}"
        if origin_ref in branches.remote:
            ensure_local_branch_from_remote(repo_root, target, origin_ref)
        else:
            raise

    if stash_made:
        stash_pop(repo_root)

    return get_current_branch(repo_root)

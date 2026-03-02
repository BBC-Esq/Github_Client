# git_backend/git_sync.py
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from git_backend.git_runner import run_git_ok, GitError

@dataclass(frozen=True)
class RemoteState:
    has_upstream: bool
    ahead: int
    behind: int
    diverged: bool

def fetch(repo_root: Path) -> None:
    run_git_ok(repo_root, ["fetch", "--prune"])

def has_upstream(repo_root: Path) -> bool:
    res = run_git_ok(repo_root, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"])
    return bool(res.stdout.strip())

def get_remote_state(repo_root: Path) -> RemoteState:
    try:
        upstream = run_git_ok(repo_root, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"]).stdout.strip()
        if not upstream:
            return RemoteState(False, 0, 0, False)
    except GitError:
        return RemoteState(False, 0, 0, False)

    res = run_git_ok(repo_root, ["rev-list", "--left-right", "--count", "HEAD...@{u}"])
    parts = res.stdout.strip().split()
    if len(parts) != 2:
        return RemoteState(True, 0, 0, False)

    ahead = int(parts[0])
    behind = int(parts[1])
    return RemoteState(True, ahead, behind, ahead > 0 and behind > 0)

def is_dirty(repo_root: Path) -> bool:
    res = run_git_ok(repo_root, ["status", "--porcelain"])
    return bool(res.stdout.strip())

def has_conflicts(repo_root: Path) -> bool:
    res = run_git_ok(repo_root, ["diff", "--name-only", "--diff-filter=U"])
    return bool(res.stdout.strip())

def pull_ff_only(repo_root: Path) -> None:
    run_git_ok(repo_root, ["pull", "--ff-only"])

def pull_merge(repo_root: Path) -> None:
    run_git_ok(repo_root, ["pull", "--no-rebase"])

def stash_push(repo_root: Path, message: str) -> bool:
    res = run_git_ok(repo_root, ["stash", "push", "-u", "-m", message])
    out = (res.stdout or "").lower()
    return "no local changes to save" not in out

def stash_pop(repo_root: Path) -> None:
    try:
        run_git_ok(repo_root, ["stash", "pop"])
    except GitError as e:
        if has_conflicts(repo_root):
            raise GitError(
                "Sync completed but conflicts occurred while re-applying your local changes.\n\n"
                "Resolve conflicts in the repo working copy, then commit/publish as needed.",
                e.result,
            )
        raise

def safe_sync(repo_root: Path, allow_merge: bool) -> str:
    fetch(repo_root)

    dirty = is_dirty(repo_root)
    state = get_remote_state(repo_root)

    if not state.has_upstream:
        return "No upstream tracking branch is configured; nothing to sync automatically."

    if state.behind == 0 and not state.diverged:
        return "Already up to date with remote."

    if state.diverged and not allow_merge:
        raise GitError(
            "Local and remote have diverged (both have unique commits).\n\n"
            "Use the 'Sync (Allow Merge)' option or resolve manually with Git.",
            None,
        )

    stash_made = False
    if dirty:
        stash_made = stash_push(repo_root, "RepoPublisher autosave")

    if state.diverged:
        pull_merge(repo_root)
    else:
        pull_ff_only(repo_root)

    if stash_made:
        stash_pop(repo_root)

    if has_conflicts(repo_root):
        raise GitError(
            "Sync resulted in merge conflicts.\n\nResolve conflicts in the repo working copy before publishing.",
            None,
        )

    return "Sync completed successfully."

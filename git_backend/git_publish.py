# git_backend/git_publish.py
from __future__ import annotations
from pathlib import Path
from typing import Optional

from git_backend.git_runner import run_git_ok, GitError

CONVENTIONAL_COMMIT_TYPES = [
    "feat",
    "fix",
    "docs",
    "style",
    "refactor",
    "perf",
    "test",
    "build",
    "ci",
    "chore",
    "revert",
]


def format_conventional_commit(commit_type: str, description: str) -> str:
    return f"{commit_type}: {description}"


def format_commit_message(
    message: str,
    dco_sign_off: Optional[tuple[str, str]] = None,
    conventional_type: Optional[str] = None,
) -> str:
    if conventional_type:
        message = format_conventional_commit(conventional_type, message)

    if dco_sign_off:
        name, email = dco_sign_off
        message = f"{message}\n\nSigned-off-by: {name} <{email}>"

    return message


def publish_changes(
    repo_root: Path,
    commit_message: str,
    dco_sign_off: Optional[tuple[str, str]] = None,
    conventional_type: Optional[str] = None,
) -> None:
    full_message = format_commit_message(
        commit_message,
        dco_sign_off=dco_sign_off,
        conventional_type=conventional_type,
    )

    run_git_ok(repo_root, ["add", "-A"])

    commit_args = ["commit", "-m", full_message]

    if dco_sign_off:
        commit_args.insert(1, "-s")

    try:
        run_git_ok(repo_root, commit_args)
    except GitError as e:
        msg = str(e).lower()
        if "nothing to commit" in msg or "no changes added to commit" in msg:
            raise GitError("Nothing to publish: there are no staged changes to commit.", e.result)
        raise

    run_git_ok(repo_root, ["push"])


def get_git_user_config(repo_root: Path) -> tuple[str, str]:
    try:
        name_result = run_git_ok(repo_root, ["config", "user.name"])
        email_result = run_git_ok(repo_root, ["config", "user.email"])
        return name_result.stdout.strip(), email_result.stdout.strip()
    except GitError:
        return "", ""
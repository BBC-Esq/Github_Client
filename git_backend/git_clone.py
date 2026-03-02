# git_backend/git_clone.py
from __future__ import annotations
from pathlib import Path
from urllib.parse import urlparse

from git_backend.git_runner import run_git_ok, GitError


def parse_repo_name(url: str) -> str:
    url = url.strip()

    if not url:
        raise ValueError("URL is empty")

    parsed = urlparse(url)
    path = parsed.path

    if not path and ':' in url:
        path = url.split(':', 1)[-1]

    if path.endswith('.git'):
        path = path[:-4]

    path = path.strip('/')

    if '/' in path:
        name = path.rsplit('/', 1)[-1]
    else:
        name = path

    if not name:
        raise ValueError(f"Could not parse repository name from URL: {url}")

    return name


def clone_repo(url: str, parent_dir: Path) -> Path:
    url = url.strip()
    if not url:
        raise GitError("Repository URL is required.", None)

    try:
        repo_name = parse_repo_name(url)
    except ValueError as e:
        raise GitError(str(e), None)

    dest_path = parent_dir / repo_name

    if dest_path.exists():
        raise GitError(f"Destination already exists: {dest_path}", None)

    parent_dir.mkdir(parents=True, exist_ok=True)

    run_git_ok(parent_dir, ["clone", url])

    return dest_path
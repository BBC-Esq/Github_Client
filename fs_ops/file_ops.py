# fs_ops/file_ops.py
from __future__ import annotations
import os
import shutil
from pathlib import Path

def ensure_within(repo_root: Path, target: Path) -> None:
    repo_root = repo_root.resolve()
    target = target.resolve()
    try:
        target.relative_to(repo_root)
    except Exception:
        raise RuntimeError("Blocked operation outside repo working copy.")

def delete_anything(path: Path) -> None:
    if not path.exists():
        return
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()

def _safe_overwrite_dest(dest: Path) -> None:
    if dest.exists():
        if dest.is_dir():
            shutil.rmtree(dest)
        else:
            dest.unlink()

def copy_anything(src: Path, dest: Path) -> None:
    if not src.exists():
        raise RuntimeError(f"Source not found: {src}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    _safe_overwrite_dest(dest)
    if src.is_dir():
        shutil.copytree(src, dest)
    else:
        shutil.copy2(src, dest)

def move_anything(src: Path, dest: Path) -> None:
    if not src.exists():
        raise RuntimeError(f"Source not found: {src}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    _safe_overwrite_dest(dest)
    shutil.move(str(src), str(dest))

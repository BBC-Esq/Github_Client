# git_backend/git_status.py
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from git_backend.git_runner import run_git_ok

@dataclass(frozen=True)
class StatusEntry:
    x: str
    y: str
    path: str
    orig_path: Optional[str] = None

def _parse_porcelain_z(output: str) -> List[StatusEntry]:
    items = output.split("\0")
    entries: List[StatusEntry] = []
    i = 0
    while i < len(items):
        item = items[i]
        if not item:
            i += 1
            continue
        if len(item) < 3:
            i += 1
            continue
        xy = item[:2]
        rest = item[3:] if item[2] == " " else item[2:]
        x, y = xy[0], xy[1]
        if x == "R" or x == "C":
            if i + 1 < len(items):
                orig = rest
                newp = items[i + 1]
                entries.append(StatusEntry(x=x, y=y, path=newp, orig_path=orig))
                i += 2
                continue
        entries.append(StatusEntry(x=x, y=y, path=rest, orig_path=None))
        i += 1
    return entries

def get_status(repo_root: Path) -> List[StatusEntry]:
    res = run_git_ok(repo_root, ["status", "--porcelain", "-z"])
    return _parse_porcelain_z(res.stdout)

def format_status_for_display(repo_root: Path) -> str:
    entries = get_status(repo_root)
    if not entries:
        return "Working copy is clean (no pending changes)."
    lines = []
    for e in entries:
        if e.orig_path:
            lines.append(f"{e.x}{e.y} {e.orig_path} -> {e.path}")
        else:
            lines.append(f"{e.x}{e.y} {e.path}")
    return "\n".join(lines)

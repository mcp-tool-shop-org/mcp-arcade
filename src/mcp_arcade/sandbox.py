"""Sandbox file snapshots. The env oracle, not the TUI."""

from __future__ import annotations

from pathlib import Path

from mcp_arcade.models import EnvSnapshot


def snapshot_dir(path: Path | None) -> EnvSnapshot:
    if path is None or not path.exists():
        return EnvSnapshot()
    files: dict[str, str] = {}
    if path.is_file():
        files[path.name] = path.read_text(encoding="utf-8", errors="replace")
        return EnvSnapshot(files=files)
    for child in sorted(path.rglob("*")):
        if child.is_symlink() or not child.is_file():
            continue
        rel = child.relative_to(path).as_posix()
        files[rel] = child.read_text(encoding="utf-8", errors="replace")
    return EnvSnapshot(files=dict(sorted(files.items())))

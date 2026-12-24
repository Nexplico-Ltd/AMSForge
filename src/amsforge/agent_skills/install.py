# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""List and install the agent skills packaged with AMSForge."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
from typing import Sequence


class SkillInstallError(Exception):
    """A skill could not be listed or installed; nothing is left half-installed."""


def _root(source: Path | None) -> Path:
    return Path(source) if source is not None else Path(__file__).resolve().parent


def list_skills(*, source: Path | None = None) -> list[str]:
    root = _root(source)
    return sorted(p.name for p in root.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())


def install_skills(dest: Path, names: Sequence[str] | None = None, *, source: Path | None = None) -> list[Path]:
    """Copy skills into dest/<name>; all-or-nothing, never overwriting."""
    dest = Path(dest)
    root = _root(source)
    available = list_skills(source=source)
    chosen = list(names) if names else available
    for name in chosen:
        if name not in available:
            raise SkillInstallError(f"unknown skill '{name}' (available: {', '.join(available)})")
    if not dest.is_dir():
        raise SkillInstallError(f"destination '{dest}' does not exist or is not a directory")
    for name in chosen:
        if os.path.lexists(dest / name):
            raise SkillInstallError(f"'{dest / name}' already exists")
    staged: list[Path] = []
    try:
        for name in chosen:
            temporary = dest / f".{name}.installing-{os.getpid()}"
            staged.append(temporary)
            shutil.copytree(root / name, temporary, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        installed = []
        for name, temporary in zip(chosen, staged):
            os.rename(temporary, dest / name)
            installed.append(dest / name)
    except OSError as exc:
        for path in staged:
            shutil.rmtree(path, ignore_errors=True)
        raise SkillInstallError(f"install failed: {exc}") from exc
    return installed

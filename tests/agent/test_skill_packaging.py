# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from pathlib import Path
import tomllib

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "src" / "amsforge" / "agent_skills"
SKILL = "amsforge/agent_skills/amsforge-diagnostics/SKILL.md"


def test_diagnostics_skill_lives_in_the_package():
    base = PKG / "amsforge-diagnostics"
    for name in ("SKILL.md", "scripts/analyze.py", "references/diagnostic-guidance.md"):
        assert (base / name).is_file(), name
    assert (PKG / "__init__.py").is_file()
    assert not (ROOT / "skills").exists()


def test_package_data_and_manifest_declare_skill_files():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["setuptools"]["package-data"]
    patterns = data["amsforge.agent_skills"]
    for pattern in ("*/SKILL.md", "*/scripts/*.py", "*/references/*.md"):
        assert pattern in patterns
    assert "src/amsforge/agent_skills" in (ROOT / "MANIFEST.in").read_text()


def test_release_checks_require_the_skill_file():
    text = (ROOT / "scripts" / "release" / "package_check.py").read_text()
    assert SKILL in text and "src/" + SKILL in text
    assert "agent_skills" in (ROOT / "scripts" / "release" / "package_smoke.py").read_text()

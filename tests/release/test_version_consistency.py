# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""The package version, the release target and the candidate wording must agree."""
from pathlib import Path
import re
import shutil
import tomllib

ROOT = Path(__file__).resolve().parents[2]
FILES = ("pyproject.toml", "src/amsforge/__init__.py", "docs/release/CHECKLIST.md", "docs/INSTALLATION.md",
         "README.md", "docs/releases/1.0.0.md")
CLAIMS = re.compile(r"(?i)\bhas been (publicly )?released\b|\bwas published\b|\bhas been published\b")


def package_versions(root: Path):
    pyproject = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    init = re.search(r'__version__ = "([^"]+)"', (root / "src/amsforge/__init__.py").read_text()).group(1)
    return pyproject, init


def target_version(root: Path) -> str:
    return re.search(r"Release version: `([0-9.]+)`", (root / "docs/release/CHECKLIST.md").read_text()).group(1)


def version_problems(root: Path) -> list:
    problems = []
    pyproject, init = package_versions(root)
    if pyproject != init:
        problems.append(f"pyproject {pyproject} != __version__ {init}")
    target = target_version(root)
    notes = root / "docs" / "releases" / f"{target}.md"
    if not notes.is_file():
        return problems + [f"missing release notes {notes.name}"]
    notes_text = notes.read_text()
    install = (root / "docs/INSTALLATION.md").read_text()
    if f"amsforge-{target}-py3-none-any.whl" not in install:
        problems.append("installation guide does not name the target wheel")
    if pyproject != target:
        for name, text in (("release notes", notes_text), ("installation guide", install)):
            if f"{target} candidate" not in text:
                problems.append(f"{name} lacks the '{target} candidate' wording")
    elif "candidate" in notes_text.lower():
        problems.append("release notes still say candidate after the bump")
    for name in ("docs/releases/%s.md" % target, "docs/INSTALLATION.md", "docs/release/CHECKLIST.md", "README.md"):
        if CLAIMS.search((root / name).read_text()):
            problems.append(f"{name} claims the release already happened")
    return problems


def test_package_version_sources_agree():
    pyproject, init = package_versions(ROOT)
    assert pyproject == init


def test_release_notes_exist_for_the_target_version():
    assert target_version(ROOT) == "1.0.0"
    assert (ROOT / "docs/releases/1.0.0.md").is_file()


def test_candidate_wording_while_the_package_is_behind():
    assert version_problems(ROOT) == []


def test_installation_names_the_target_version_artifacts():
    text = (ROOT / "docs/INSTALLATION.md").read_text()
    assert "amsforge-1.0.0-py3-none-any.whl" in text and "amsforge-0.4.0-py3-none-any.whl" not in text


def _copy(tmp_path):
    for name in FILES:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, target)
    return tmp_path


def test_after_the_bump_the_same_checks_pass(tmp_path):
    root = _copy(tmp_path)
    notes = root / "docs/releases/1.0.0.md"
    notes.write_text(re.sub(r"(?i)\bcandidate\b", "release", notes.read_text()))
    install = root / "docs/INSTALLATION.md"
    install.write_text(install.read_text().replace("1.0.0 candidate", "1.0.0"))
    assert version_problems(root) == []


def test_disagreeing_versions_and_release_claims_are_reported(tmp_path):
    root = _copy(tmp_path)
    (root / "pyproject.toml").write_text((root / "pyproject.toml").read_text().replace("1.0.0", "0.9.9", 1))
    readme = root / "README.md"
    readme.write_text(readme.read_text() + "\nAMSForge 1.0.0 has been released.\n")
    problems = "\n".join(version_problems(root))
    assert "!= __version__" in problems and "claims the release already happened" in problems

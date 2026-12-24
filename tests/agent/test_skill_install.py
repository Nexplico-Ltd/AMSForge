# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from pathlib import Path

import pytest

from amsforge.agent_skills import install as installer
from amsforge.agent_skills.install import SkillInstallError, install_skills, list_skills
from amsforge.cli import main

PKG = Path(installer.__file__).parent


def tree(root: Path) -> dict:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.fixture
def two_skills(tmp_path):
    source = tmp_path / "src-skills"
    for name in ("alpha", "beta"):
        (source / name / "scripts").mkdir(parents=True)
        (source / name / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
        (source / name / "scripts" / "run.py").write_text("print(1)\n")
        (source / name / "__pycache__").mkdir()
        (source / name / "__pycache__" / "x.pyc").write_bytes(b"junk")
    (source / "not-a-skill").mkdir()
    return source


def test_list_names_the_packaged_skills():
    assert "amsforge-diagnostics" in list_skills()


def test_install_copies_every_skill_file_byte_for_byte(tmp_path):
    dest = tmp_path / "out"
    dest.mkdir()
    installed = install_skills(dest)
    assert sorted(p.name for p in installed) == list_skills()
    for path in installed:
        expected = {k: v for k, v in tree(PKG / path.name).items() if "__pycache__" not in k}
        assert tree(path) == expected


def test_install_selected_names_only_and_skips_pycache(tmp_path, two_skills):
    dest = tmp_path / "out"
    dest.mkdir()
    installed = install_skills(dest, ["beta"], source=two_skills)
    assert [p.name for p in installed] == ["beta"] and not (dest / "alpha").exists()
    assert not list((dest / "beta").rglob("__pycache__"))
    assert list_skills(source=two_skills) == ["alpha", "beta"]


def test_install_refuses_existing_target_and_changes_nothing(tmp_path, two_skills):
    dest = tmp_path / "out"
    (dest / "beta").mkdir(parents=True)
    with pytest.raises(SkillInstallError, match="beta"):
        install_skills(dest, source=two_skills)
    assert sorted(p.name for p in dest.iterdir()) == ["beta"] and not list((dest / "beta").iterdir())


def test_install_refuses_missing_parent_and_unknown_name(tmp_path, two_skills):
    with pytest.raises(SkillInstallError, match="does not exist"):
        install_skills(tmp_path / "missing", source=two_skills)
    (tmp_path / "out").mkdir()
    with pytest.raises(SkillInstallError, match="unknown skill 'nope'"):
        install_skills(tmp_path / "out", ["nope"], source=two_skills)
    assert not list((tmp_path / "out").iterdir())


def test_failed_copy_leaves_nothing_behind(tmp_path, two_skills, monkeypatch):
    dest = tmp_path / "out"
    dest.mkdir()
    real = installer.shutil.copytree
    calls = []

    def flaky(src, dst, *args, **kwargs):
        if Path(dst).parent == dest:
            calls.append(dst)
            if len(calls) == 2:
                raise OSError("disk full")
        return real(src, dst, *args, **kwargs)

    monkeypatch.setattr(installer.shutil, "copytree", flaky)
    with pytest.raises(SkillInstallError, match="disk full"):
        install_skills(dest, source=two_skills)
    assert list(dest.iterdir()) == []


def test_cli_skill_commands(tmp_path, capsys):
    assert main(["skill", "list"]) == 0
    assert "amsforge-diagnostics" in capsys.readouterr().out.split()
    dest = tmp_path / "out"
    dest.mkdir()
    assert main(["skill", "install", "--dest", str(dest)]) == 0
    assert capsys.readouterr().out.split() == [str(dest / n) for n in list_skills()]
    assert main(["skill", "install", "--dest", str(dest)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err.startswith("amsforge skill: ")


def test_install_requires_dest(capsys):
    assert main(["skill", "install"]) == 2
    assert "--dest" in capsys.readouterr().err

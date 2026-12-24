# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import pytest

from tests.compat.fixtures import fixture_dirs, is_additive, verify_sums, write_sums
from tests.compat.registry import load_registry


def test_is_additive_accepts_a_new_key():
    assert is_additive({"a": 1, "b": [{"x": "s"}]}, {"a": 2.5, "b": [{"x": "t", "y": 1}, {"z": 0}], "c": None}) == []


def test_is_additive_rejects_a_dropped_key():
    assert any("key 'a' was removed" in p for p in is_additive({"a": 1}, {"b": 1}))
    assert any("/n: key 'm' was removed" in p for p in is_additive({"n": {"m": 1}}, {"n": {}}))


def test_is_additive_rejects_a_changed_type():
    assert any("number became string" in p for p in is_additive({"a": 1}, {"a": "1"}))
    assert any("boolean became number" in p for p in is_additive({"a": True}, {"a": 1}))


def test_verify_sums_flags_edit_delete_and_unlisted_file(tmp_path):
    (tmp_path / "a.json").write_text("{}")
    (tmp_path / "b.json").write_text("[]")
    write_sums(tmp_path)
    assert verify_sums(tmp_path) == []
    (tmp_path / "a.json").write_text("{ }")
    (tmp_path / "b.json").unlink()
    (tmp_path / "c.json").write_text("1")
    text = "\n".join(verify_sums(tmp_path))
    assert "a.json: content changed" in text and "b.json: listed but missing" in text
    assert "c.json: not listed" in text


@pytest.mark.parametrize("directory", fixture_dirs(), ids=lambda p: f"{p.parent.name}/{p.name}")
def test_every_fixture_dir_matches_its_sums(directory):
    assert verify_sums(directory) == []


def test_every_fixture_dir_belongs_to_a_stable_registry_row():
    stable = {(r.format, r.version) for r in load_registry() if r.tier == "stable"}
    for directory in fixture_dirs():
        assert (directory.parent.name, directory.name) in stable, directory


def test_every_stable_row_has_a_fixture_dir():
    from tests.compat.fixtures import FIXTURES
    for row in load_registry():
        if row.tier == "stable":
            assert (FIXTURES / row.format / row.version).is_dir(), f"stable row {row.format} {row.version} has no frozen fixture"


def test_no_fixture_carries_host_paths():
    for directory in fixture_dirs():
        for path in directory.iterdir():
            if path.suffix in (".json", ".yaml", ".cir", ".dat", ".csv", ".vams"):
                text = path.read_text()
                assert "/home/" not in text and "/tmp/" not in text, path


def test_every_fixture_file_is_tracked_by_git():
    """A .gitignore pattern (for example *.cir) must not silently drop a fixture from a checkout."""
    import subprocess
    from tests.compat.fixtures import FIXTURES
    root = FIXTURES.parents[2]
    listed = subprocess.run(["git", "ls-files", "--", "tests/compat/fixtures"], cwd=root, capture_output=True, text=True)
    if listed.returncode != 0:
        pytest.skip("not a git checkout")
    tracked = {line for line in listed.stdout.splitlines()}
    on_disk = {p.relative_to(root).as_posix() for p in FIXTURES.rglob("*") if p.is_file()}
    assert on_disk - tracked == set(), f"untracked fixture files (ignored by .gitignore?): {sorted(on_disk - tracked)}"

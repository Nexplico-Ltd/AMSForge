# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""The publication snapshot is one commit of the current tree and carries no CP-PLL history."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

import pytest

from scripts.release.snapshot import SnapshotError, build_snapshot, verify_snapshot

IDENTITY = {"GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.invalid"}
COPIED = b"module copied_upstream_model; endmodule\n"


def git(cwd, *args):
    env = {**os.environ, **IDENTITY, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout.strip()


def inventory(*contents):
    files = {f"adapted/m{i}.vams": hashlib.sha256(c).hexdigest() for i, c in enumerate(contents)}
    return json.dumps({"schema_version": "1.0", "files": files}) + "\n"


@pytest.fixture
def source(tmp_path):
    """A repository whose first commit contained a copied model that a later commit removed."""
    repo = tmp_path / "source"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "benchmarks/cp_pll/adapted").mkdir(parents=True)
    (repo / "benchmarks/cp_pll/adapted/m0.vams").write_bytes(COPIED)
    (repo / "README.md").write_text("project\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "first")
    (repo / "benchmarks/cp_pll/adapted/m0.vams").unlink()
    (repo / "benchmarks/cp_pll/adapted/.gitkeep").write_text("")
    (repo / "benchmarks/cp_pll/external_sources.json").write_text(inventory(COPIED))
    (repo / "src.txt").write_text("code\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "exclude the copy")
    return repo


def build(source, tmp_path, **extra):
    return build_snapshot(source, tmp_path / "snap", message="Initial public snapshot",
                          author_name="Test", author_email="test@example.invalid", **extra)


def test_snapshot_is_one_parentless_commit_with_the_same_tree(source, tmp_path):
    result = build(source, tmp_path)
    dest = tmp_path / "snap"
    assert git(dest, "rev-list", "--all", "--count") == "1"
    assert git(dest, "rev-parse", "HEAD^{tree}") == git(source, "rev-parse", "HEAD^{tree}") == result["tree"]
    assert git(dest, "rev-list", "--parents", "-n", "1", "HEAD").split() == [result["commit"]]
    assert git(dest, "branch", "--show-current") == "main"
    assert git(dest, "tag") == "" and git(dest, "remote") == ""


def test_snapshot_history_does_not_contain_the_copied_model(source, tmp_path):
    assert COPIED in subprocess.run(["git", "log", "--all", "-p"], cwd=source, capture_output=True).stdout
    build(source, tmp_path)
    assert COPIED not in subprocess.run(["git", "log", "--all", "-p"], cwd=tmp_path / "snap", capture_output=True).stdout
    assert verify_snapshot(source, tmp_path / "snap")["ok"] is True


def test_build_refuses_a_dirty_source_an_existing_destination_and_a_missing_identity(source, tmp_path):
    (source / "scratch.txt").write_text("x")
    with pytest.raises(SnapshotError, match="clean"):
        build(source, tmp_path)
    (source / "scratch.txt").unlink()
    (tmp_path / "snap").mkdir()
    (tmp_path / "snap" / "file").write_text("x")
    with pytest.raises(SnapshotError, match="not empty"):
        build(source, tmp_path)
    with pytest.raises(SnapshotError, match="author"):
        build_snapshot(source, tmp_path / "other", message="m", author_name="", author_email="")


def test_verify_rejects_a_snapshot_that_contains_a_copied_model(source, tmp_path):
    (source / "benchmarks/cp_pll/adapted/m0.vams").write_bytes(COPIED)
    git(source, "add", "-A")
    git(source, "commit", "-q", "-m", "reintroduce the copy")
    with pytest.raises(SnapshotError, match="inventory"):
        build(source, tmp_path)
    report = verify_snapshot(source, source)  # verifying a repo with history and the copy fails too
    assert report["ok"] is False and any("inventory" in p or "commit" in p for p in report["problems"])


def test_verify_rejects_extra_history_remotes_and_tags(source, tmp_path):
    build(source, tmp_path)
    dest = tmp_path / "snap"
    git(dest, "tag", "v1")
    git(dest, "remote", "add", "origin", "https://example.invalid/x.git")
    (dest / "more.txt").write_text("x")
    git(dest, "add", "-A")
    git(dest, "commit", "-q", "-m", "second")
    problems = " ".join(verify_snapshot(source, dest)["problems"])
    assert "one commit" in problems and "tag" in problems and "remote" in problems and "tree differs" in problems


def test_tracked_files_that_the_gitignore_matches_are_kept(source, tmp_path):
    (source / ".gitignore").write_text("ignored/\n")
    (source / "ignored").mkdir()
    (source / "ignored/kept.txt").write_text("tracked by force\n")
    git(source, "add", ".gitignore")
    git(source, "add", "-f", "ignored/kept.txt")
    git(source, "commit", "-q", "-m", "force-added file")
    build(source, tmp_path)
    assert git(tmp_path / "snap", "ls-files", "ignored/kept.txt") == "ignored/kept.txt"


def test_checklist_and_review_describe_the_snapshot_option():
    root = Path(__file__).resolve().parents[2]
    assert "scripts/release/snapshot.py" in (root / "docs/release/CHECKLIST.md").read_text()
    review = (root / "docs/release/publication-review.md").read_text()
    assert "## Initial public snapshot" in review and "irreversible" in review

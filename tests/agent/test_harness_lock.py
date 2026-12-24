# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
import os
import stat
import sys

import pytest

from tests.agent.harness_support import HELPER, load_helper, make_inputs, run_helper, sha


@pytest.fixture
def helper():
    return load_helper()


def init(capsys, helper, tmp_path, *extra, **kw):
    spec, deck, _ = make_inputs(tmp_path, **kw)
    session = tmp_path / "session"
    result = run_helper(capsys, helper, "init", "--session", session, "--spec", spec, "--deck", deck, *extra)
    return result, session, spec, deck


def codes(document):
    return [d["code"] for d in document["diagnostics"]]


def test_init_writes_a_complete_lock_and_state(helper, capsys, tmp_path):
    (code, doc, _), session, spec, deck = init(capsys, helper, tmp_path)
    assert code == 0 and doc["harness"]["next"] == "proceed" and doc["harness"]["next_stage"] == "analyze"
    lock = json.loads((session / "lock.json").read_text())
    assert lock["spec"] == {"path": str(spec.resolve()), "sha256": sha(spec)}
    assert lock["deck"] == {"path": str(deck.resolve()), "sha256": sha(deck)}
    ref = spec.parent / "ref.csv"
    assert lock["references"] == [{"path": str(ref.resolve()), "sha256": sha(ref)}]
    assert (lock["max_attempts"], lock["python"], lock["schema_version"]) == (8, sys.executable, "1.0")
    assert json.loads((session / "state.json").read_text()) == {
        "attempt": 0, "closed": False, "model_sha256": None, "stages": {}}


def test_init_marks_human_files_read_only_and_records_it(helper, capsys, tmp_path):
    (_, _, _), session, spec, deck = init(capsys, helper, tmp_path)
    assert json.loads((session / "lock.json").read_text())["readonly"] is True
    for path in (spec, deck, spec.parent / "ref.csv"):
        assert not os.stat(path).st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)


def test_init_records_readonly_false_when_chmod_fails(helper, capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(helper.os, "chmod", lambda *a, **k: (_ for _ in ()).throw(PermissionError("no")))
    (code, _, _), session, _, _ = init(capsys, helper, tmp_path)
    assert code == 0 and json.loads((session / "lock.json").read_text())["readonly"] is False


def test_init_refuses_existing_session_and_changes_nothing(helper, capsys, tmp_path):
    (_, _, _), session, spec, deck = init(capsys, helper, tmp_path)
    before = (session / "lock.json").read_bytes()
    code, doc, _ = run_helper(capsys, helper, "init", "--session", session, "--spec", spec, "--deck", deck)
    assert code == 2 and codes(doc) == ["HAR-SESSION"] and doc["harness"]["next"] == "stop_human"
    assert (session / "lock.json").read_bytes() == before


def test_init_rejects_spec_hash_mismatch_and_accepts_a_match(helper, capsys, tmp_path):
    (code, doc, _), session, spec, _ = init(capsys, helper, tmp_path, "--expect-spec-sha256", "0" * 64)
    assert code == 2 and codes(doc) == ["HAR-INPUT"] and not session.exists()
    code, doc, _ = run_helper(capsys, helper, "init", "--session", session, "--spec", spec, "--deck",
                              spec.parent / "testbench.cir", "--expect-spec-sha256", sha(spec))
    assert code == 0 and session.exists()


@pytest.mark.parametrize("extra", [("--expect-spec-sha256", "xyz"), ("--max-attempts", "0"), ("--max-attempts", "many")])
def test_init_rejects_bad_option_values(helper, capsys, tmp_path, extra):
    (code, doc, _), session, _, _ = init(capsys, helper, tmp_path, *extra)
    assert code == 2 and codes(doc) == ["HAR-INPUT"] and not session.exists()


def test_init_rejects_missing_symlink_or_escaping_reference(helper, capsys, tmp_path):
    spec, deck, _ = make_inputs(tmp_path)
    (spec.parent / "ref.csv").unlink()
    session = tmp_path / "session"
    assert run_helper(capsys, helper, "init", "--session", session, "--spec", spec, "--deck", deck)[1]["diagnostics"][0]["code"] == "HAR-INPUT"
    (spec.parent / "real.csv").write_text("0,0\n")
    (spec.parent / "ref.csv").symlink_to(spec.parent / "real.csv")
    assert run_helper(capsys, helper, "init", "--session", session, "--spec", spec, "--deck", deck)[0] == 2
    (spec.parent / "ref.csv").unlink()
    outside = tmp_path / "outside.csv"
    outside.write_text("0,0\n")
    document = json.loads(spec.read_text())
    document["requirements"][1]["reference"]["path"] = "../outside.csv"
    spec.write_text(json.dumps(document))
    code, doc, _ = run_helper(capsys, helper, "init", "--session", session, "--spec", spec, "--deck", deck)
    assert code == 2 and codes(doc) == ["HAR-INPUT"] and not session.exists()


@pytest.mark.parametrize("content", ["not json", "[]", '{"requirements": 3}'])
def test_init_rejects_invalid_spec_json(helper, capsys, tmp_path, content):
    spec, deck, _ = make_inputs(tmp_path)
    spec.chmod(0o644)
    spec.write_text(content)
    session = tmp_path / "session"
    code, doc, _ = run_helper(capsys, helper, "init", "--session", session, "--spec", spec, "--deck", deck)
    assert code == 2 and codes(doc) == ["HAR-INPUT"] and not session.exists()


def test_init_rejects_missing_deck_and_session_parent(helper, capsys, tmp_path):
    spec, deck, _ = make_inputs(tmp_path)
    code, doc, _ = run_helper(capsys, helper, "init", "--session", tmp_path / "a" / "b", "--spec", spec, "--deck", deck)
    assert code == 2 and codes(doc) == ["HAR-INPUT"]
    code, doc, _ = run_helper(capsys, helper, "init", "--session", tmp_path / "s", "--spec", spec, "--deck", tmp_path / "nope")
    assert code == 2 and codes(doc) == ["HAR-INPUT"]


def test_verify_lock_detects_changed_and_missing_files_and_ignores_identical_rewrite(helper, capsys, tmp_path):
    (_, _, _), session, spec, deck = init(capsys, helper, tmp_path)
    lock = helper.read_lock(session)
    assert helper.verify_lock(lock) == []
    for path in (spec, deck, spec.parent / "ref.csv"):
        path.chmod(0o644)
    spec.write_bytes(spec.read_bytes())
    assert helper.verify_lock(lock) == []
    deck.write_text("* edited\n")
    (spec.parent / "ref.csv").unlink()
    problems = {(p["role"], p["problem"]) for p in helper.verify_lock(lock)}
    assert problems == {("deck", "changed"), ("reference", "missing")}


def test_status_reports_state_without_running_anything(helper, capsys, tmp_path):
    (_, _, _), session, spec, deck = init(capsys, helper, tmp_path)
    code, doc, _ = run_helper(capsys, helper, "status", "--session", session)
    assert code == 0 and doc["harness"] == {
        "session": str(session), "attempt": 0, "max_attempts": 8, "stage": None,
        "lock": "ok", "next": "proceed", "next_stage": "analyze"}
    assert doc["envelope"] is None and doc["diagnostics"] == []
    spec.chmod(0o644)
    spec.write_text(spec.read_text() + " ")
    code, doc, _ = run_helper(capsys, helper, "status", "--session", session)
    assert code == 2 and doc["harness"]["lock"] == "violated" and doc["harness"]["next"] == "stop_human"
    assert codes(doc) == ["HAR-LOCK"] and "spec" in doc["diagnostics"][0]["message"]


def test_status_of_a_closed_session_is_done(helper, capsys, tmp_path):
    (_, _, _), session, _, _ = init(capsys, helper, tmp_path)
    state = helper.read_state(session)
    state["closed"] = True
    helper.write_state(session, state)
    code, doc, _ = run_helper(capsys, helper, "status", "--session", session)
    assert code == 0 and doc["harness"]["next"] == "done" and doc["harness"]["next_stage"] is None


def test_status_without_a_session_is_a_session_error(helper, capsys, tmp_path):
    code, doc, _ = run_helper(capsys, helper, "status", "--session", tmp_path / "none")
    assert code == 2 and codes(doc) == ["HAR-SESSION"]


def test_output_is_canonical_and_deterministic(helper, capsys, tmp_path):
    (_, _, _), session, _, _ = init(capsys, helper, tmp_path)
    first = run_helper(capsys, helper, "status", "--session", session)[2]
    second = run_helper(capsys, helper, "status", "--session", session)[2]
    assert first == second and first.endswith("\n") and first == json.dumps(
        json.loads(first), sort_keys=True, separators=(",", ":")) + "\n"


def test_helper_does_not_import_amsforge():
    source = HELPER.read_text()
    assert "import amsforge" not in source and "from amsforge" not in source

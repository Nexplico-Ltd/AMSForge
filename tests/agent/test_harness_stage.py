# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from pathlib import Path

import pytest

from tests.agent.harness_support import ROOT, load_helper, make_inputs, run_helper, sha

FAKE = Path(__file__).parent / "fake_amsforge"


def envelope(stage, status, exit_code=0, **extra):
    return {"schema_version": "1.0", "tool": {"name": "amsforge", "version": "0.4.0"}, "command": stage,
            "stage": stage, "status": status, "exit_code": exit_code, "diagnostics": [], "artifacts": [],
            "logs": [], "result": None, **extra}


class Rig:
    def __init__(self, tmp_path, monkeypatch, capsys, helper, max_attempts=None):
        self.tmp, self.capsys, self.helper = tmp_path, capsys, helper
        self.spec, self.deck, self.model = make_inputs(tmp_path)
        self.session = tmp_path / "session"
        self.script, self.log = tmp_path / "script.json", tmp_path / "argv.log"
        monkeypatch.setenv("PYTHONPATH", str(FAKE))
        monkeypatch.setenv("FAKE_ENVELOPES", str(self.script))
        monkeypatch.setenv("FAKE_ARGV_LOG", str(self.log))
        self.feed()
        extra = ["--max-attempts", str(max_attempts)] if max_attempts else []
        assert run_helper(capsys, helper, "init", "--session", self.session, "--spec", self.spec,
                          "--deck", self.deck, *extra)[0] == 0

    def feed(self, *entries):
        self.script.write_text(json.dumps(list(entries)))

    def stage(self, name, *extra, model=None):
        return run_helper(self.capsys, self.helper, "stage", name, "--session", self.session,
                          "--model", model or self.model, *extra)

    def argv(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def state(self):
        return json.loads((self.session / "state.json").read_text())


@pytest.fixture
def rig(tmp_path, monkeypatch, capsys):
    return Rig(tmp_path, monkeypatch, capsys, load_helper())


def codes(doc):
    return [d["code"] for d in doc["diagnostics"]]


def run_to(rig, last):
    rig.feed(*[envelope(s, "ok") for s in ("analyze", "compile", "simulate", "check")])
    results = []
    for name in ("analyze", "compile", "simulate", "check"):
        results.append(rig.stage(name))
        if name == last:
            break
    return results


def test_decide_table():
    helper = load_helper()
    order = helper.ORDER
    for index, stage in enumerate(order):
        expect_ok = ("done", None) if stage == "check" else ("proceed", order[index + 1])
        assert helper.decide(stage, "ok") == expect_ok
        assert helper.decide(stage, "failed") == ("fix_model", None)
        for other in ("error", "started", None):
            assert helper.decide(stage, other) == ("stop_human", None)
    assert helper.decide(None, None) == ("proceed", "analyze")


def test_full_pass_runs_commands_exactly_and_closes(rig):
    results = run_to(rig, "check")
    assert [(r[0], r[1]["harness"]["next"], r[1]["harness"]["next_stage"]) for r in results] == [
        (0, "proceed", "compile"), (0, "proceed", "simulate"), (0, "proceed", "check"), (0, "done", None)]
    model, session = str(rig.model.resolve()), rig.session.resolve()
    attempt = session / "attempt-01"
    assert rig.argv() == [
        ["analyze", model, "--format", "envelope"],
        ["compile", model, "--backend", "ngspice", "--output-dir", str(attempt / "backend"), "--format", "envelope"],
        ["simulate", model, "--testbench", str(rig.deck.resolve()), "--output-dir", str(attempt / "run"),
         "--format", "envelope"],
        ["check", "--run", str(attempt / "run"), "--spec", str(rig.spec.resolve()),
         "--expect-spec-sha256", sha(rig.spec), "--format", "envelope"]]
    assert rig.state()["closed"] is True
    assert results[0][1]["envelope"]["stage"] == "analyze" and results[-1][1]["harness"]["stage"] == "check"
    code, doc, _ = rig.stage("analyze")
    assert code == 2 and codes(doc) == ["HAR-CLOSED"] and len(rig.argv()) == 4


def test_failed_stage_means_fix_model_and_blocks_the_next_stage(rig):
    rig.feed(envelope("analyze", "ok"), envelope("compile", "failed", 1), envelope("analyze", "ok"))
    rig.stage("analyze")
    code, doc, _ = rig.stage("compile")
    assert (code, doc["harness"]["next"], doc["harness"]["next_stage"]) == (0, "fix_model", None)
    code, doc, _ = rig.stage("simulate")
    assert code == 2 and codes(doc) == ["HAR-ORDER"] and len(rig.argv()) == 2
    code, doc, _ = rig.stage("analyze")
    assert code == 0 and doc["harness"]["attempt"] == 2 and (rig.session / "attempt-02").is_dir()


def test_attempt_limit(tmp_path, monkeypatch, capsys):
    rig = Rig(tmp_path, monkeypatch, capsys, load_helper(), max_attempts=2)
    rig.feed(envelope("analyze", "failed", 1), envelope("analyze", "failed", 1))
    rig.stage("analyze")
    rig.stage("analyze")
    code, doc, _ = rig.stage("analyze")
    assert code == 2 and codes(doc) == ["HAR-ATTEMPTS"] and rig.state()["attempt"] == 2 and len(rig.argv()) == 2
    status = run_helper(capsys, rig.helper, "status", "--session", rig.session)
    assert status[0] == 2 and status[1]["harness"]["next"] == "stop_human"


def test_lock_violation_runs_nothing(rig):
    rig.spec.chmod(0o644)
    rig.spec.write_text(rig.spec.read_text() + " ")
    code, doc, _ = rig.stage("analyze")
    assert code == 2 and codes(doc) == ["HAR-LOCK"] and doc["harness"]["lock"] == "violated"
    assert doc["harness"]["next"] == "stop_human" and rig.argv() == [] and rig.state()["attempt"] == 0


def test_model_changed_between_stages(rig):
    rig.feed(envelope("analyze", "ok"), envelope("compile", "ok"))
    rig.stage("analyze")
    rig.model.write_text("module m; endmodule // edited\n")
    code, doc, _ = rig.stage("compile")
    assert code == 2 and codes(doc) == ["HAR-MODEL-CHANGED"] and len(rig.argv()) == 1


def test_stage_cannot_repeat_or_skip(rig):
    rig.feed(envelope("analyze", "ok"), envelope("compile", "ok"))
    assert codes(rig.stage("compile")[1]) == ["HAR-ORDER"]
    rig.stage("analyze")
    rig.stage("compile")
    assert codes(rig.stage("compile")[1]) == ["HAR-ORDER"]
    assert codes(rig.stage("check")[1]) == ["HAR-ORDER"] and len(rig.argv()) == 2


def test_model_input_errors_do_not_consume_an_attempt(rig, tmp_path):
    link = tmp_path / "link.vams"
    link.symlink_to(rig.model)
    for bad in (tmp_path / "missing.vams", tmp_path, link, rig.spec):
        code, doc, _ = rig.stage("analyze", model=bad)
        assert code == 2 and codes(doc) == ["HAR-INPUT"], bad
    assert rig.state()["attempt"] == 0 and rig.argv() == []


def test_error_envelope_means_stop_human(rig):
    rig.feed(envelope("analyze", "error", 1))
    code, doc, _ = rig.stage("analyze")
    assert (code, doc["harness"]["next"]) == (2, "stop_human") and doc["envelope"]["status"] == "error"
    assert codes(rig.stage("compile")[1]) == ["HAR-ORDER"]


def test_unknown_fields_and_minor_versions_are_tolerated(rig):
    rig.feed(envelope("analyze", "ok", schema_version="1.7", future_field={"a": 1}))
    code, doc, _ = rig.stage("analyze")
    assert code == 0 and doc["envelope"]["future_field"] == {"a": 1}


@pytest.mark.parametrize("bad", [envelope("analyze", "ok", schema_version="2.0"),
                                 envelope("analyze", "weird"), {"status": "ok"}, [1, 2]])
def test_foreign_or_malformed_envelopes_are_envelope_errors(rig, bad):
    rig.feed(bad)
    code, doc, _ = rig.stage("analyze")
    assert code == 2 and codes(doc) == ["HAR-ENVELOPE"] and doc["envelope"] is None
    assert rig.state()["stages"] == {"analyze": "error"}


def test_timeout_records_error_and_blocks_later_stages(rig):
    rig.feed({"_behavior": "sleep"})
    code, doc, _ = rig.stage("analyze", "--timeout", "1")
    assert code == 2 and codes(doc) == ["HAR-TIMEOUT"] and rig.state()["stages"] == {"analyze": "error"}
    assert rig.state()["attempt"] == 1 and codes(rig.stage("compile")[1]) == ["HAR-ORDER"]


@pytest.mark.parametrize("behavior", ["garbage", "binary", "empty", "huge"])
def test_unusable_output_becomes_a_bounded_envelope_error(rig, behavior):
    rig.feed({"_behavior": behavior})
    code, doc, raw = rig.stage("analyze")
    assert code == 2 and codes(doc) == ["HAR-ENVELOPE"] and len(raw) < 6000
    assert rig.state()["stages"] == {"analyze": "error"}


def test_existing_attempt_directory_is_a_session_error(rig):
    (rig.session / "attempt-01").mkdir()
    (rig.session / "attempt-01" / "leftover").write_text("x")
    code, doc, _ = rig.stage("analyze")
    assert code == 2 and codes(doc) == ["HAR-SESSION"] and rig.argv() == []


def test_envelope_files_and_state_are_persisted(rig):
    run_to(rig, "compile")
    stored = json.loads((rig.session / "attempt-01" / "compile.envelope.json").read_text())
    assert stored["stage"] == "compile" and rig.state()["stages"] == {"analyze": "ok", "compile": "ok"}
    assert rig.state()["model_sha256"] == sha(rig.model)


def test_output_is_deterministic_across_identical_sessions(tmp_path, monkeypatch, capsys):
    outputs = []
    for name in ("one", "two"):
        work = tmp_path / name
        work.mkdir()
        rig = Rig(work, monkeypatch, capsys, load_helper())
        rig.feed(envelope("analyze", "ok"))
        outputs.append(rig.stage("analyze")[2].replace(str(work), "WORK"))
    assert outputs[0] == outputs[1]


@pytest.mark.parametrize("value", ["0", "-5", "nan", "inf"])
def test_timeout_must_be_a_positive_finite_number(rig, value):
    rig.feed(envelope("analyze", "ok"))
    code, doc, _ = rig.stage("analyze", "--timeout", value)
    assert code == 2 and codes(doc) == ["HAR-INPUT"]
    assert rig.argv() == [] and rig.state()["attempt"] == 0


def test_empty_attempt_directory_left_by_a_crash_is_reused(rig):
    (rig.session / "attempt-01").mkdir()
    rig.feed(envelope("analyze", "ok"))
    code, doc, _ = rig.stage("analyze")
    assert code == 0 and doc["harness"]["next"] == "proceed" and rig.state()["attempt"] == 1


def test_a_locked_file_changed_during_a_stage_is_a_lock_violation(rig, monkeypatch):
    monkeypatch.setenv("FAKE_TOUCH", str(rig.deck))
    rig.feed({**envelope("analyze", "ok"), "_behavior": "touch"})
    code, doc, _ = rig.stage("analyze")
    assert code == 2 and doc["harness"]["next"] == "stop_human" and doc["harness"]["lock"] == "violated"
    assert codes(doc) == ["HAR-LOCK"]
    assert rig.state()["stages"]["analyze"] == "error"

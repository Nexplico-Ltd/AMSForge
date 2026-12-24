# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import hashlib
import json
import os
import re

import pytest

from amsforge.cli import main
from amsforge.spec_check.run import load_run
from tests.spec_check.conftest import make_run, ramp_trace_text

WINDOW = {"from": "0", "to": "3"}
PASSING = {"id": "peak", "kind": "max_value", "signal": "v(out)", "window": WINDOW, "min": 1.9, "max": 2.1}
FAILING = {"id": "low", "kind": "max_value", "signal": "v(out)", "window": WINDOW, "max": 1.0}
ERRORING = {**PASSING, "id": "typo", "signal": "V(out)"}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_spec(tmp_path, *requirements, name="check.json"):
    path = tmp_path / name
    path.write_text(json.dumps({"schema_version": "1.0", "requirements": list(requirements)}))
    return path


def check(run, spec, *extra):
    return main(["check", "--run", str(run), "--spec", str(spec), *extra])


@pytest.fixture
def run(tmp_path):
    return make_run(tmp_path, ramp_trace_text())


def test_passing_spec_exits_zero_and_prints_canonical_json(tmp_path, run, capsys):
    spec = write_spec(tmp_path, PASSING)
    assert check(run, spec) == 0
    out = capsys.readouterr().out
    result = json.loads(out)
    assert result["status"] == "pass" and result["spec"]["sha256"] == sha(spec)
    assert out == json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"


def test_failed_requirement_exits_one_and_still_prints_the_result(tmp_path, run, capsys):
    assert check(run, write_spec(tmp_path, PASSING, FAILING)) == 1
    result = json.loads(capsys.readouterr().out)
    assert [r["status"] for r in result["requirements"]] == ["pass", "fail"]


def test_errored_requirement_exits_two_with_a_diagnostic(tmp_path, run, capsys):
    assert check(run, write_spec(tmp_path, FAILING, ERRORING)) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "error"
    assert result["requirements"][1]["diagnostics"][0]["code"] == "CHK-SIGNAL-UNKNOWN"


def assert_input_error(code, capsys, expected):
    captured = capsys.readouterr()
    assert code == 2 and captured.out == ""
    assert captured.err.startswith(f"amsforge check: {expected}")


def test_invalid_spec_is_an_input_error(tmp_path, run, capsys):
    spec = tmp_path / "check.json"
    spec.write_text("{}")
    assert_input_error(check(run, spec), capsys, "CHK-SPEC-INVALID")


def test_expected_spec_hash_pins_the_spec_bytes(tmp_path, run, capsys):
    spec = write_spec(tmp_path, PASSING)
    assert check(run, spec, "--expect-spec-sha256", sha(spec)) == 0
    capsys.readouterr()
    assert_input_error(check(run, spec, "--expect-spec-sha256", "0" * 64), capsys, "CHK-SPEC-HASH")


def test_mixed_signal_run_is_unsupported(tmp_path, capsys):
    mixed = make_run(tmp_path, ramp_trace_text(), manifest_updates={"bridges_sha256": "2" * 64})
    assert_input_error(check(mixed, write_spec(tmp_path, PASSING)), capsys, "CHK-RUN-UNSUPPORTED")


def test_missing_run_directory_is_an_input_error(tmp_path, capsys):
    assert_input_error(check(tmp_path / "nope", write_spec(tmp_path, PASSING)), capsys, "CHK-RUN-INVALID")


def test_output_file_equals_stdout_and_is_not_replaced(tmp_path, run, capsys):
    spec = write_spec(tmp_path, PASSING)
    assert check(run, spec) == 0
    printed = capsys.readouterr().out
    target = tmp_path / "result.json"
    assert check(run, spec, "--output", str(target)) == 0
    assert capsys.readouterr().out == "" and target.read_text() == printed
    assert_input_error(check(run, spec, "--output", str(target)), capsys, "CHK-OUTPUT")
    assert_input_error(check(run, spec, "--output", str(tmp_path / "no" / "r.json")), capsys, "CHK-OUTPUT")


def reference_spec(tmp_path, sha256=None, name="check.json"):
    (tmp_path / "ref").mkdir(exist_ok=True)
    ref = tmp_path / "ref" / "out.csv"
    trace = load_run(make_run(tmp_path, ramp_trace_text(), name="scratch")).trace
    ref.write_text("time,value\n" + "".join(f"{t!r},{v!r}\n" for t, v in zip(trace.times, trace.signal("v(out)"))))
    band = {"id": "wave", "kind": "waveform_band", "signal": "v(out)", "window": WINDOW,
            "reference": {"path": "ref/out.csv", "sha256": sha256 or sha(ref)}, "band": {"abs": 0.01, "rel": 0.0}}
    return write_spec(tmp_path, band, name=name), ref


def test_reference_waveform_band_through_the_cli(tmp_path, run, capsys):
    spec, _ = reference_spec(tmp_path)
    assert check(run, spec) == 0
    assert json.loads(capsys.readouterr().out)["requirements"][0]["details"]["violations"] == 0


def test_reference_with_a_wrong_hash_is_rejected(tmp_path, run, capsys):
    spec, _ = reference_spec(tmp_path, sha256="0" * 64)
    assert_input_error(check(run, spec), capsys, "CHK-REF-HASH")


def test_symlinked_reference_is_rejected(tmp_path, run, capsys):
    spec, ref = reference_spec(tmp_path)
    real = tmp_path / "ref" / "real.csv"
    ref.rename(real)
    os.symlink(real, ref)
    assert_input_error(check(run, spec), capsys, "CHK-IO")


def test_repeated_runs_are_byte_identical_and_inputs_are_untouched(tmp_path, run, capsys):
    spec = write_spec(tmp_path, PASSING, FAILING)
    before = {p.name: sha(p) for p in run.iterdir()} | {"spec": sha(spec)}
    check(run, spec)
    first = capsys.readouterr().out
    assert json.loads(first)["status"] == "fail"
    check(run, spec)
    assert capsys.readouterr().out == first
    assert before == {p.name: sha(p) for p in run.iterdir()} | {"spec": sha(spec)}


def test_cli_has_no_option_that_can_change_a_limit(capsys):
    assert main(["check", "--help"]) == 0
    options = set(re.findall(r"--[a-z0-9-]+", capsys.readouterr().out))
    assert options == {"--help", "--run", "--spec", "--expect-spec-sha256", "--output", "--format"}


def test_every_requirement_sharing_a_reference_must_declare_its_real_hash(tmp_path, run, capsys):
    spec, ref = reference_spec(tmp_path)
    document = json.loads(spec.read_text())
    second = json.loads(json.dumps(document["requirements"][0]))
    second["id"] = "wave2"
    second["reference"]["sha256"] = "0" * 64
    document["requirements"].append(second)
    spec.write_text(json.dumps(document))
    assert_input_error(check(run, spec), capsys, "CHK-REF-HASH")

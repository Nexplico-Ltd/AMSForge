# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.

import json
import importlib.util
import os
from pathlib import Path
from fractions import Fraction
import sys

import pytest

from amsforge.runtime.cosim_contracts import CosimError
_RUNNER_PATH = Path(__file__).with_name("run_ngspice_cosim.py")
_RUNNER_SPEC = importlib.util.spec_from_file_location("run_ngspice_cosim", _RUNNER_PATH)
assert _RUNNER_SPEC and _RUNNER_SPEC.loader
_RUNNER = importlib.util.module_from_spec(_RUNNER_SPEC)
sys.modules[_RUNNER_SPEC.name] = _RUNNER
_RUNNER_SPEC.loader.exec_module(_RUNNER)
ARTIFACT_NAMES = _RUNNER.ARTIFACT_NAMES
DEFAULT_DECK = _RUNNER.DEFAULT_DECK
DEFAULT_SOURCE = _RUNNER.DEFAULT_SOURCE
ngspice_library_path = _RUNNER.ngspice_library_path
run_ngspice_cosim = _RUNNER.run_ngspice_cosim


def test_real_ngspice_crossing_drives_des_and_d2a_feedback(tmp_path):
    library = ngspice_library_path()
    if library is None:
        if os.environ.get("AMSFORGE_REQUIRE_NGSPICE_COSIM") == "1":
            pytest.fail("required ngspice shared library is unavailable")
        pytest.skip("ngspice shared library is unavailable")

    output = tmp_path / "rc-feedback"
    result = run_ngspice_cosim(output, library_path=library)

    assert result.run.final_time == result.horizon
    assert any(record["operation"] == "a2d-commit" and record.get("value") == 1
               for record in result.sync_records)
    assert any(record["operation"] == "d2a-apply" and record.get("value") == -1.8
               for record in result.sync_records)
    assert result.event_records
    crossing = next(record for record in result.sync_records
                    if record["operation"] == "a2d-commit" and record.get("value") == 1)
    crossing_time = Fraction(crossing["time"]["numerator"], crossing["time"]["denominator"])
    at_crossing = next(value for time_value, value in result.analog_samples
                       if time_value == crossing_time)
    later_values = [value for time_value, value in result.analog_samples
                    if time_value > crossing_time]
    assert later_values and later_values[0] < at_crossing
    assert tuple(path.name for path in sorted(output.iterdir())) == tuple(sorted(ARTIFACT_NAMES))
    for name in ARTIFACT_NAMES:
        assert (output / name).read_bytes().endswith(b"\n")
    assert json.loads((output / "state.json").read_text()) == result.state_document


def test_real_ngspice_failure_publishes_no_success_artifacts(tmp_path):
    destination = tmp_path / "existing-output"
    destination.mkdir()
    sentinel = destination / "keep.txt"
    sentinel.write_text("keep\n", encoding="utf-8")
    malformed = tmp_path / "malformed.cir"
    malformed.write_text("not a valid deck\n", encoding="utf-8")

    with pytest.raises(CosimError):
        run_ngspice_cosim(destination, deck=malformed, library_path=Path("/missing/libngspice.so"))

    assert sentinel.read_text(encoding="utf-8") == "keep\n"
    assert not any((destination / name).exists() for name in ARTIFACT_NAMES)


@pytest.mark.parametrize('explicit', (False, True))
def test_fixture_uses_selected_shared_library(tmp_path, monkeypatch, explicit):
    selected = tmp_path / 'candidate.so'; selected.write_bytes(b'candidate')
    other = tmp_path / 'explicit.so'; other.write_bytes(b'explicit')
    monkeypatch.setenv('AMSFORGE_NGSPICE_SHARED_LIBRARY', str(selected))
    if explicit: monkeypatch.setenv('NGSPICE_SHARED_LIBRARY', str(other))
    else: monkeypatch.delenv('NGSPICE_SHARED_LIBRARY', raising=False)
    assert ngspice_library_path() == (other if explicit else selected)

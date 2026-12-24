# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import hashlib

import pytest

from amsforge.spec_check.errors import CheckError
from amsforge.spec_check.run import load_run
from tests.spec_check.conftest import make_run, ramp_trace_text


def code_of(run_dir):
    with pytest.raises(CheckError) as info:
        load_run(run_dir)
    return info.value.code


def test_good_run_loads_with_hashes_and_unbound_trace(tmp_path):
    run = make_run(tmp_path, ramp_trace_text())
    loaded = load_run(run)
    assert loaded.trace.names == ("v(in)", "v(out)")
    assert loaded.manifest_sha256 == hashlib.sha256((run / "manifest.json").read_bytes()).hexdigest()
    assert loaded.trace_sha256 == hashlib.sha256((run / "trace.dat").read_bytes()).hexdigest()
    assert loaded.trace_binding == "unavailable: manifest does not hash trace.dat"


def test_manifest_trace_hash_is_checked_when_present(tmp_path):
    good = make_run(tmp_path, ramp_trace_text(), name="good")
    digest = hashlib.sha256((good / "trace.dat").read_bytes()).hexdigest()
    run = make_run(tmp_path, ramp_trace_text(), manifest_updates={"trace_sha256": digest}, name="bound")
    assert load_run(run).trace_binding == "verified: manifest trace_sha256"
    bad = make_run(tmp_path, ramp_trace_text(), manifest_updates={"trace_sha256": "0" * 64}, name="bad")
    assert code_of(bad) == "CHK-RUN-INVALID"


@pytest.mark.parametrize("updates", [{"status": "failed"}, {"schema_version": "9.9"}, {"source_sha256": None}])
def test_unusable_manifests_are_invalid(tmp_path, updates):
    assert code_of(make_run(tmp_path, ramp_trace_text(), manifest_updates=updates)) == "CHK-RUN-INVALID"


@pytest.mark.parametrize("updates", [{"bridges_sha256": "2" * 64}, {"testbench_sha256": None}])
def test_mixed_signal_or_unknown_run_kinds_are_unsupported(tmp_path, updates):
    assert code_of(make_run(tmp_path, ramp_trace_text(), manifest_updates=updates)) == "CHK-RUN-UNSUPPORTED"


def test_missing_or_malformed_manifest_is_invalid(tmp_path):
    run = make_run(tmp_path, ramp_trace_text())
    (run / "manifest.json").write_text("not json")
    assert code_of(run) == "CHK-RUN-INVALID"
    (run / "manifest.json").unlink()
    assert code_of(run) == "CHK-RUN-INVALID"


def test_testbench_that_differs_from_the_manifest_hash_is_invalid(tmp_path):
    run = make_run(tmp_path, ramp_trace_text())
    (run / "testbench.cir").write_bytes(b"* changed\n")
    assert code_of(run) == "CHK-RUN-INVALID"


def test_missing_trace_is_an_io_error(tmp_path):
    run = make_run(tmp_path, ramp_trace_text())
    (run / "trace.dat").unlink()
    assert code_of(run) == "CHK-IO"


def test_non_transient_trace_is_rejected(tmp_path):
    assert code_of(make_run(tmp_path, "v(in) v(out)\n1 2\n")) == "CHK-TRACE-INVALID"

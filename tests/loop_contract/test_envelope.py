# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import hashlib
import json

import pytest

import amsforge
from amsforge.loop_contract.envelope import (
    artifact, build_envelope, diagnostic, log_entry, render_envelope, validate_envelope)


def good(**updates):
    values = dict(command="simulate", stage="ngspice", status="failed", exit_code=1,
                  diagnostics=[diagnostic("AF7004", "ngspice failed", origin="tool")],
                  logs=[log_entry("ngspice", "stderr", "boom")])
    values.update(updates)
    return build_envelope(**values)


def test_diagnostic_has_five_keys_and_defaults():
    assert diagnostic("AF1001", "bad", origin="frontend") == {
        "code": "AF1001", "severity": "error", "origin": "frontend", "message": "bad", "span": None}


@pytest.mark.parametrize("kwargs", [{"origin": "nowhere"}, {"origin": "tool", "severity": "fatal"}])
def test_diagnostic_rejects_unknown_enums(kwargs):
    with pytest.raises(ValueError):
        diagnostic("AF1001", "bad", **kwargs)


def test_short_log_is_kept_whole():
    assert log_entry("ngspice", "stderr", "abc") == {
        "tool": "ngspice", "stream": "stderr", "excerpt": "abc", "truncated": False, "total_bytes": 3}


def test_multibyte_log_is_cut_on_a_character_boundary():
    entry = log_entry("ngspice", "stderr", "é" * 3000)
    assert entry["total_bytes"] == 6000 and entry["truncated"] is True
    assert len(entry["excerpt"].encode()) <= 4096 and set(entry["excerpt"]) == {"é"}


def test_huge_log_is_bounded():
    entry = log_entry("openvaf", "stdout", "x" * 5_000_000)
    assert len(entry["excerpt"]) == 4096 and entry["total_bytes"] == 5_000_000 and entry["truncated"]


def test_surrogates_and_nul_still_render_as_valid_utf8_json():
    envelope = good(logs=[log_entry("ngspice", "stderr", "bad\ud800 nul\x00")],
                    diagnostics=[diagnostic("AF7004", "m\ud800", origin="tool")])
    json.loads(render_envelope(envelope).encode("utf-8"))


@pytest.mark.parametrize("tool,stream", [("spice", "stderr"), ("ngspice", "log")])
def test_log_entry_rejects_unknown_tool_or_stream(tool, stream):
    with pytest.raises(ValueError):
        log_entry(tool, stream, "x")


def test_artifact_hashes_the_file_and_keeps_the_path(tmp_path):
    path = tmp_path / "out.ir.json"
    path.write_bytes(b"data")
    assert artifact("ir", str(path)) == {"role": "ir", "path": str(path), "sha256": hashlib.sha256(b"data").hexdigest()}
    with pytest.raises(OSError):
        artifact("ir", tmp_path / "missing")


def test_build_envelope_has_exactly_the_ten_keys():
    envelope = good()
    assert set(envelope) == {"schema_version", "tool", "command", "stage", "status", "exit_code",
                             "diagnostics", "artifacts", "logs", "result"}
    assert envelope["schema_version"] == "1.0"
    assert envelope["tool"] == {"name": "amsforge", "version": amsforge.__version__}
    validate_envelope(envelope)


def broken(**changes):
    envelope = good()
    for key, value in changes.items():
        if value is KeyError:
            del envelope[key]
        else:
            envelope[key] = value
    return envelope


@pytest.mark.parametrize("envelope", [
    broken(status="maybe"),
    broken(stage="compile"),
    broken(exit_code="1"),
    broken(exit_code=True),
    broken(stage=KeyError),
    {**good(), "extra": 1},
    broken(status="ok"),
    broken(result=[1]),
    broken(stage="simulate"),
])
def test_validator_rejects_malformed_envelopes(envelope):
    with pytest.raises(ValueError):
        validate_envelope(envelope)


def test_render_is_canonical_and_deterministic():
    first, second = render_envelope(good()), render_envelope(good())
    assert first == second and first.endswith("\n")
    document = json.loads(first)
    assert first == json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"

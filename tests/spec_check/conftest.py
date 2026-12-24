# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import hashlib
import json

import pytest


def ramp_trace_text() -> str:
    lines = ["time v(in) v(out)"]
    for i in range(25):
        t = i * 0.125
        v = min(1.0, max(0.0, t - 1.0))
        lines.append(f"{t!r} {v!r} {2 * v!r}")
    return "\n".join(lines) + "\n"


def make_run(tmp_path, trace_text: str, *, manifest_updates: dict | None = None, name: str = "run"):
    """Write a minimal pure-analog simulate output directory; a None update deletes the key."""
    run = tmp_path / name
    run.mkdir()
    deck = b"* deck\n.end\n"
    (run / "testbench.cir").write_bytes(deck)
    (run / "trace.dat").write_text(trace_text)
    manifest = {"schema_version": "1.0", "status": "completed",
                "source_sha256": "1" * 64, "testbench_sha256": hashlib.sha256(deck).hexdigest()}
    for key, value in (manifest_updates or {}).items():
        if value is None:
            manifest.pop(key, None)
        else:
            manifest[key] = value
    (run / "manifest.json").write_text(json.dumps(manifest, sort_keys=True))
    return run


@pytest.fixture
def ramp_trace():
    return ramp_trace_text()

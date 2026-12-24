# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Shared helpers for the harness helper tests."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / "src/amsforge/agent_skills/amsforge-harness/scripts/harness.py"


def load_helper():
    spec = importlib.util.spec_from_file_location("amsforge_harness_helper", HELPER)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_helper(capsys, helper, *argv):
    code = helper.main([str(a) for a in argv])
    captured = capsys.readouterr()
    assert captured.err == ""
    return code, json.loads(captured.out), captured.out


def make_inputs(tmp_path, *, with_reference=True):
    """A human work area: spec (optionally with a reference CSV), deck, model."""
    human = tmp_path / "human"
    human.mkdir()
    requirements = [{"id": "peak", "kind": "max_value", "signal": "v(out)",
                     "window": {"from": "0", "to": "3"}, "min": 1.9, "max": 2.1}]
    if with_reference:
        (human / "ref.csv").write_text("0,0\n3,2\n")
        requirements.append({"id": "wave", "kind": "waveform_band", "signal": "v(out)",
                             "window": {"from": "0", "to": "3"},
                             "reference": {"path": "ref.csv", "sha256": sha(human / "ref.csv")},
                             "band": {"abs": 0.1, "rel": 0.0}})
    spec = human / "check.json"
    spec.write_text(json.dumps({"schema_version": "1.0", "requirements": requirements}))
    deck = human / "testbench.cir"
    deck.write_text("* deck\n.end\n")
    model = tmp_path / "model.vams"
    model.write_text("module m; endmodule\n")
    return spec, deck, model

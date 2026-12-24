# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Run the current code on a fixture's inputs and return the bytes it writes (output formats)."""
import contextlib
import io
import json
import os
import re
from pathlib import Path
import tempfile

from amsforge.cli import main

ROOT = Path(__file__).resolve().parents[2]
GAIN = (ROOT / "tests" / "integration" / "fixtures" / "gain.vams").read_bytes()
DDT = (b"module cap(p,n); inout p,n; electrical p,n; parameter real c=1e-12;\n"
       b"  analog begin I(p,n) <+ c*ddt(V(p,n)); end\nendmodule\n")
CHECK_SPEC = {"schema_version": "1.0", "requirements": [
    {"id": "peak", "kind": "max_value", "signal": "v(out)", "window": {"from": "0", "to": "3"},
     "min": 1.9, "max": 2.1}]}

# (format, version) -> input files written into the fixture directory
INPUTS = {
    ("analysis-report", "1.0"): {"input.vams": GAIN},
    ("loop-envelope", "1.0"): {"input.vams": GAIN},
    ("check-result", "1.0"): {"spec.json": json.dumps(CHECK_SPEC).encode()},
    ("harness-output", "1.0"): {},
    ("ir", "1.1"): {"input.vams": GAIN},
    ("ir", "1.9"): {"input.vams": DDT},
}


def _cli(argv) -> bytes:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(argv)
    assert code == 0, (argv, code)
    return out.getvalue().encode()


@contextlib.contextmanager
def _workdir():
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as name:
        os.chdir(name)
        try:
            yield Path(name)
        finally:
            os.chdir(previous)


def _anonymize(content: bytes) -> bytes:
    """Replace machine-specific absolute paths so a frozen fixture carries no host details."""
    def walk(value):
        if isinstance(value, dict):
            return {k: walk(v) for k, v in value.items()}
        if isinstance(value, list):
            return [walk(v) for v in value]
        return "/ABSOLUTE-PATH" if isinstance(value, str) and value.startswith("/") else value
    return (json.dumps(walk(json.loads(content)), sort_keys=True, separators=(",", ":")) + "\n").encode()


def _harness(work: Path) -> dict:
    from tests.agent.harness_support import load_helper, make_inputs
    from tests.agent.test_harness_stage import FAKE, envelope
    helper = load_helper()
    spec, deck, model = make_inputs(work)
    script = work / "script.json"
    script.write_text(json.dumps([envelope("analyze", "ok")]))
    saved = {k: os.environ.get(k) for k in ("PYTHONPATH", "FAKE_ENVELOPES", "FAKE_ARGV_LOG")}
    os.environ.update(PYTHONPATH=str(FAKE), FAKE_ENVELOPES=str(script), FAKE_ARGV_LOG=str(work / "argv.log"))
    try:
        session = work / "session"
        for argv in (["init", "--session", session, "--spec", spec, "--deck", deck],):
            assert helper.main([str(a) for a in argv]) == 0
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert helper.main(["stage", "analyze", "--session", str(session), "--model", str(model)]) == 0
    finally:
        for key, value in saved.items():
            os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value)
    return {"output.json": _anonymize(out.getvalue().encode()),
            "lock.json": _anonymize((session / "lock.json").read_bytes()),
            "state.json": _anonymize((session / "state.json").read_bytes())}


def produce(fmt: str, version: str, inputs: dict) -> dict:
    """Return {file name: bytes} the current code writes for these inputs."""
    with _workdir() as work:
        for name, content in inputs.items():
            (work / name).write_bytes(content)
        if fmt == "analysis-report":
            return {"output.json": _cli(["analyze", "--format", "json", "input.vams"])}
        if fmt == "loop-envelope":
            return {"output.json": _cli(["analyze", "--format", "envelope", "input.vams"])}
        if fmt == "ir":
            _cli(["compile", "--emit-ir", "ir.json", "input.vams"])
            return {"ir.json": (work / "ir.json").read_bytes()}
        if fmt == "check-result":
            from tests.spec_check.conftest import make_run, ramp_trace_text
            run = make_run(work, ramp_trace_text())
            return {"output.json": _anonymize(_cli(["check", "--run", str(run), "--spec", "spec.json"]))}
        if fmt == "harness-output":
            return _harness(work)
    raise KeyError((fmt, version))


# ---- input formats: artifacts a stable reader must keep accepting ----------------------------

SPEC_FILE = {"schema_version": "1.0", "requirements": [
    {"id": "peak", "kind": "max_value", "signal": "v(out)", "window": {"from": "0", "to": "3"},
     "min": 1.9, "max": 2.1},
    {"id": "wave", "kind": "waveform_band", "signal": "v(out)", "window": {"from": "0", "to": "3"},
     "reference": {"path": "ref.csv", "sha256": "0" * 64}, "band": {"abs": 0.1, "rel": 0.0}}]}
PROBE_CONFIG = {"schema_version": "1.0", "probes": [{"select": "top.x", "operation": "event_value"}]}

INPUT_FORMATS = (("spec-check-file", "1.0"), ("simulate-manifest", "1.0"), ("ir", "1.0"),
                 ("probe-config", "1.0"), ("probe-recording", "1.0"))


def _json(value) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def _run_directory() -> dict:
    from amsforge.backends.ngspice.provenance import build_run_manifest, serialize_run_manifest
    from tests.spec_check.conftest import ramp_trace_text
    deck = b"* deck\n.end\n"
    manifest = build_run_manifest(GAIN, deck, {"openvaf": "OpenVAF 23.5.0", "ngspice": "ngspice-44.2"}, {})
    return {"manifest.json": serialize_run_manifest(manifest).encode(), "testbench.cir": deck,
            "trace.dat": ramp_trace_text().encode()}


def _legacy_ir() -> dict:
    from amsforge.frontend.semantic import Domain, ValueType
    from amsforge.frontend.source import SourcePosition, SourceSpan
    from amsforge.ir.codec import render_ir_json
    from amsforge.ir.model import IRContribution, IRDeclaration, IRExpr, IRModule, IRProcess
    span = SourceSpan("m.vams", SourcePosition(0, 1, 1), SourcePosition(5, 1, 6))
    declaration = IRDeclaration("d0", "a", "electrical", ValueType.REAL, Domain.ANALOG, span)
    reference = IRExpr("e0", "reference", ValueType.REAL, span, symbol="a")
    target = IRExpr("e1", "probe_v", ValueType.REAL, span, operands=(reference,))
    value = IRExpr("e2", "literal", ValueType.INTEGER, span, literal_value=1)
    process = IRProcess("p0", (IRContribution("s0", target, value, span),), span)
    module = IRModule("1.0", "m", (), (declaration,), (process,), span)
    return {"ir.json": render_ir_json(module).encode()}


def _recording() -> dict:
    import json as _json_module
    from amsforge.probes.inventory import ProbeContext
    from amsforge.project import load_project
    from amsforge.elaboration import elaborate_project
    from amsforge.ir.build_project import build_project_ir
    from tests.probes.test_recording_reader import make_recording

    with tempfile.TemporaryDirectory() as name:
        root = Path(name)

        def make(source="module top; integer x=0; initial x=1; endmodule", bridges=None):
            (root / "source.vams").write_text(source)
            path = root / "project.json"
            path.write_text(_json_module.dumps({"schema_version": "1.0", "top": "top", "sources": ["source.vams"]}))
            design = elaborate_project(load_project(path))
            module = build_project_ir(design, bridges, _analysis_only=bridges is None)
            return ProbeContext(design, module, bridges)

        directory, _ = make_recording(root, make)
        metadata = re.sub(rb"/tmp/[^/\"]+/", b"/ABSOLUTE-PATH/", (directory / "probe-recording.json").read_bytes())
        return {"probe-recording.json": metadata,
                "probe-observations.ndjson.gz": (directory / "probe-observations.ndjson.gz").read_bytes()}


def build_input_fixture(fmt: str, version: str) -> dict:
    """Return {file name: bytes} of a new input-format fixture written by the current code."""
    if fmt == "spec-check-file":
        return {"check.json": _json(SPEC_FILE), "ref.csv": b"0,0\n3,2\n"}
    if fmt == "simulate-manifest":
        return _run_directory()
    if fmt == "ir":
        return _legacy_ir()
    if fmt == "probe-config":
        return {"probes.json": _json(PROBE_CONFIG), "probes.yaml": b'schema_version: "1.0"\nprobes:\n  - select: top.x\n    operation: event_value\n'}
    if fmt == "probe-recording":
        return _recording()
    raise KeyError((fmt, version))

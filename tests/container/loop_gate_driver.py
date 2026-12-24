# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Run the packaged harness loop with the real tools; meant to run inside a profile container.

Usage: python loop_gate_driver.py --workspace DIR --out FILE
The workspace is the repository checkout (read-only is fine). Standard library only: the driver
installs the skills with `python -m amsforge skill install` and drives the installed harness helper.
Exit code 0 only when every scenario matched its expectation.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import traceback

SCENARIOS = ("correct-model", "wrong-gain-model", "spec-tamper", "envelopes-valid")
STAGES = ("analyze", "compile", "simulate", "check")
GOOD_MODEL = "module gain(a,b);\n  input a;\n  output b;\n  electrical a,b;\n  analog begin\n    V(b) <+ 2 * V(a);\n  end\nendmodule\n"
WRONG_MODEL = GOOD_MODEL.replace("2 * V(a)", "3 * V(a)")
# PULSE(0 1 1u 1u 1u 4u 10u) into a gain of 2: the gain over the flat top is 6.02 dB.
SPEC = {"schema_version": "1.0", "requirements": [
    {"id": "gain", "kind": "gain", "output": "v(out)", "input": "v(in)",
     "window": {"from": "3e-6", "to": "4e-6"}, "basis": "mean", "unit": "dB", "min": 6.0, "max": 6.05}]}
ENVELOPE_KEYS = {"schema_version", "tool", "command", "stage", "status", "exit_code", "diagnostics",
                 "artifacts", "logs", "result"}


class Rig:
    def __init__(self, root: Path, workspace: Path):
        self.root, self.workspace = root, workspace
        self.python = sys.executable
        self.skills = root / "skills"
        self.skills.mkdir()
        run = subprocess.run([self.python, "-m", "amsforge", "skill", "install", "--dest", str(self.skills)],
                             capture_output=True, text=True, timeout=120)
        if run.returncode != 0:
            raise RuntimeError(f"skill install failed: {run.stdout}{run.stderr}")
        self.helper = self.skills / "amsforge-harness" / "scripts" / "harness.py"

    def inputs(self, name: str):
        human = self.root / name / "human"
        human.mkdir(parents=True)
        spec = human / "check.json"
        spec.write_text(json.dumps(SPEC))
        deck = human / "testbench.cir"
        deck.write_bytes((self.workspace / "tests/integration/fixtures/gain_tran.cir").read_bytes())
        return spec, deck

    def call(self, *argv):
        run = subprocess.run([self.python, str(self.helper), *map(str, argv)], capture_output=True, text=True,
                             timeout=1800)
        try:
            document = json.loads(run.stdout)
        except ValueError:
            raise RuntimeError(f"helper printed no JSON (exit {run.returncode}): {run.stdout[:300]}{run.stderr[:300]}")
        return run.returncode, document

    def session(self, name: str, model_text: str):
        spec, deck = self.inputs(name)
        model = self.root / name / "model.vams"
        model.write_text(model_text)
        session = self.root / name / "session"
        code, doc = self.call("init", "--session", session, "--spec", spec, "--deck", deck)
        if code != 0:
            raise RuntimeError(f"init failed: {doc}")
        return session, model, spec

    def stage(self, session, model, name):
        return self.call("stage", name, "--session", session, "--model", model)


def _why(document) -> str:
    """Diagnostics and a log excerpt of the last stage, to explain a mismatch."""
    envelope = document.get("envelope") or {}
    logs = envelope.get("logs") or []
    return json.dumps({"harness": document.get("diagnostics"), "envelope": envelope.get("diagnostics"),
                       "log": (logs[0] if logs else None)}, sort_keys=True)[:1500]


def _result(name, expected, actual, detail=""):
    return {"name": name, "expected_next": expected, "actual_next": actual, "ok": expected == actual,
            "detail": detail}


def run_scenarios(workspace: Path, only=None) -> dict:
    """Run the scenarios (all, or the named subset) and return the report."""
    results, envelopes = [], []
    with tempfile.TemporaryDirectory() as name:
        rig = Rig(Path(name), workspace)

        def scenario(label, expected, body):
            if only is not None and label not in only:
                return
            try:
                actual, detail = body()
                results.append(_result(label, expected, actual, detail))
            except Exception:  # a scenario failure is data, not a crash
                results.append(_result(label, expected, "exception", traceback.format_exc(limit=3)))

        def correct():
            session, model, _ = rig.session("correct", GOOD_MODEL)
            document, trace = None, []
            for stage in STAGES:
                code, document = rig.stage(session, model, stage)
                envelopes.append(document.get("envelope"))
                trace.append(f"{stage}:{document['harness']['next']}:{(document.get('envelope') or {}).get('status')}")
                if document["harness"]["next"] != "proceed":
                    break
            return document["harness"]["next"], " ".join(trace) + " " + _why(document)

        def wrong():
            session, model, _ = rig.session("wrong", WRONG_MODEL)
            document, trace = None, []
            for stage in STAGES:
                code, document = rig.stage(session, model, stage)
                trace.append(f"{stage}:{document['harness']['next']}:{(document.get('envelope') or {}).get('status')}")
                if document["harness"]["next"] != "proceed":
                    break
            return f"{document['harness']['next']}@{stage}", " ".join(trace) + " " + _why(document)

        def tamper():
            session, model, spec = rig.session("tamper", GOOD_MODEL)
            rig.stage(session, model, "analyze")
            spec.chmod(0o644)  # the helper locks files read-only; an agent with the same rights can undo that
            spec.write_text(spec.read_text() + " ")
            code, document = rig.stage(session, model, "compile")
            codes = [d.get("code") for d in document.get("diagnostics", [])]
            return (document["harness"]["next"] if "HAR-LOCK" in codes else f"no-HAR-LOCK:{codes}"), str(codes)

        scenario("correct-model", "done", correct)
        scenario("wrong-gain-model", "fix_model@check", wrong)
        scenario("spec-tamper", "stop_human", tamper)

        def valid():
            bad = [i for i, e in enumerate(envelopes)
                   if not isinstance(e, dict) or not ENVELOPE_KEYS <= set(e) or not str(e["schema_version"]).startswith("1.")]
            return ("done" if envelopes and not bad else f"invalid:{bad or 'none-collected'}"), f"{len(envelopes)} envelopes"

        scenario("envelopes-valid", "done", valid)
    return {"scenarios": results, "ok": all(r["ok"] for r in results)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    report = run_scenarios(Path(args.workspace))
    Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

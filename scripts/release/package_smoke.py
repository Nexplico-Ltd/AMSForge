# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Exercise a separately installed AMSForge distribution."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile


SOURCE = "module independent_initials; parameter integer P=2; integer x,y; initial begin x=P; x=x+1; end initial begin y=P*2; end endmodule\n"
ARTIFACTS = ("model.ir.json", "state.json", "events.ndjson", "assignments.ndjson", "manifest.json")
REPEATED_ARTIFACTS = ("model.ir.json", "events.ndjson", "assignments.ndjson")


def _run(command: list[str], *, cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, cwd=cwd, env=env, text=True, capture_output=True, timeout=60)
    if result.returncode:
        raise RuntimeError(f"command failed ({result.returncode}): {command[1:]}\n{result.stderr}")
    return result


def _inspection_smoke(python: Path, cli: Path, root: Path, workspace: Path, env: dict[str, str]) -> dict:
    """Inspect an installed project recording after removing original inputs."""
    directory = root / "inspection-inputs"
    directory.mkdir()
    source = directory / "model.vams"
    source.write_text("module inspection_top; integer x; initial begin x=0; x=0; x<=1; #1 x=0; end endmodule\n")
    project = directory / "project.json"
    project.write_text(json.dumps({"schema_version":"1.0", "top":"inspection_top", "sources":["model.vams"]}))
    config, plan, policy = directory / "probes.json", directory / "plan.json", directory / "policy.json"
    config.write_text(json.dumps({"schema_version":"1.0", "probes":[{"select":"inspection_top.x", "operation":"event_value"}]}))
    policy.write_text(json.dumps({"schema_version":"1.0", "accepted_analog_samples":False}))
    _run([str(cli), "probe", "validate", "--project", str(project), "--config", str(config), "--output", str(plan)], cwd=workspace, env=env)
    run = root / "inspection-run"
    _run([str(cli), "simulate", "--event-engine", "python", "--project", str(project), "--probe-plan", str(plan), "--recording-policy", str(policy), "--output-dir", str(run)], cwd=workspace, env=env)
    import shutil
    shutil.rmtree(directory)
    args = ["probe", "inspect", "--run", str(run), "--format", "json", "--all"]
    first = _run([str(cli), *args], cwd=workspace, env=env)
    guard = ("import ctypes,subprocess,sys; "
             "deny=lambda *a,**k: (_ for _ in ()).throw(RuntimeError('offline inspection started native execution')); "
             "ctypes.CDLL=deny; subprocess.Popen=deny; "
             "from amsforge.cli import main; sys.exit(main(sys.argv[1:]))")
    second = _run([str(python), "-I", "-c", guard, *args], cwd=workspace, env=env)
    data = json.loads(first.stdout)
    values = [row["observation"]["value"] for row in data["timeline"]]
    matched = sum(row["assignment"]["status"] == "matched" for row in data["timeline"])
    if values != [None,0,0,1,0] or matched != 4 or first.stdout != second.stdout:
        raise RuntimeError("installed offline inspection lost evidence or reproducibility")
    text = _run([str(cli), "probe", "inspect", "--run", str(run)], cwd=workspace, env=env)
    if "uninitialized" not in text.stdout:
        raise RuntimeError("installed text inspection lost initialization")
    return {"values":values, "matched_assignments":matched, "repeat_bytes_match":True}


_PROBE = """
import importlib.resources, json, lark, amsforge, amsforge.frontend, amsforge.agent_skills
import amsforge.frontend.parser as parser
package = importlib.resources.files(amsforge.frontend)
grammar = package.joinpath('grammar.lark')
names = ('parser-tables.json', 'parser-tables-compilation_unit.bin', 'parser-tables-start.bin')
skill = importlib.resources.files(amsforge.agent_skills).joinpath('amsforge-diagnostics', 'SKILL.md').is_file()
present = all(package.joinpath(name).is_file() for name in names)
metadata = json.loads(package.joinpath(names[0]).read_text(encoding='utf-8')) if present else {}
text = grammar.read_text(encoding='utf-8') if grammar.is_file() else ''
print(json.dumps({'version': amsforge.__version__, 'module_path': amsforge.__file__,
    'grammar': grammar.is_file(), 'skill_packaged': skill, 'tables_present': present,
    'tables_expected_usable': present and metadata.get('lark_version') == lark.__version__,
    'tables_usable': present and all(parser._load_tables(start, text) is not None
                                     for start in ('compilation_unit', 'start'))}))
"""

def smoke_installed(python: Path, workspace: Path, *, version: str) -> dict:
    """Run installed imports and CLI commands from outside the source tree."""
    # Preserve the venv entry point; resolving its symlink selects the host Python.
    python, workspace = Path(python).absolute(), Path(workspace).resolve()
    cli = python.with_name("amsforge")
    if not python.is_file() or not cli.is_file():
        raise RuntimeError("installed Python interpreter or amsforge CLI is missing")
    workspace.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    probe = _run([str(python), "-I", "-c", _PROBE], cwd=workspace, env=env)
    identity = json.loads(probe.stdout)
    if identity["version"] != version:
        raise RuntimeError(f"installed package version must be {version}, got {identity['version']}")
    if not Path(identity["module_path"]).is_relative_to(python.parent.parent):
        raise RuntimeError(f"amsforge imported outside the target environment: {identity['module_path']}")
    if not identity["grammar"]:
        raise RuntimeError("installed parser grammar is missing")
    if not identity["skill_packaged"]:
        raise RuntimeError("installed agent skill files are missing")
    if not identity["tables_present"]:
        raise RuntimeError("installed parser tables are missing")
    if identity["tables_expected_usable"] and not identity["tables_usable"]:
        raise RuntimeError("installed parser tables are not usable (damaged or stale)")

    with tempfile.TemporaryDirectory(prefix="amsforge-package-smoke-", dir=workspace) as temporary:
        root = Path(temporary)
        source = root / "independent_initials.vams"
        source.write_text(SOURCE, encoding="utf-8")
        analysis = _run([str(cli), "analyze", str(source), "--format", "json"], cwd=workspace, env=env)
        analysis_payload = json.loads(analysis.stdout)
        if analysis_payload.get("status") != "supported":
            raise RuntimeError("installed CLI did not recognize the supported example")
        ir_path = root / "compiled.ir.json"
        _run([str(cli), "compile", str(source), "--emit-ir", str(ir_path)], cwd=workspace, env=env)
        ir = json.loads(ir_path.read_text(encoding="utf-8"))
        if ir.get("schema_version") != "1.2":
            raise RuntimeError("installed CLI emitted an unexpected event IR schema")
        outputs = (root / "first", root / "second")
        for output in outputs:
            _run([str(cli), "simulate", str(source), "--event-engine", "python", "--output-dir", str(output)], cwd=workspace, env=env)
            if tuple(sorted(path.name for path in output.iterdir())) != tuple(sorted(ARTIFACTS)):
                raise RuntimeError("installed CLI published unexpected event simulation artifacts")
        state = json.loads((outputs[0] / "state.json").read_text(encoding="utf-8"))
        values = {item["name"]: item["value"] for item in state["declarations"]}
        if {name: values.get(name) for name in ("P", "x", "y")} != {"P": 2, "x": 3, "y": 4}:
            raise RuntimeError("installed CLI produced unexpected event simulation state")
        repeat_matches = all(
            (outputs[0] / name).read_bytes() == (outputs[1] / name).read_bytes()
            for name in REPEATED_ARTIFACTS
        )
        if not repeat_matches:
            raise RuntimeError("installed CLI output is not deterministic across repeated runs")
        return {
            "version": identity["version"],
            "module_path": identity["module_path"],
            "analysis_status": analysis_payload["status"],
            "ir_schema_version": ir["schema_version"],
            "state": {name: values[name] for name in ("P", "x", "y")},
            "repeat_artifacts_match": repeat_matches,
            "inspection": _inspection_smoke(python, cli, root, workspace, env),
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", required=True, type=Path)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        report = smoke_installed(args.python, args.workspace, version=args.version)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

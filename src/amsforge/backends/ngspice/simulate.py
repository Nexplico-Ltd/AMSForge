# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile

from amsforge.backends.ngspice.compile import render_backend_source_text
from amsforge.backends.ngspice.publish import _publish_new_directory
from amsforge.backends.ngspice.provenance import (
    build_run_manifest,
    serialize_run_manifest,
)


@dataclass(frozen=True)
class SimulationError(Exception):
    stage: str
    detail: str
    stdout: str = ""
    stderr: str = ""
    model_fault: bool = False

    def __str__(self) -> str:
        return self.detail


def _validate_testbench_binding(deck_bytes: bytes, generated_netlist: str) -> None:
    try:
        deck = deck_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SimulationError(
            "output", f"testbench is not valid UTF-8: {exc}", model_fault=True
        ) from exc

    lines = []
    for line in deck.splitlines():
        if line.lstrip().startswith("*"):
            continue
        if re.match(r"^\s*\.end\s*(?:\$.*)?$", line, re.IGNORECASE):
            break
        lines.append(line)
    active_deck = "\n".join(lines)
    missing = []
    if not re.search(
        r"(?im)^\s*pre_osdi\s+['\"]?model\.osdi['\"]?(?:\s|$)", active_deck
    ):
        missing.append("pre_osdi model.osdi")
    if not re.search(
        r"(?im)^\s*\.model\s+af_instance\s+af_model(?:\s|$)", active_deck
    ):
        missing.append(".model af_instance af_model")

    generated_instance = re.search(
        r"(?im)^N1\s+(.+?)\s+af_instance\s*$", generated_netlist
    )
    if generated_instance is not None:
        expected_nodes = len(generated_instance.group(1).split())
        has_instance = any(
            (tokens := line.split())
            and tokens[0].casefold() == "n1"
            and tokens[-1].casefold() == "af_instance"
            and len(tokens) == expected_nodes + 2
            for line in lines
        )
        if not has_instance:
            missing.append(f"N1 instance with {expected_nodes} nodes ending in af_instance")

    if missing:
        raise SimulationError(
            "output",
            "testbench does not bind the generated model: missing " + "; ".join(missing),
            model_fault=True,
        )


def _probe_tool_version(tool: str, cwd: Path) -> str:
    try:
        result = subprocess.run(
            [tool, "--version"], cwd=cwd, text=True, capture_output=True, check=False
        )
    except OSError as exc:
        return f"unavailable: version probe failed ({exc})"
    if result.returncode != 0:
        return f"unavailable: version probe failed (exit {result.returncode})"

    marker = "openvaf" if tool == "openvaf" else "ngspice-"
    version_lines = [
        line.strip()
        for line in (result.stdout + "\n" + result.stderr).splitlines()
        if marker in line.casefold()
    ]
    if not version_lines:
        return "unavailable: version probe returned no recognized version line"
    return "\n".join(version_lines)


def run_simulation(source: Path, testbench: Path, output_dir: Path) -> None:
    """Compile a model and execute its supplied ngspice testbench privately."""
    if not output_dir.parent.is_dir():
        raise SimulationError("output", "output parent does not exist")
    if output_dir.exists() or output_dir.is_symlink():
        raise SimulationError("output", "destination already exists")

    try:
        deck_bytes = testbench.read_bytes()
    except OSError as exc:
        raise SimulationError("testbench", str(exc)) from exc

    try:
        source_bytes = source.read_bytes()
    except OSError as exc:
        raise SimulationError("source", str(exc)) from exc

    try:
        source_text = source_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SimulationError(
            "source", f"source is not valid UTF-8: {exc}", model_fault=True
        ) from exc

    # Keep frontend/backend diagnostics tied to the original source path.
    veriloga, netlist = render_backend_source_text(source_text, source)
    _validate_testbench_binding(deck_bytes, netlist)

    try:
        staging = Path(
            tempfile.mkdtemp(prefix=f".{output_dir.name}.amsforge-", dir=output_dir.parent)
        )
    except OSError as exc:
        raise SimulationError("output", str(exc)) from exc

    try:
        tool_versions = {
            "openvaf": _probe_tool_version("openvaf", staging),
            "ngspice": _probe_tool_version("ngspice", staging),
        }
        try:
            (staging / "model.va").write_text(veriloga, encoding="utf-8", newline="\n")
            (staging / "model.cir").write_text(netlist, encoding="utf-8", newline="\n")
            (staging / "testbench.cir").write_bytes(deck_bytes)
        except OSError as exc:
            raise SimulationError("output", str(exc)) from exc

        try:
            va_run = subprocess.run(
                ["openvaf", "model.va"],
                cwd=staging,
                text=True,
                capture_output=True,
                check=False,
            )
        except OSError as exc:
            raise SimulationError("openvaf", str(exc)) from exc
        if va_run.returncode != 0:
            raise SimulationError(
                "openvaf", va_run.stderr or va_run.stdout,
                stdout=va_run.stdout, stderr=va_run.stderr, model_fault=True,
            )

        osdi = staging / "model.osdi"
        try:
            has_osdi = osdi.is_file() and osdi.stat().st_size > 0
        except OSError as exc:
            raise SimulationError("openvaf", str(exc)) from exc
        if not has_osdi:
            raise SimulationError(
                "openvaf", "model.osdi is missing or empty",
                stdout=va_run.stdout, stderr=va_run.stderr, model_fault=True,
            )

        try:
            spice_run = subprocess.run(
                ["ngspice", "-b", "testbench.cir"],
                cwd=staging,
                text=True,
                capture_output=True,
                check=False,
            )
        except OSError as exc:
            raise SimulationError("ngspice", str(exc)) from exc
        if spice_run.returncode != 0:
            raise SimulationError(
                "ngspice", spice_run.stderr or spice_run.stdout,
                stdout=spice_run.stdout, stderr=spice_run.stderr, model_fault=True,
            )
        if not re.search(r"No\. of Data Rows\s*:\s*[1-9][0-9]*", spice_run.stdout):
            raise SimulationError(
                "ngspice", "no completed analysis rows",
                stdout=spice_run.stdout, stderr=spice_run.stderr, model_fault=True,
            )

        try:
            (staging / "openvaf.stdout").write_text(va_run.stdout, encoding="utf-8")
            (staging / "openvaf.stderr").write_text(va_run.stderr, encoding="utf-8")
            (staging / "ngspice.stdout").write_text(spice_run.stdout, encoding="utf-8")
            (staging / "ngspice.stderr").write_text(spice_run.stderr, encoding="utf-8")
            manifest = build_run_manifest(
                source_bytes, deck_bytes, tool_versions, os.environ
            )
            (staging / "manifest.json").write_text(
                serialize_run_manifest(manifest), encoding="utf-8", newline="\n"
            )
            _publish_new_directory(staging, output_dir)
        except OSError as exc:
            raise SimulationError("output", str(exc)) from exc
    finally:
        if staging.exists():
            shutil.rmtree(staging)

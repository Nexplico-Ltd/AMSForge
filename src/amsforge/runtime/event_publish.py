# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Publish deterministic artifacts from a time-zero event simulation."""

from __future__ import annotations

import hashlib
import json
import os
import platform
from collections.abc import Mapping
from pathlib import Path
import shutil
import tempfile

import amsforge
from amsforge.backends.ngspice.publish import _publish_new_directory
from amsforge.frontend.analyzer import AnalysisResult, analyze_text
from amsforge.ir import build_event_ir
from amsforge.ir.codec import render_ir_json
from amsforge.runtime import execute_event_ir


_CONTAINER_FIELDS = (
    "AMSFORGE_REVISION",
    "AMSFORGE_RUNTIME_PROFILE",
    "AMSFORGE_BASE_IMAGE",
    "AMSFORGE_BASE_IMAGE_DIGEST",
)


def render_event_manifest(
    source_bytes: bytes,
    environment: Mapping[str, str],
    until_tick: int | None = None,
) -> str:
    """Render canonical provenance for one event-only execution."""
    in_container = any(name in environment for name in _CONTAINER_FIELDS)

    def identity(name: str) -> str:
        if environment.get(name):
            return environment[name]
        if not in_container:
            return "unavailable: host execution"
        status = "unresolved" if name in _CONTAINER_FIELDS[:2] else "unavailable"
        return f"{status}: {name} not set"

    manifest = {
        "amsforge_version": amsforge.__version__,
        "base_image": identity("AMSFORGE_BASE_IMAGE"),
        "image_digest": identity("AMSFORGE_BASE_IMAGE_DIGEST"),
        "max_events_per_tick": 10_000,
        "project_revision": identity("AMSFORGE_REVISION"),
        "python_version": platform.python_version(),
        "runtime_profile": identity("AMSFORGE_RUNTIME_PROFILE"),
        "schema_version": "1.0",
        "source_sha256": hashlib.sha256(source_bytes).hexdigest(),
        "status": "completed",
    }
    if until_tick is not None:
        manifest["until_tick"] = until_tick
    return json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")) + "\n"


def run_event_simulation(
    source: Path,
    output_dir: Path,
    *,
    source_bytes: bytes | None = None,
    analysis_result: AnalysisResult | None = None,
    until_tick: int | None = None,
    event_engine: str | None = None,
) -> None:
    """Execute an event-only source (Rust by default) and atomically publish it."""
    if not output_dir.parent.is_dir():
        raise OSError(f"output parent directory does not exist: {output_dir.parent}")
    if output_dir.exists() or output_dir.is_symlink():
        raise FileExistsError(f"output destination already exists: {output_dir}")

    if (source_bytes is None) != (analysis_result is None):
        raise ValueError("source bytes and analysis result must be provided together")
    if source_bytes is None:
        source_bytes = source.read_bytes()
        source_text = source_bytes.decode("utf-8")
        analysis_result = analyze_text(source_text, str(source))
    result = analysis_result
    module = build_event_ir(result)
    from .event_engine import resolve_event_engine
    event_engine = resolve_event_engine(event_engine, mixed=False)
    if event_engine == 'rust':
        from .rust_core.single_source import run_rust_source
        staging=Path(tempfile.mkdtemp(prefix=f'.{output_dir.name}.amsforge-',dir=output_dir.parent))
        try:
            (staging/'model.ir.json').write_text(render_ir_json(module),encoding='utf-8')
            identity=run_rust_source(module,staging,until_tick=until_tick)
            manifest=json.loads(render_event_manifest(source_bytes,os.environ,until_tick=until_tick))
            manifest['event_engine']=identity
            (staging/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n',encoding='utf-8')
            _publish_new_directory(staging,output_dir)
        finally:
            if staging.exists():shutil.rmtree(staging)
        return
    run = execute_event_ir(
        module, max_events_per_tick=10_000, until_tick=until_tick
    )
    artifacts = {
        "model.ir.json": render_ir_json(module).encode("utf-8"),
        "state.json": run.state_json.encode("utf-8"),
        "events.ndjson": run.events_ndjson,
        "assignments.ndjson": run.assignments_ndjson,
        "manifest.json": render_event_manifest(
            source_bytes, os.environ, until_tick=until_tick
        ).encode("utf-8"),
    }

    staging = Path(
        tempfile.mkdtemp(prefix=f".{output_dir.name}.amsforge-", dir=output_dir.parent)
    )
    try:
        for name, content in artifacts.items():
            (staging / name).write_bytes(content)
        _publish_new_directory(staging, output_dir)
    finally:
        if staging.exists():
            shutil.rmtree(staging)

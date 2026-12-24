# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Production source-to-coordinator execution in a private staging directory."""
import ctypes.util
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from amsforge.bridges.config import parse_bridge_config
from amsforge.frontend.analyzer import analyze_text
from amsforge.ir.build_mixed import build_mixed_ir
from amsforge.ir.partition import partition_mixed_ir
from amsforge.backends.ngspice.mixed_compile import render_mixed_backend
from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
from amsforge.backends.ngspice.cosim_config import NgspiceA2DConfig, NgspiceD2AChannel, NgspiceCosimConfig, NgspiceSampledRealChannel
from amsforge.backends.ngspice.publish import _publish_new_directory
from amsforge.backends.ngspice.provenance import build_run_manifest, serialize_run_manifest
from amsforge.backends.ngspice.simulate import SimulationError, _validate_testbench_binding, _probe_tool_version
from amsforge.toolpaths import ngspice_storage_library
from amsforge.runtime.cosim import CosimCoordinator
from amsforge.runtime.cosim_contracts import CosimError
from amsforge.runtime.physical_time import CosimConfig, time_record
from amsforge.runtime.mixed_publish import serialize_mixed_artifacts


def _library_path() -> Path:
    configured = os.environ.get('NGSPICE_SHARED_LIBRARY') or os.environ.get('AMSFORGE_NGSPICE_SHARED_LIBRARY')
    if configured:
        return Path(configured)
    for known in (ngspice_storage_library(),
                  Path('/foss/tools/ngspice/lib/libngspice.so.0.0.12')):
        if known.is_file():
            return known
    located = ctypes.util.find_library('ngspice')
    if located and Path(located).is_file():
        return Path(located)
    raise SimulationError('ngspice', 'resolved shared-library file required; set NGSPICE_SHARED_LIBRARY')


def _compile_openvaf(command, *, cwd, timeout):
    return subprocess.run(command, cwd=cwd, timeout=timeout, text=True, capture_output=True, check=False)


def _validate_mixed_deck(deck_bytes, netlist):
    _validate_testbench_binding(deck_bytes, netlist)
    text = deck_bytes.decode('utf-8')
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith('*'):
            continue
        if re.match(r'(?i)^\.(include|inc|lib|control|endc)\b', stripped):
            raise SimulationError('testbench', f'unsupported deck dependency/control: {stripped}')
        if re.match(r'(?i)^pre_osdi\b', stripped) and stripped.split()[1:] != ['model.osdi']:
            raise SimulationError('testbench', 'only pre_osdi model.osdi is supported')
        if re.search(r'(?i)\b(file|pwlfile)\s*=', stripped):
            raise SimulationError('testbench', f'unsupported deck file dependency: {stripped}')


def run_mixed_simulation(source: Path, bridges: Path, testbench: Path, output_dir: Path, *, until_tick: int) -> None:
    source, bridges, testbench, output_dir = map(Path, (source, bridges, testbench, output_dir))
    if type(until_tick) is not int or until_tick < 0:
        raise SimulationError('configuration', 'until_tick must be a nonnegative integer')
    if not output_dir.parent.is_dir() or output_dir.exists() or output_dir.is_symlink():
        raise SimulationError('output', 'output parent must exist and destination must be new')
    try:
        source_bytes, bridge_bytes, deck_bytes = source.read_bytes(), bridges.read_bytes(), testbench.read_bytes()
        config = parse_bridge_config(bridge_bytes.decode('utf-8'), str(bridges))
        module = build_mixed_ir(analyze_text(source_bytes.decode('utf-8'), str(source), mixed=True), config)
    except (OSError, UnicodeError) as exc:
        raise SimulationError('input', str(exc)) from exc
    parts = partition_mixed_ir(module)
    rendered = render_mixed_backend(module, config)
    _validate_mixed_deck(deck_bytes, rendered['model.cir'])
    horizon = config.tick_period_seconds * until_tick
    runtime = CosimConfig(config.tick_period_seconds, horizon, config.event_time_tolerance_seconds,
                          config.max_same_time_iterations, config.max_events_per_time)
    staging, adapter = None, None
    stage = 'output'
    try:
        staging = Path(tempfile.mkdtemp(prefix=f'.{output_dir.name}.amsforge-', dir=output_dir.parent))
        for name, content in rendered.items():
            (staging / name).write_text(content, encoding='utf-8')
        # pre_osdi is a command, not a circuit card. The adapter explicitly loads the model.
        clean_deck = '\n'.join(line for line in deck_bytes.decode('utf-8').splitlines()
                               if not re.match(r'(?i)^\s*pre_osdi\b', line)) + '\n'
        (staging / 'testbench.cir').write_bytes(deck_bytes)
        runtime_deck = staging / '.runtime-input.cir'
        runtime_deck.write_text(clean_deck)
        stage = 'openvaf'
        compiled = _compile_openvaf(['openvaf', 'model.va'], cwd=staging, timeout=config.wall_timeout_seconds)
        if compiled.returncode or not (staging / 'model.osdi').is_file() or (staging / 'model.osdi').stat().st_size == 0:
            raise SimulationError(stage, compiled.stderr or compiled.stdout or 'model.osdi missing or empty')
        stage = 'ngspice'
        library = _library_path()
        digest = hashlib.sha256(library.read_bytes()).hexdigest()
        a2d_by_channel = {b.channel: b for b in config.bridges if b.direction == 'a2d'}
        backend = NgspiceCosimConfig(
            tuple(NgspiceA2DConfig(a2d_by_channel[e.channel].id, e.node,
                a2d_by_channel[e.channel].threshold, a2d_by_channel[e.channel].hysteresis,
                a2d_by_channel[e.channel].edge_direction) for e in config.a2d_endpoints),
            tuple(NgspiceD2AChannel(e.channel, e.source_name, e.source_kind) for e in config.d2a_endpoints),
            config.max_step_seconds, config.wall_timeout_seconds, library,
            tuple(NgspiceSampledRealChannel(e.channel,e.node) for e in config.sampled_real_endpoints))
        adapter = NgspiceAnalogAdapter(runtime_deck, backend, model_path=staging / 'model.osdi')
        coordinator = CosimCoordinator(parts.event, adapter, runtime, a2d=parts.a2d, d2a=parts.d2a,sampled_real=parts.sampled_real)
        stage = 'cosimulation'
        run = coordinator.run()
        stage = 'output'
        for name, content in serialize_mixed_artifacts(module, run, config).items():
            (staging / name).write_bytes(content)
        for name, content in {'openvaf.stdout': compiled.stdout, 'openvaf.stderr': compiled.stderr,
                              'ngspice.stdout': '\n'.join(adapter.messages) + '\n', 'ngspice.stderr': ''}.items():
            (staging / name).write_text(content)
        manifest = build_run_manifest(source_bytes, deck_bytes,
            {tool: _probe_tool_version(tool, staging) for tool in ('openvaf', 'ngspice')}, os.environ)
        manifest.update(bridges_sha256=hashlib.sha256(bridge_bytes).hexdigest(),
            ngspice_shared_library=str(library.resolve()), ngspice_shared_library_sha256=digest,
            ir_schema_version='1.8', bridge_schema_version='1.0', until_tick=until_tick,
            until_seconds=time_record(horizon), tick_period_seconds=time_record(config.tick_period_seconds),
            event_time_tolerance_seconds=time_record(config.event_time_tolerance_seconds),
            max_step_seconds=time_record(config.max_step_seconds), wall_timeout_seconds=config.wall_timeout_seconds,
            max_events_per_time=config.max_events_per_time, max_same_time_iterations=config.max_same_time_iterations)
        if getattr(adapter, 'crossing_refinement_evidence', None) is not None:
            manifest['ngspice_crossing_refinement'] = adapter.crossing_refinement_evidence
        if adapter.discontinuity_capability is not None:
            manifest['ngspice_discontinuity_capability'] = adapter.discontinuity_capability
        (staging / 'manifest.json').write_text(serialize_run_manifest(manifest))
        runtime_deck.unlink()
        adapter.close()
        adapter = None
        _publish_new_directory(staging, output_dir)
    except CosimError as exc:
        details = f'{exc}; time={exc.time}; iteration={exc.iteration}; bridges={exc.bridge_ids}'
        if adapter is not None:
            details += '; ngspice=' + '\n'.join(adapter.messages[-12:])
        if exc.span is not None:
            details += f'; source={exc.span.path}:{exc.span.start.line}:{exc.span.start.column}'
        raise SimulationError(stage, details) from exc
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SimulationError(stage, str(exc)) from exc
    finally:
        if adapter is not None:
            adapter.close()
        if staging is not None and staging.exists():
            shutil.rmtree(staging)

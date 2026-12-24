# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Focused CLI handlers for explicit mixed-domain compilation and execution."""
import os
from pathlib import Path
import shutil
import sys
import tempfile
from amsforge.bridges.config import read_bridge_config, BridgeConfigError
from amsforge.frontend.analyzer import analyze_text
from amsforge.ir.build import IRBuildError
from amsforge.ir.build_mixed import build_mixed_ir
from amsforge.ir.codec import render_ir_json
from amsforge.ir.validate import IRValidationError
from amsforge.backends.ngspice.mixed_compile import render_mixed_backend
from amsforge.backends.ngspice.mixed_simulate import run_mixed_simulation
from amsforge.backends.ngspice.publish import _publish_new_directory
from amsforge.backends.ngspice.simulate import SimulationError
from amsforge.runtime.event_values import EventExecutionError


def _report(error):
    diagnostic = getattr(error, 'diagnostic', None)
    if diagnostic is not None:
        span = diagnostic.span
        message = f'{span.path}:{span.start.line}:{span.start.column}: {diagnostic.code}: {diagnostic.message}'
    else:
        message = str(error)
    print(f'amsforge mixed: {message}', file=sys.stderr)
    return 1


def run_mixed_compile(source: str, bridges: str, *, emit_ir: str | None, output_dir: str | None) -> int:
    staging, temporary = None, None
    try:
        config = read_bridge_config(Path(bridges))
        result = analyze_text(Path(source).read_text(encoding='utf-8'), source, mixed=True)
        module = build_mixed_ir(result, config)
        if emit_ir is not None:
            output = Path(emit_ir)
            rendered = render_ir_json(module)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=output.parent,
                prefix=f'.{output.name}.amsforge-', delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(rendered)
            os.replace(temporary, output)
            temporary = None
        else:
            if output_dir is None:
                raise ValueError('backend compile requires --output-dir')
            output = Path(output_dir)
            if not output.parent.is_dir() or output.exists() or output.is_symlink():
                raise ValueError('output parent must exist and destination must be new')
            artifacts = render_mixed_backend(module, config)
            staging = Path(tempfile.mkdtemp(prefix=f'.{output.name}.amsforge-', dir=output.parent))
            for name, content in artifacts.items():
                (staging / name).write_text(content, encoding='utf-8')
            _publish_new_directory(staging, output)
            staging = None
        return 0
    except (OSError, UnicodeError, ValueError) as exc:
        return _report(exc)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        if staging is not None:
            shutil.rmtree(staging)


def run_mixed_simulate(source: str, bridges: str, testbench: str, output_dir: str, until_tick: int) -> int:
    try:
        run_mixed_simulation(Path(source), Path(bridges), Path(testbench), Path(output_dir), until_tick=until_tick)
        return 0
    except (OSError, UnicodeError, ValueError, SimulationError) as exc:
        return _report(exc)

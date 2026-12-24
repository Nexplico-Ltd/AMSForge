# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Record identities and selected settings without collecting unrelated secrets."""
import hashlib
import importlib.metadata
import os
from pathlib import Path
import platform
import subprocess
import sys

from amsforge.performance.codec import dumps
from amsforge.performance.worker import digest


def _git(*arguments):
    try:
        result = subprocess.run(['git', *arguments], capture_output=True, text=True, check=False,
                                cwd=Path(__file__).resolve().parents[2])
    except OSError:
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def collect_provenance(inputs: Path) -> dict[str, object]:
    dependencies = {}
    for name in ('amsforge', 'lark', 'PyYAML', 'pytest', 'amsforge-rust-runtime'):
        try: dependencies[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError: dependencies[name] = 'unavailable'
    paths = sorted(p for p in inputs.rglob('*') if p.is_file() and not p.is_symlink())
    dirty = _git('status', '--porcelain')
    root = Path(__file__).resolve().parents[2]
    benchmark_sources = {str(p.relative_to(root)): digest(p) for folder in ('scripts/performance', 'benchmarks/performance')
                         for p in sorted((root/folder).iterdir()) if p.is_file() and not p.is_symlink()}
    data = dict(python=sys.version, executable=sys.executable, package_path=__import__('amsforge').__file__,
        dependencies=dependencies, os=platform.platform(), machine=platform.machine(),
        clock_ticks_per_second=os.sysconf("SC_CLK_TCK"), memory_page_bytes=os.sysconf("SC_PAGE_SIZE"),
        revision=_git('rev-parse', 'HEAD') or os.environ.get('AMSFORGE_REVISION', 'unavailable'),
        dirty=bool(dirty) if dirty is not None else (False if os.environ.get('AMSFORGE_SOURCE_DIRTY_STATE') == 'clean' else 'unavailable'),
        benchmark_sources=benchmark_sources,
        inputs={str(p.relative_to(inputs)): digest(p) for p in paths},
        threads={key: os.environ.get(key) for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS')},
        launcher=os.environ.get('AMSFORGE_BENCHMARK_LAUNCHER', 'host'),
        image_identity=os.environ.get('AMSFORGE_BENCHMARK_IMAGE_ID', 'unavailable'),
        resource_limits={}, cpu_affinity=sorted(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else 'unavailable')
    for filename in ('cpu.max', 'memory.max'):
        path = Path('/sys/fs/cgroup')/filename
        data['resource_limits'][filename] = path.read_text().strip() if path.is_file() else 'unavailable'
    path = Path('/proc/cpuinfo')
    data['cpu_model'] = next((line.split(':',1)[1].strip() for line in path.read_text().splitlines()
                              if line.startswith('model name')), 'unavailable') if path.is_file() else 'unavailable'
    changes = _git('diff', '--binary', 'HEAD')
    data['tracked_changes_sha256'] = hashlib.sha256(changes.encode()).hexdigest() if changes is not None else None
    from .engine_policy import installed_runtime_identity
    data['event_runtime']=installed_runtime_identity()
    identity = {k: data[k] for k in ('python', 'dependencies', 'revision', 'tracked_changes_sha256', 'threads', 'benchmark_sources',
                                    'image_identity', 'resource_limits', 'cpu_affinity', 'cpu_model', 'event_runtime')}
    data['environment_id'] = hashlib.sha256(dumps(identity)).hexdigest()
    return data

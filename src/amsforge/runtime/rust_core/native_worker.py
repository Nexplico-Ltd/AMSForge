# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Standalone worker discovery and captured identity; never imports PyO3."""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import time

from amsforge.prepared_mixed.codec import strict_json
from .provenance import validate_engine_block


@dataclass(frozen=True)
class NativeWorkerIdentity:
    executable: Path
    engine: dict
    build: dict


def resolve_executable() -> Path:
    configured = os.environ.get('AMSFORGE_NATIVE_COSIM_WORKER')
    name = configured if configured is not None else shutil.which('amsforge-cosim-worker')
    if not name:
        raise ValueError('Native co-simulation worker is unavailable; install amsforge-cosim-worker or set AMSFORGE_NATIVE_COSIM_WORKER.')
    try:
        path = Path(name).resolve(strict=True)
    except OSError as exc:
        raise ValueError('Native co-simulation worker is unavailable at the selected path.') from exc
    if not path.is_file() or not os.access(path, os.X_OK):
        raise ValueError('Native co-simulation worker must be an executable regular file.')
    return path


def _digest(path: Path) -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def snapshot(executable: Path, *, timeout: float = 10) -> NativeWorkerIdentity:
    path = Path(executable).resolve(strict=True)
    if not path.is_file() or not os.access(path, os.X_OK):
        raise ValueError('Native co-simulation worker must be executable.')
    before = _digest(path)
    from amsforge.project_job_supervisor import _group_stats, _reap_process_group
    child = subprocess.Popen([str(path), '--identity'], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             start_new_session=True)
    try:
        stdout, _ = child.communicate(timeout=timeout)
        if _group_stats(child.pid):
            raise ValueError('Native identity probe left unexpected descendants.')
    finally:
        if child.poll() is None or _group_stats(child.pid):
            try:
                os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                child.communicate(timeout=.2)
            except subprocess.TimeoutExpired:
                pass
            _reap_process_group(child)
        else:
            child.wait()
    if child.returncode or len(stdout) > 16 * 1024 * 1024:
        raise ValueError('Native worker identity command failed or exceeded its metadata limit.')
    build = strict_json(stdout)
    keys = {'implementation', 'distribution_version', 'core_source_sha256', 'worker_source_sha256',
            'worker_cargo_lock_sha256', 'core_cargo_lock_sha256', 'dependency_inventory_sha256',
            'rustc', 'cargo', 'target', 'profile', 'rustflags', 'rustc_verbose',
            'compiler_pin_matches', 'runtime_qualified'}
    if (type(build) is not dict or set(build) != keys or build['implementation'] != 'native-worker'
            or build['target'] != 'x86_64-unknown-linux-gnu' or build['compiler_pin_matches'] is not True
            or type(build['runtime_qualified']) is not bool or build['profile'] not in ('debug', 'release')):
        raise ValueError('Unsupported native worker build identity.')
    for key in ('core_source_sha256', 'worker_source_sha256', 'worker_cargo_lock_sha256',
                'core_cargo_lock_sha256', 'dependency_inventory_sha256'):
        if type(build[key]) is not str or re.fullmatch('[0-9a-f]{64}', build[key]) is None:
            raise ValueError('Invalid native worker source/dependency digest.')
    for key in ('rustc', 'cargo'):
        if type(build[key]) is not str or build[key].split()[:2] != [key, '1.75.0']:
            raise ValueError('Native worker compiler does not match the pinned toolchain.')
    if any(type(build[key]) is not str for key in ('rustflags', 'rustc_verbose')):
        raise ValueError('Invalid native compiler metadata.')
    if _digest(path) != before:
        raise ValueError('Native worker executable changed during identity inspection.')
    engine = validate_engine_block(dict(schema_version='2.0', engine='rust', implementation='native-worker',
        distribution_version=build['distribution_version'], worker_sha256=before,
        core_source_sha256=build['core_source_sha256']))
    return NativeWorkerIdentity(path, engine, build)


def identity(executable: Path) -> dict:
    return snapshot(executable).engine


def snapshot_before_deadline(executable: Path, deadline: float, *, reserve: float = 0) -> NativeWorkerIdentity:
    remaining=deadline-time.monotonic()-reserve
    if remaining<=0:
        raise TimeoutError('native worker identity inspection exceeded the whole-job deadline')
    try:
        return snapshot(executable,timeout=min(10.0,remaining))
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError('native worker identity inspection exceeded the whole-job deadline') from exc


def build_identity(executable: Path) -> dict:
    return snapshot(executable).build


def command(executable: Path, descriptor: Path, result: Path, record: Path) -> tuple[str, ...]:
    return (str(executable), 'run', '--bundle', str(descriptor), '--result', str(result),
            '--record', str(record), '--supervisor-fd', '{supervisor_fd}')

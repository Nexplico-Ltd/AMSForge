# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Sample runner capacity while a bounded command executes, retaining failures."""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import time


def sample_capacity(paths: list[Path]) -> dict:
    memory = {}
    for line in Path('/proc/meminfo').read_text().splitlines():
        key, value = line.split(':', 1)
        if key in ('MemTotal', 'MemAvailable'):
            memory[key] = int(value.split()[0]) * 1024
    if set(memory) != {'MemTotal', 'MemAvailable'}:
        raise ValueError('required memory measurements unavailable')
    storage = {}
    for path in paths:
        info = os.statvfs(path)
        storage[str(path)] = {'total_bytes': info.f_blocks * info.f_frsize,
                              'free_bytes': info.f_bavail * info.f_frsize}
    return {'memory_total_bytes': memory['MemTotal'], 'memory_available_bytes': memory['MemAvailable'],
            'storage': storage}


def terminate_process_group(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=3)


def run_measured(argv: list[str], *, output: Path, interval_seconds: float = 1,
                 timeout_seconds: float = 21600, storage_paths: list[Path] | None = None,
                 sample=sample_capacity) -> int:
    """Return the actual command failure or a nonzero measurement/timeout failure."""
    if not argv or not math.isfinite(interval_seconds) or not math.isfinite(timeout_seconds) or interval_seconds <= 0 or timeout_seconds <= 0:
        raise ValueError('command and positive sampling/timeout intervals are required')
    paths = storage_paths or [Path.cwd()]
    paths = [path.resolve() for path in paths]
    output.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    report = {'schema_version': '1.0', 'argv': argv, 'samples': [], 'timed_out': False,
              'command_exit_code': None, 'status': 'running', 'minimum_free_bytes': {},
              'sampling_interval_seconds': interval_seconds}
    process = None

    def persist():
        report['elapsed_seconds'] = round(time.monotonic() - started, 3)
        temporary = output.with_suffix(output.suffix + '.tmp')
        temporary.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
        temporary.replace(output)

    def take_sample():
        row = sample(paths)
        row['elapsed_seconds'] = round(time.monotonic() - started, 3)
        report['samples'].append(row)
        for path, storage in row['storage'].items():
            previous = report['minimum_free_bytes'].get(path, storage['free_bytes'])
            report['minimum_free_bytes'][path] = min(previous, storage['free_bytes'])
        persist()

    result = 1
    try:
        take_sample()
        process = subprocess.Popen(argv, start_new_session=True)
        while process.poll() is None:
            elapsed = time.monotonic() - started
            if elapsed >= timeout_seconds:
                report['timed_out'] = True
                terminate_process_group(process)
                result = 124
                break
            try:
                process.wait(timeout=min(interval_seconds, timeout_seconds - elapsed))
            except subprocess.TimeoutExpired:
                pass
            take_sample()
        else:
            result = process.returncode
        report['command_exit_code'] = process.returncode
        take_sample()
    except (OSError, ValueError, KeyError) as exc:
        report['measurement_error'] = str(exc)
        if process is not None:
            terminate_process_group(process)
            report['command_exit_code'] = process.returncode
        result = 1
    except KeyboardInterrupt:
        report['measurement_error'] = 'measurement interrupted'
        if process is not None:
            terminate_process_group(process)
            report['command_exit_code'] = process.returncode
        result = 130
    report['status'] = 'passed' if result == 0 else 'failed'
    report['exit_code'] = result
    persist()
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--interval-seconds', type=float, default=1)
    parser.add_argument('--timeout-seconds', type=float, default=21600)
    parser.add_argument('--storage-path', action='append', type=Path)
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ['--'] else args.command
    def interrupted(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    try:
        return run_measured(command, output=args.output, interval_seconds=args.interval_seconds,
                            timeout_seconds=args.timeout_seconds, storage_paths=args.storage_path)
    except (OSError, ValueError) as exc:
        parser.exit(2, f'error: {exc}\n')


if __name__ == '__main__':
    raise SystemExit(main())

# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Record-only host storage and pressure observations taken around a measurement."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import time

_DISK_FIELDS = ('reads_completed', 'reads_merged', 'sectors_read', 'read_ms', 'writes_completed', 'writes_merged',
                'sectors_written', 'write_ms', 'io_in_progress', 'io_ms', 'weighted_io_ms', 'discards_completed',
                'discards_merged', 'sectors_discarded', 'discard_ms', 'flush_requests_completed', 'flush_ms')


def parse_pressure(text: str) -> dict:
    result = {}
    for line in text.splitlines():
        kind, *pairs = line.split()
        values = dict(pair.split('=') for pair in pairs)
        result[kind] = dict(avg10=float(values['avg10']), avg60=float(values['avg60']),
                            avg300=float(values['avg300']), total=int(values['total']))
    return result


def parse_diskstats(text: str, device: str) -> dict | None:
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[2] == device:
            return {name: int(value) for name, value in zip(_DISK_FIELDS, parts[3:])}
    return None


def _unavailable(reason):
    return dict(available=False, reason=str(reason))


def _read(path: Path, parse):
    try:
        return parse(path.read_text())
    except (OSError, ValueError, KeyError) as error:
        return _unavailable(f'{path}: {error}')


def _fsync_ms(mount: Path, samples: int) -> list[float] | dict:
    try:
        durations = []
        with tempfile.NamedTemporaryFile(dir=mount, prefix='.amsforge-probe-') as stream:
            block = b'\0'*4096
            for _ in range(samples):
                stream.write(block)
                stream.flush()
                start = time.perf_counter()
                os.fsync(stream.fileno())
                durations.append((time.perf_counter()-start)*1000)
        return durations
    except OSError as error:
        return _unavailable(error)


def snapshot(mount: Path, *, device: str, proc: Path = Path('/proc'), fsync_samples: int = 50) -> dict:
    proc, mount = Path(proc), Path(mount)
    disk = _read(proc/'diskstats', lambda text: parse_diskstats(text, device))
    if disk is None:
        disk = _unavailable(f'device {device} not present in diskstats')
    return dict(pressure={name: _read(proc/'pressure'/name, parse_pressure) for name in ('io', 'cpu')},
                diskstats=disk, loadavg=_read(proc/'loadavg', lambda text: [float(v) for v in text.split()[:3]]),
                fsync_ms=_fsync_ms(mount, fsync_samples), device=device, mount=str(mount))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mount', type=Path, required=True)
    parser.add_argument('--device', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--proc', type=Path, default=Path('/proc'))
    parser.add_argument('--fsync-samples', type=int, default=50)
    args = parser.parse_args(argv)
    try:
        data = snapshot(args.mount, device=args.device, proc=args.proc, fsync_samples=args.fsync_samples)
        with args.output.open('x', encoding='utf-8') as stream:
            stream.write(json.dumps(data, indent=2, sort_keys=True)+'\n')
            stream.flush()
            os.fsync(stream.fileno())
        return 0
    except OSError as error:
        print('Environment probe: '+str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())

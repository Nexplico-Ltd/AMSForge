# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Exact binary-event projection into an isolated pinned libfst writer."""
from dataclasses import dataclass
from fractions import Fraction
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from .csv_export import selected_signals
from .reader import file_digest
from .model import RecordingError
from .policy import strict_document

COMMIT = '518618135dea24344fb5499132e1d0da2e80dd7a'
ARCHIVE_SHA256 = '6c31dad3616c8f7eef7998e03fe282738a1627c6da36cb9781c8876ce0e9c204'
MAX_TIMESTAMP = 2**64 - 1


@dataclass(frozen=True, slots=True)
class FstLayout:
    signals: tuple
    tick_period: Fraction
    timescale_exponent: int
    record_count: int
    entries: tuple[tuple[tuple[str, ...], int], ...]


def _error(message):
    raise RecordingError('FST_ENCODING', message)


def _time(row, period):
    return row.tick * period if row.tick is not None else row.physical_time


def _exponent(value):
    if not value:
        return 127
    denominator = value.denominator
    powers = []
    for base in (2, 5):
        count = 0
        while denominator % base == 0:
            denominator //= base
            count += 1
        powers.append(count)
    if denominator != 1:
        _error('Event times cannot be represented by an exact decimal FST timescale.')
    exponent = -max(powers)
    integer = value / Fraction(10)**exponent
    while integer.numerator % 10 == 0:
        integer /= 10
        exponent += 1
    return exponent


def prepare_fst(reader, *, signal_ids, tick_period):
    metadata = reader.metadata
    if metadata.tick_period is not None:
        if tick_period is not None:
            _error('A mixed recording tick period cannot be overridden.')
        period = metadata.tick_period
    else:
        period = tick_period
    if type(period) is not Fraction or period <= 0:
        _error('Event-only FST export requires an explicit positive exact tick period.')
    if signal_ids is None:
        signal_ids = tuple(signal.signal_id for signal in metadata.signals if signal.operation == 'event_value')
    signals = selected_signals(metadata, signal_ids)
    if any(signal.operation != 'event_value' or signal.value_type != 'integer' for signal in signals):
        _error('FST supports integer binary event signals; use CSV or select a compatible subset.')
    ids = {signal.signal_id for signal in signals}
    exponent = 127
    count, maximum, previous = 0, Fraction(0), Fraction(0)
    for row in reader.iter_observations():
        if row.signal_id not in ids:
            continue
        if row.initialized and (type(row.value) is not int or row.value not in (0, 1)):
            _error('Initialized FST event values must be binary 0 or 1.')
        time = _time(row, period)
        if time is None or time < previous:
            _error('FST event times must be available and globally nondecreasing.')
        previous = time
        maximum = max(maximum, time)
        exponent = min(exponent, _exponent(time))
        count += 1
    if maximum == 0:
        exponent = 0
    if exponent < -128 or maximum / Fraction(10)**exponent > MAX_TIMESTAMP:
        _error('Exact FST times exceed the signed-byte timescale or unsigned 64-bit timestamp range.')
    paths = {}
    for handle, signal in enumerate(signals, 1):
        for path in (signal.canonical_path, *signal.aliases):
            if len(path) > 129:
                _error('FST supports at most 128 hierarchy scopes.')
            for name in path:
                try:
                    encoded = name.encode('utf-8')
                except UnicodeError as exc:
                    raise RecordingError('FST_ENCODING', 'FST hierarchy names must be UTF-8.') from exc
                if not encoded or any(value < 32 for value in encoded) or len(encoded) * 2 + 64 > 1024 * 1024:
                    _error('FST hierarchy name is empty, contains controls, or exceeds the command limit.')
            if path in paths and paths[path] != handle:
                _error('FST hierarchy aliases collide.')
            paths[path] = handle
    if not count or len(signals) > 1000000:
        _error('FST selection is empty or exceeds the native handle limit.')
    return FstLayout(signals, period, exponent, count, tuple(sorted(paths.items())))


def _writer_identity(writer_path):
    found = writer_path or os.environ.get('AMSFORGE_FST_WRITER') or shutil.which('amsforge-fst-writer')
    if found is None:
        raise RecordingError('FST_UNAVAILABLE', 'Install the pinned FST toolchain to export FST.')
    path = Path(found).resolve()
    prefix = path.parent.parent
    try:
        identity_path = prefix / 'share/fst-identity.json'
        identity = strict_document(identity_path.read_bytes(), format='json', source_path=str(identity_path))
        if (type(identity) is not dict or set(identity) != {'schema_version', 'source', 'profile', 'flush_interval_values', 'files', 'helper_sources'}
                or identity['schema_version'] != '1.0' or identity['source']['commit'] != COMMIT
                or identity['source']['archive_sha256'] != ARCHIVE_SHA256
                or identity['profile'] != 'single-thread-lz4-fixed-header-v1' or identity['flush_interval_values'] != 4096
                or path != prefix / 'bin/amsforge-fst-writer'):
            _error('FST writer has an unsupported native identity.')
        names = {'lib/libfst.so.1', 'bin/amsforge-fst-writer', 'bin/amsforge-fst-read', 'share/LICENSE'}
        if type(identity['files']) is not dict or set(identity['files']) != names:
            _error('FST writer identity has incomplete installed files.')
        for name in names:
            target = prefix / name
            if not target.resolve().is_relative_to(prefix.resolve()) or file_digest(target) != identity['files'][name]:
                _error('FST installed library, helper or license digest mismatch.')
        return path, identity
    except (OSError, ValueError, TypeError, KeyError) as exc:
        if isinstance(exc, RecordingError):
            raise
        raise RecordingError('FST_UNAVAILABLE', f'Cannot verify the pinned FST writer: {exc}') from exc


def _commands(reader, layout):
    yield f'header\t{layout.timescale_exponent}\t{len(layout.signals)}\n'
    scopes, defined = (), set()
    for path, handle in layout.entries:
        target = path[:-1]
        common = 0
        for left, right in zip(scopes, target):
            if left != right:
                break
            common += 1
        for _ in scopes[common:]:
            yield 'upscope\n'
        for name in target[common:]:
            yield f'scope\t{name.encode("utf-8").hex()}\n'
        scopes = target
        yield f'var\t{handle}\t{path[-1].encode("utf-8").hex()}\t{handle if handle in defined else 0}\n'
        defined.add(handle)
    for _ in scopes:
        yield 'upscope\n'
    handles = {signal.signal_id: handle for handle, signal in enumerate(layout.signals, 1)}
    current, values = None, {}
    unit = Fraction(10)**layout.timescale_exponent
    def group():
        timestamp = current / unit
        if timestamp.denominator != 1 or not 0 <= timestamp <= MAX_TIMESTAMP:
            _error('FST input time changed after preflight.')
        yield f'time\t{timestamp.numerator}\n'
        for handle, value in sorted(values.items()):
            yield f'value\t{handle}\t{value}\n'
    count = 0
    for row in reader.iter_observations():
        handle = handles.get(row.signal_id)
        if handle is None:
            continue
        time = _time(row, layout.tick_period)
        if current is not None and time < current:
            _error('FST event order changed after preflight.')
        if row.initialized and (type(row.value) is not int or row.value not in (0, 1)):
            _error('FST event value changed after preflight.')
        if current is not None and time != current:
            yield from group()
            values.clear()
        current = time
        values[handle] = str(row.value) if row.initialized else 'x'
        count += 1
    if count != layout.record_count:
        _error('FST input count changed after preflight.')
    if current is not None:
        yield from group()
    yield 'close\n'


def write_fst(reader, output: Path, layout: FstLayout, *, writer_path=None):
    writer, identity = _writer_identity(writer_path)
    process = None
    with tempfile.TemporaryFile(dir=output.parent) as diagnostics:
        try:
            process = subprocess.Popen([str(writer), str(output.absolute())], stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL, stderr=diagnostics, cwd=output.parent, text=True, encoding='ascii')
            for command in _commands(reader, layout):
                process.stdin.write(command)
            process.stdin.close()
            if process.wait(timeout=120) != 0:
                diagnostics.seek(0)
                raise RecordingError('FST_EXECUTION', diagnostics.read(8192).decode('utf-8', errors='replace'))
            checked = subprocess.run([str(writer.with_name('amsforge-fst-read')), str(output.absolute())],
                                     stdout=subprocess.DEVNULL, stderr=diagnostics, timeout=120, cwd=output.parent)
            if checked.returncode != 0:
                raise RecordingError('FST_EXECUTION', 'Native reader rejected the generated waveform.')
            return identity
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RecordingError('FST_EXECUTION', str(exc)) from exc
        finally:
            if process is not None:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill(); process.wait()
                if process.stdin is not None and not process.stdin.closed:
                    process.stdin.close()

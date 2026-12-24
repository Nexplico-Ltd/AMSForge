# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Privately staged, digest-bound diagnostic telemetry outside simulation output."""
import cProfile
from dataclasses import asdict
import hashlib
import io
import os
from pathlib import Path
import pstats
import shutil

from .codec import dumps, loads, parse_request, request_bytes, require, shape
from .collect import Collector, activate, current_collector


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            result.update(block)
    return result.hexdigest()


def run_measured_worker(request, directory: Path, operation) -> int:
    parse_request(request_bytes(request))
    directory.mkdir()
    collector = Collector()
    collector.directory = directory
    profiler = cProfile.Profile() if request.mode == 'profiled' else None
    collector.profiler=profiler
    parent=current_collector()
    parent_profiler=getattr(parent,'profiler',None) if parent is not None else None
    if profiler is not None and parent_profiler is not None:
        parent_profiler.disable()
    # Do not mask a runtime exception with a secondary telemetry failure.
    try:
        with activate(request, collector):
            if profiler:
                profiler.enable()
            try:
                code = operation()
            except BaseException:
                if profiler:
                    profiler.disable()
                raise
            if profiler:
                profiler.disable()
    finally:
        if profiler is not None and parent_profiler is not None:
            parent_profiler.enable()
    data = {'schema_version': '1.0', 'trial_id': request.trial_id, 'mode': request.mode,
            'process_id': os.getpid(), 'callback_profile_coverage': 'cProfile enabled in invoking thread; thread attribution is not guaranteed; native work is inclusive',
            **collector.snapshot()}
    (directory/'metrics.json').write_bytes(dumps(data))
    if profiler:
        profiler.dump_stats(str(directory/'profile.pstats'))
        stream = io.StringIO()
        pstats.Stats(profiler, stream=stream).sort_stats('cumulative', 'filename', 'line').print_stats()
        (directory/'profile.txt').write_text(stream.getvalue())
    names = ('metrics.json', 'profile.pstats', 'profile.txt') if profiler else ('metrics.json',)
    index = {'schema_version': '1.0', 'trial_id': request.trial_id,
             'request_sha256': hashlib.sha256(request_bytes(request)).hexdigest(),
             'artifacts': {name: digest(directory/name) for name in names}}
    (directory/'index.json').write_bytes(dumps(index))
    return code


def validate_worker_measurement(job, private: Path) -> tuple[Path, ...]:
    return validate_measurement(job.measurement_request, private/'measurement')


def validate_measurement(request, directory: Path) -> tuple[Path, ...]:
    require(request is not None, 'missing measurement request')
    require(not directory.is_symlink() and directory.is_dir(), 'measurement directory')
    index_path = directory/'index.json'
    require(not index_path.is_symlink() and index_path.is_file(), 'measurement index')
    require(index_path.stat().st_size <= 1024*1024, 'measurement index size')
    index = loads(index_path.read_bytes())
    shape(index, ('schema_version', 'trial_id', 'request_sha256', 'artifacts'))
    require(index['schema_version'] == '1.0' and index['trial_id'] == request.trial_id
            and index['request_sha256'] == hashlib.sha256(request_bytes(request)).hexdigest(), 'measurement identity')
    names = {'metrics.json', 'profile.pstats', 'profile.txt'} if request.mode == 'profiled' else {'metrics.json'}
    require(type(index['artifacts']) is dict and set(index['artifacts']) == names, 'measurement artifact names')
    for name in names:
        path = directory/name
        require(not path.is_symlink() and path.is_file() and digest(path) == index['artifacts'][name], 'measurement digest')
    metrics_path = directory/'metrics.json'
    require(metrics_path.stat().st_size <= 1024*1024, 'measurement metrics size')
    data = loads(metrics_path.read_bytes())
    shape(data, ('schema_version', 'trial_id', 'mode', 'process_id', 'callback_profile_coverage', 'timers', 'counters'))
    require(data['schema_version'] == '1.0' and data['trial_id'] == request.trial_id and data['mode'] == request.mode, 'measurement metrics identity')
    from .collect import NAMES
    require(type(data['process_id']) is int and data['process_id'] > 0, 'measurement process')
    for key in ('timers', 'counters'):
        require(type(data[key]) is dict and set(data[key]) <= NAMES, 'measurement keys')
    for row in data['timers'].values():
        shape(row, ('calls', 'inclusive_ns', 'exclusive_ns'))
        require(all(type(v) is int and v >= 0 for v in row.values())
                and row['exclusive_ns'] <= row['inclusive_ns'], 'timer values')
    require(all(type(v) is int and v >= 0 for v in data['counters'].values()), 'counter values')
    return tuple(directory/name for name in sorted(names))+(index_path,)


def transfer_worker_measurement(job, private: Path, destination: Path):
    paths = validate_worker_measurement(job, private)
    destination.mkdir()
    for path in paths:
        shutil.copyfile(path, destination/path.name)

# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Private fresh-process wrapper around the production CLI, not another runtime."""
from dataclasses import asdict
from pathlib import Path
import os
import sys

from amsforge.performance.codec import dumps, loads, parse_config, require, shape
from amsforge.performance.model import MeasurementRequest
from amsforge.performance.resources import sample_procfs
from amsforge.performance.worker import run_measured_worker
from .workloads import simulation_argv


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    require(len(argv) == 1, 'trial descriptor required')
    descriptor = Path(argv[0])
    data = loads(descriptor.read_bytes())
    version=data.get('schema_version')
    shape(data, ('schema_version', 'scenario', 'inputs', 'mode', 'trial_id') + (('event_engine',) if version=='1.1' else ()))
    require(data['schema_version'] in ('1.0','1.1') and data['mode'] in ('ordinary', 'instrumented', 'profiled'), 'trial descriptor mode/version')
    scenario = parse_config(dumps({'schema_version':'1.0', 'scenarios':[data['scenario']]})).scenarios[0]
    event_engine=data.get('event_engine','python')
    require(event_engine in ('python','rust'),'trial event engine')
    require(scenario.family=='event' or event_engine=='python','mixed trial requires explicit Python engine')
    directory = descriptor.parent
    rows = sample_procfs()
    identity = next((row.identity for row in rows if row.identity.pid == os.getpid()), None)
    require(identity is not None, 'Linux procfs root identity unavailable')
    ready = directory/'ready.json.tmp'
    ready.write_bytes(dumps(asdict(identity)))
    ready.replace(directory/'ready.json')
    require(sys.stdin.buffer.read(1) == b'G', 'parent handshake unavailable')
    from amsforge.cli import main as simulate
    args = simulation_argv(scenario, Path(data['inputs']), directory/'simulation')
    args += ['--event-engine',event_engine]
    if data['mode'] == 'ordinary':
        return simulate(args)
    return run_measured_worker(MeasurementRequest(data['mode'], data['trial_id']), directory/'telemetry', lambda: simulate(args))


if __name__ == '__main__':
    raise SystemExit(main())

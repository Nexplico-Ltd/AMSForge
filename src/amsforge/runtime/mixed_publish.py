# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Canonical semantic artifacts for mixed-domain runs."""
import json
from amsforge.bridges.config import render_bridge_config
from amsforge.ir.codec import render_ir_json
from amsforge.runtime.physical_time import time_record


def serialize_mixed_artifacts(module, run, config) -> dict[str, bytes]:
    values = dict(run.state)
    state = {'schema_version': '1.0', 'module': module.name,
             'final_time': time_record(run.final_time),
             'declarations': [{'name': name, 'value': value, 'initialized': value is not None}
                              for name, value in run.state]}
    return {'model.ir.json': render_ir_json(module).encode(),
            'bridges.json': render_bridge_config(config).encode(),
            'state.json': (json.dumps(state, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode(),
            'synchronization.ndjson': run.synchronization_ndjson,
            'events.ndjson': run.events_ndjson,
            'assignments.ndjson': run.assignments_ndjson}

# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Freeze a comparison schedule without rewriting an existing protocol."""

import argparse
import hashlib
import json
import os
from pathlib import Path

from .native_cosim_config import comparison_schedule, validate_config
from .native_cosim_audit import _load_json


def freeze(config: Path, output: Path) -> Path:
    config = Path(config)
    output = Path(output)
    raw = config.read_bytes()
    settings = _load_json(raw)
    validate_config(settings)
    schedule = comparison_schedule(settings)
    record = {
        'schema_version': '1.0',
        'config_sha256': hashlib.sha256(raw).hexdigest(),
        'config': settings,
        'schedule': schedule,
        'matrix_scope': 'partial-rc-only',
        'full_matrix_qualified': False,
    }
    record['canonical_config_sha256'] = hashlib.sha256(
        json.dumps(settings, sort_keys=True, separators=(',', ':')).encode()
    ).hexdigest()
    record['schedule_sha256'] = hashlib.sha256(
        json.dumps(schedule, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as stream:
        json.dump(record, stream, sort_keys=True, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args(argv)
    freeze(args.config, args.output)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

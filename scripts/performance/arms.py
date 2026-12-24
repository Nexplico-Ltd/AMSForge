# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Two benchmark arms and the interleaved trial order used by ADR-031 matrices."""
from dataclasses import dataclass
from pathlib import PurePosixPath
import re
from amsforge.performance.codec import loads, require, shape
from amsforge.performance.model import BenchmarkConfig, Scenario


@dataclass(frozen=True)
class Arm:
    label: str
    pythonpath: str | None
    event_engine: str


def parse_arms(data: bytes) -> tuple[Arm, Arm]:
    document = loads(data)
    shape(document, ('schema_version', 'arms'))
    require(document['schema_version'] == '1.0', 'arms schema version')
    rows = document['arms']
    require(type(rows) is list and len(rows) == 2, 'exactly two arms')
    arms = []
    for row in rows:
        shape(row, ('label', 'pythonpath', 'event_engine'))
        require(type(row['label']) is str and re.fullmatch(r'[a-z][a-z0-9-]{0,31}', row['label']) is not None, 'arm label')
        require(row['event_engine'] in ('python', 'rust'), 'arm event engine')
        path = row['pythonpath']
        require(path is None or (type(path) is str and PurePosixPath(path).is_absolute()), 'arm pythonpath must be absolute')
        arms.append(Arm(row['label'], path, row['event_engine']))
    require(arms[0].label != arms[1].label, 'unique arm labels')
    return arms[0], arms[1]


def interleaved_schedule(config: BenchmarkConfig, arms: tuple[Arm, Arm]) -> list[tuple[Scenario, str, int, bool, int]]:
    """Per scenario: warmups, then ordinary repetitions, then diagnostics; arm order alternates."""
    require(len(arms) == 2, 'exactly two arms')
    rows = []
    for scenario in config.scenarios:
        for warmup, count in ((True, config.warmups), (False, config.repetitions)):
            for n in range(count):
                order = (0, 1) if n % 2 == 0 else (1, 0)
                rows.extend((scenario, 'ordinary', n, warmup, index) for index in order)
        for mode in ('instrumented', 'profiled'):
            rows.extend((scenario, mode, 0, False, index) for index in (0, 1))
    return rows

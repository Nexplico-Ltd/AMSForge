# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""ADR-031 qualification configurations copy the frozen scenarios with fifteen samples."""
import hashlib
import json
from pathlib import Path

from amsforge.performance.codec import parse_config

DIRECTORY = Path('scripts/performance')
REGRESSION = ('event-center', 'event-delay-100', 'event-compat-computed',
              'mixed-center', 'mixed-probes-0', 'mixed-horizon-2000000')


def load(name):
    return parse_config((DIRECTORY/name).read_bytes())


def test_scenarios_match_source_configs():
    for new, old in (('baseline-adr031.json', 'baseline.json'), ('event-compat-adr031.json', 'event-compat.json')):
        current, source = load(new), load(old)
        assert current.scenarios == source.scenarios
        assert (current.warmups, current.repetitions) == (1, 15)
        assert current.sample_interval_seconds == source.sample_interval_seconds
        assert current.timeout_seconds == source.timeout_seconds


def test_regression_scenarios_are_the_frozen_six():
    config = load('regression-adr031.json')
    known = {s.id: s for name in ('baseline.json', 'event-compat.json') for s in load(name).scenarios}
    assert tuple(s.id for s in config.scenarios) == REGRESSION
    assert all(s == known[s.id] for s in config.scenarios)
    assert (config.warmups, config.repetitions) == (1, 15)


def test_original_configs_are_unchanged():
    digests = {name: hashlib.sha256((DIRECTORY/name).read_bytes()).hexdigest() for name in ('baseline.json', 'event-compat.json')}
    assert digests == {'baseline.json': '86a42a48165e716e250d2744167b394b2611a8fd4bf2b136aa8d88ee918bdc18',
                       'event-compat.json': '6eb0b79a78b27d0780a079af34ca6799acd3f9ed25b79e83ae458e67d465d3a8'}

# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json

import pytest

from amsforge.ir.codec import parse_ir_json
from tests.compat.fixtures import FIXTURES, is_additive
from tests.compat.producers import INPUTS, produce

CASES = {
    ("analysis-report", "1.0"): ["output.json"],
    ("loop-envelope", "1.0"): ["output.json"],
    ("check-result", "1.0"): ["output.json"],
    ("harness-output", "1.0"): ["output.json", "lock.json", "state.json"],
    ("ir", "1.1"): ["ir.json"],
    ("ir", "1.9"): ["ir.json"],
}


@pytest.mark.parametrize("key", CASES, ids=lambda k: f"{k[0]}/{k[1]}")
def test_current_output_is_a_superset_of_the_frozen_baseline(key):
    directory = FIXTURES / key[0] / key[1]
    inputs = {name: (directory / name).read_bytes() for name in INPUTS[key]}
    current = produce(key[0], key[1], inputs)
    for name in CASES[key]:
        baseline = json.loads((directory / name).read_bytes())
        assert is_additive(baseline, json.loads(current[name])) == [], name


@pytest.mark.parametrize("version", ["1.1", "1.9"])
def test_the_current_reader_accepts_the_frozen_ir(version):
    module = parse_ir_json((FIXTURES / "ir" / version / "ir.json").read_text())
    assert module.schema_version == version


def test_baseline_declares_the_version_of_its_directory():
    for (fmt, version), names in CASES.items():
        for name in names:
            data = json.loads((FIXTURES / fmt / version / name).read_bytes())
            if name == "state.json":
                continue  # state.json carries no schema_version of its own
            assert data["schema_version"] == version, (fmt, name)


def test_no_fixture_carries_host_paths():
    for directory in (FIXTURES / fmt / version for fmt, version in CASES):
        for path in directory.glob("*.json"):
            text = path.read_text()
            assert "/home/" not in text and "/tmp/" not in text, path

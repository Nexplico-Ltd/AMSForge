# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from fractions import Fraction
from pathlib import Path

from benchmarks.cdr.reference.prbs import load_scenario


ROOT = Path(__file__).parents[2] / "benchmarks/cdr"


def test_scenario_has_one_jitter_free_gigabit_case_and_nonzero_offset():
    scenario = load_scenario(ROOT / "scenario.json")
    assert scenario.bit_period == Fraction(1, 10**9)
    assert scenario.horizon == Fraction(4096, 10**9)
    assert scenario.initial_frequency_hz != scenario.nominal_frequency_hz
    assert scenario.initial_phase_cycles != 0
    assert scenario.jitter_seconds == 0
    assert scenario.channel == "unity"
    assert scenario.capacitance_farads > 0
    assert scenario.resistance_ohms > 0
    assert scenario.pump_current_amperes > 0
    assert scenario.event_priority == ("data", "clock", "pd", "pump")


def test_project_lists_existing_source_components():
    project = json.loads((ROOT / "project.json").read_text())
    assert project["top"] == "cdr_top"
    assert len(project["sources"]) == 6
    assert all((ROOT / source).is_file() for source in project["sources"])

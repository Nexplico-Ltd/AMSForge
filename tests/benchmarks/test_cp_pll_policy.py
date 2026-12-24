# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from decimal import Decimal, localcontext
from fractions import Fraction
import hashlib
import json
from pathlib import Path

import pytest
from tests.cp_pll_workspace import sources_for_tests

from benchmarks.cp_pll.reference.block_checks import (
    cp_lpf_derivative, vco_half_ticks, validate_block_policy,
)

ROOT = Path(__file__).parents[2] / "benchmarks/cp_pll"


def test_nominal_half_period_and_extreme_controls():
    assert vco_half_ticks(Decimal("0.9")) == 50000
    assert vco_half_ticks(Decimal("0")) == 50227
    assert vco_half_ticks(Decimal("1.8")) == 49777
    assert vco_half_ticks(Decimal("-1")) == 50227
    assert vco_half_ticks(Decimal("2")) == 49777
    with localcontext() as context:
        context.prec = 80
        delta = Decimal("1e-50")
        assert vco_half_ticks(Decimal("0.9") + delta) == 50000
        assert vco_half_ticks(Decimal("0.9") - delta) == 50001
    for bad in (Decimal("NaN"), Decimal("Infinity")):
        with pytest.raises(ValueError):
            vco_half_ticks(bad)


def test_up_charges_and_down_discharges_with_upstream_pair():
    assert cp_lpf_derivative(0.0, 0.0, 100e-6, polarity=-1) == pytest.approx((20e6, 0))
    assert cp_lpf_derivative(0.0, 0.0, -100e-6, polarity=-1) == pytest.approx((-20e6, 0))
    assert cp_lpf_derivative(1.0, 0.0, 0.0, polarity=-1) == pytest.approx((-7.998e6, 160000))
    assert cp_lpf_derivative(1.0, 0.0, 0.0, polarity=1) == pytest.approx((-8.002e6, 160000))
    with pytest.raises(ValueError):
        cp_lpf_derivative(0, 0, 0, polarity=0)
    with pytest.raises(ValueError):
        cp_lpf_derivative(float("nan"), 0, 0, polarity=-1)


def test_policy_has_separate_error_categories():
    policy = json.loads((ROOT / "closed_loop_policy.json").read_text())
    validate_block_policy(policy)
    assert Fraction(**policy["timing"]["tick_period_seconds"]) == Fraction(1, 10**15)
    assert Fraction(**policy["timing"]["event_time_tolerance_seconds"]) == 0
    assert Fraction(**policy["timing"]["horizon_seconds"]) == Fraction(40, 10**6)
    broken = json.loads(json.dumps(policy))
    broken["solver"]["reltol"] = -1
    with pytest.raises(ValueError):
        validate_block_policy(broken)
    broken = json.loads(json.dumps(policy))
    broken["comparison"]["current"]["absolute"] = float("nan")
    with pytest.raises(ValueError):
        validate_block_policy(broken)


def test_closed_loop_upstream_inventory_is_hash_verified():
    provenance = json.loads((ROOT / "closed_loop_provenance.json").read_text())
    assert provenance["revision"] == "a6a1ea1c7dc2c300beb2b3e82d984122123a9c65"
    assert {item["upstream_path"] for item in provenance["files"]} == {
        "src/pfd.vams", "src/cp.vams", "src/lpf.vams", "src/vco.vams",
        "src/divider.vams", "src/pll_top.vams",
    }
    for item in provenance["files"]:
        assert hashlib.sha256((sources_for_tests() / item["local_path"]).read_bytes()).hexdigest() == item["sha256"]

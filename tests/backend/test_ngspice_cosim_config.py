# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.

from fractions import Fraction

import pytest

from amsforge.backends.ngspice.cosim_config import (
    A2DSchmittState,
    NgspiceA2DConfig,
    NgspiceCosimConfig,
    NgspiceD2AChannel,
)


def _config(**overrides):
    values = {
        "a2d": (NgspiceA2DConfig("sense", "out", 1.0, 0.4),),
        "d2a": (NgspiceD2AChannel("drive", "Vdrive", "voltage"),),
        "max_step_seconds": Fraction(1, 1_000_000),
        "wall_timeout_seconds": 10.0,
    }
    values.update(overrides)
    return NgspiceCosimConfig(**values)


@pytest.mark.parametrize(
    "factory",
    [
        lambda: NgspiceA2DConfig("", "out", 1.0),
        lambda: NgspiceA2DConfig("sense", "", 1.0),
        lambda: NgspiceA2DConfig("sense", "out", float("nan")),
        lambda: NgspiceA2DConfig("sense", "out", True),
        lambda: NgspiceA2DConfig("sense", "out", 1.0, float("inf")),
        lambda: NgspiceA2DConfig("sense", "out", 1.0, -0.1),
        lambda: NgspiceA2DConfig("sense", "out", 1.0, 0.0, "both-directions"),
        lambda: NgspiceD2AChannel("drive", "Vdrive", "behavioral"),
        lambda: _config(max_step_seconds=Fraction(0)),
        lambda: _config(max_step_seconds=0.1),
        lambda: _config(wall_timeout_seconds=float("inf")),
        lambda: _config(wall_timeout_seconds=True),
    ],
)
def test_config_rejects_nonfinite_and_boolean_numbers(factory):
    with pytest.raises((TypeError, ValueError)):
        factory()


@pytest.mark.parametrize(
    "kwargs",
    [
        {
            "a2d": (
                NgspiceA2DConfig("sense", "n1", 1.0),
                NgspiceA2DConfig("sense", "n2", 2.0),
            ),
        },
        {
            "d2a": (
                NgspiceD2AChannel("drive", "V1", "voltage"),
                NgspiceD2AChannel("drive", "V2", "voltage"),
            ),
        },
        {
            "d2a": (
                NgspiceD2AChannel("drive1", "V1", "voltage"),
                NgspiceD2AChannel("drive2", "V1", "voltage"),
            ),
        },
    ],
)
def test_config_rejects_duplicate_bridge_channel_and_source_ids(kwargs):
    with pytest.raises(ValueError, match="duplicate"):
        _config(**kwargs)


def test_same_node_can_have_multiple_comparators():
    config = _config(
        a2d=(
            NgspiceA2DConfig("low", "out", 0.5),
            NgspiceA2DConfig("high", "out", 1.5),
        )
    )

    assert tuple(item.node for item in config.a2d) == ("out", "out")


def test_config_snapshots_sequences_and_normalizes_values():
    a2d = [NgspiceA2DConfig("sense", "out", 1)]
    d2a = [NgspiceD2AChannel("drive", "Vdrive", "voltage")]
    config = _config(a2d=a2d, d2a=d2a, wall_timeout_seconds=10)
    a2d.append(NgspiceA2DConfig("later", "other", 2))
    d2a.clear()

    assert config.a2d == (NgspiceA2DConfig("sense", "out", 1.0),)
    assert config.d2a == (NgspiceD2AChannel("drive", "Vdrive", "voltage"),)
    assert config.max_step_seconds == Fraction(1, 1_000_000)
    assert config.wall_timeout_seconds == 10.0


def test_schmitt_baseline_inside_band():
    state = A2DSchmittState(NgspiceA2DConfig("sense", "out", 1.0, 0.4))

    assert state.initialize(1.1) == 1
    assert state.initialize(0.9) == 0


def test_schmitt_uses_centered_trip_points():
    state = A2DSchmittState(NgspiceA2DConfig("sense", "out", 1.0, 0.4))
    assert state.initialize(0.5) == 0

    assert state.observe(1.199) is None
    assert state.observe(1.2) == 1
    assert state.observe(0.801) is None
    assert state.observe(0.8) == 0


@pytest.mark.parametrize(
    ("direction", "expected"),
    [("rising", [1, None, 1]), ("falling", [None, 0, None]), ("both", [1, 0, 1])],
)
def test_schmitt_filters_disabled_direction(direction, expected):
    state = A2DSchmittState(NgspiceA2DConfig("sense", "out", 1.0, 0.2, direction))
    assert state.initialize(0.0) == 0

    assert state.observe(1.1) == expected[0]
    assert state.observe(0.9) == expected[1]
    assert state.observe(1.1) == expected[2]
    assert state.observe(1.1) is None


def test_zero_hysteresis_uses_center_threshold():
    state = A2DSchmittState(NgspiceA2DConfig("sense", "out", 1.0))
    assert state.initialize(0.0) == 0

    assert state.observe(1.0) == 1
    assert state.observe(1.0) is None
    assert state.observe(0.999) == 0


def test_nonfinite_sample_fails():
    state = A2DSchmittState(NgspiceA2DConfig("sense", "out", 1.0))
    state.initialize(0.0)

    with pytest.raises(ValueError, match="finite"):
        state.observe(float("nan"))

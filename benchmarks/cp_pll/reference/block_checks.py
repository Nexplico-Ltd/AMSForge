# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Independent CP-PLL block equations; no compiler/runtime dependencies."""
from decimal import Decimal, ROUND_CEILING, localcontext
from fractions import Fraction
import math


def vco_half_ticks(control: Decimal) -> int:
    if not isinstance(control, Decimal) or not control.is_finite():
        raise ValueError("control must be a finite Decimal voltage")
    with localcontext() as context:
        context.prec = 80
        clamped = min(max(control, Decimal(0)), Decimal("1.8"))
        frequency = Decimal("10e9") + Decimal("50e6") * (clamped - Decimal("0.9"))
        ticks = Decimal("0.5") / frequency / Decimal("1e-15")
        return int(ticks.to_integral_value(rounding=ROUND_CEILING))


def cp_lpf_derivative(control: float, auxiliary: float, pump: float, *, polarity: int) -> tuple[float, float]:
    if type(polarity) is not int or polarity not in (-1, 1):
        raise ValueError("LPF polarity must be -1 or 1")
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (control, auxiliary, pump)):
        raise ValueError("state and current must be finite")
    # Outgoing CP current is pump + control/rout. LPF polarity multiplies
    # both passive nodal rows; eliminating it from row 2 preserves its sign.
    resistor_current = (control - auxiliary) / 25000.0
    control_rate = (-polarity * (pump + control / 100e6) - resistor_current) / 5e-12
    auxiliary_rate = resistor_current / 250e-12
    return control_rate, auxiliary_rate


def validate_block_policy(policy: dict) -> None:
    try:
        timing, solver, comparison = (policy[k] for k in ("timing", "solver", "comparison"))
        for name in ("tick_period_seconds", "event_time_tolerance_seconds", "horizon_seconds"):
            record = timing[name]
            if set(record) != {"numerator", "denominator"} or any(type(v) is not int for v in record.values()):
                raise ValueError("time must be an exact rational")
            if record["denominator"] <= 0:
                raise ValueError("time denominator must be positive")
            value = Fraction(**record)
            if value < 0 or name != "event_time_tolerance_seconds" and value == 0:
                raise ValueError("invalid time")
        for key in ("reltol", "abstol_amperes", "vntol_volts", "block_max_step_seconds"):
            value = solver[key]
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise ValueError("solver controls must be finite and positive")
        if solver["integration"] != "trapezoidal" or solver["uic"] is not False:
            raise ValueError("unsupported solver policy")
        for quantity in ("voltage", "current"):
            for key in ("absolute", "relative"):
                value = comparison[quantity][key]
                if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                    raise ValueError("comparison budgets must be finite and nonnegative")
    except (KeyError, TypeError, ZeroDivisionError) as error:
        raise ValueError("invalid block numerical policy") from error

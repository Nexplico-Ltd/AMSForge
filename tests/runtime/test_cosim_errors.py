# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.

from fractions import Fraction

import pytest

from amsforge.runtime.cosim import CosimCoordinator
from amsforge.runtime.cosim_contracts import (
    A2DBinding, A2DNotification, AnalogArrival, CosimError, D2ABinding,
)
from amsforge.runtime.physical_time import CosimConfig
from cosim_helpers import FeedbackAnalogAdapter, ScriptedAnalogAdapter, event_module


SOURCE = (
    "module m; integer clk,q,out,z; "
    "initial begin out=0; #1 out=1; end "
    "always @(posedge clk) q=1; endmodule"
)


def make(adapter, *, iterations=10, events=100, horizon=Fraction(2), source=SOURCE, d2a=True):
    module = event_module(source)
    return CosimCoordinator(
        module, adapter,
        CosimConfig(Fraction(1), horizon, max_same_time_iterations=iterations,
                    max_events_per_time=events),
        a2d=(A2DBinding("sense", "clk", "clock"),),
        d2a=((D2ABinding("drive", "out", "drive", ((0, 0.0), (1, 1.8))),) if d2a else ()),
    )


class OscillatingAdapter(FeedbackAnalogAdapter):
    def __init__(self):
        super().__init__(1.8, "sense")
        self.level = 0

    def reevaluate(self, time):
        self.level = 1 - self.level
        return AnalogArrival(time, (A2DNotification("sense", self.level),))


def test_zero_time_oscillation_stops_before_next_cycle():
    coordinator = make(OscillatingAdapter(), iterations=3)
    with pytest.raises(CosimError, match="iteration limit") as caught:
        coordinator.run()
    assert caught.value.time == Fraction(0)
    assert caught.value.iteration == 3
    assert caught.value.bridge_ids == ("sense", "drive")
    drains = [record for record in coordinator.trace_bytes().splitlines()
              if b'"operation":"des-drain"' in record]
    assert len(drains) == 3


def test_unchanged_same_time_arrival_is_rejected_without_repeated_drain():
    class RepeatingAdapter(ScriptedAnalogAdapter):
        def advance(self, limit):
            self.limits.append(limit)
            return AnalogArrival(Fraction(0), (A2DNotification("sense", 0),))

    adapter = RepeatingAdapter()
    coordinator = make(adapter, iterations=2)
    with pytest.raises(CosimError, match="without an A2D change") as caught:
        coordinator.run()
    assert caught.value.time == Fraction(0)
    assert adapter.limits == [Fraction(1)]
    drains = [record for record in coordinator.trace_bytes().splitlines()
              if b'"operation":"des-drain"' in record]
    assert len(drains) == 1


@pytest.mark.parametrize("mode", ["past", "overshoot", "float", "early", "unknown", "duplicate", "nonbinary", "missing", "raise", "reevaluate-time"])
def test_adapter_protocol_failures_are_terminal_and_keep_trace(mode):
    class InvalidAdapter(ScriptedAnalogAdapter):
        def initialize(self, a2d, d2a):
            self.calls.append(("initialize", Fraction(0)))
            if mode == "missing":
                return AnalogArrival(Fraction(0), ())
            if mode == "float":
                return AnalogArrival(0.0, (A2DNotification("sense", 0),))
            if mode == "duplicate":
                return AnalogArrival(Fraction(0), (A2DNotification("sense", 0), A2DNotification("sense", 1)))
            return AnalogArrival(Fraction(0), (A2DNotification("sense", 0),))

        def advance(self, limit):
            self.limits.append(limit)
            if mode == "raise":
                raise RuntimeError("adapter failed")
            if mode == "past":
                return AnalogArrival(Fraction(-1), ())
            if mode == "overshoot":
                return AnalogArrival(limit + 1, ())
            if mode == "early":
                return AnalogArrival(limit / 2, ())
            if mode == "unknown":
                return AnalogArrival(limit / 2, (A2DNotification("unknown", 1),))
            if mode == "nonbinary":
                return AnalogArrival(limit / 2, (A2DNotification("sense", 2),))
            return super().advance(limit)

        def reevaluate(self, time):
            if mode == "reevaluate-time":
                return AnalogArrival(time + 1, ())
            return super().reevaluate(time)

    coordinator = make(InvalidAdapter())
    with pytest.raises(CosimError):
        coordinator.run()
    before = coordinator.trace_bytes()
    with pytest.raises(CosimError, match="single-use"):
        coordinator.run()
    assert coordinator.trace_bytes() == before
    with pytest.raises(Exception, match="terminal"):
        coordinator.session.drain_at(coordinator.session.current_time)
    if mode == "missing":
        before = coordinator.session.physical_trace_bytes()
        with pytest.raises(Exception, match="terminal"):
            coordinator.session.initialize_external("clk", 1, bridge_id="sense")
        assert coordinator.session.physical_trace_bytes() == before


def test_des_count_is_not_reset_by_feedback_iterations():
    coordinator = make(FeedbackAnalogAdapter(1.8, "sense"), events=1)
    with pytest.raises(CosimError) as caught:
        coordinator.run()
    assert "dispatch limit exceeded" in str(caught.value)
    assert caught.value.__cause__ is not None


def test_unmapped_or_uninitialized_d2a_fails_with_bridge_identity():
    module = event_module(
        "module m; integer clk,q,out,z; initial z=0; always @(posedge clk) q=1; endmodule"
    )
    coordinator = CosimCoordinator(
        module, ScriptedAnalogAdapter(), CosimConfig(Fraction(1), Fraction(2)),
        a2d=(A2DBinding("sense", "clk", "clock"),),
        d2a=(D2ABinding("drive", "out", "drive", ((0, 0.0),)),),
    )
    with pytest.raises(CosimError, match="uninitialized") as caught:
        coordinator.run()
    assert caught.value.bridge_ids == ("drive",)


def test_unmapped_d2a_value_fails_with_bridge_identity():
    module = event_module(
        "module m; integer clk,q,out,z; initial out=2; always @(posedge clk) q=1; endmodule"
    )
    coordinator = CosimCoordinator(
        module, ScriptedAnalogAdapter(), CosimConfig(Fraction(1), Fraction(2)),
        a2d=(A2DBinding("sense", "clk", "clock"),),
        d2a=(D2ABinding("drive", "out", "drive", ((0, 0.0),)),),
    )
    with pytest.raises(CosimError, match="no mapping") as caught:
        coordinator.run()
    assert caught.value.bridge_ids == ("drive",)


def test_late_unknown_bridge_retains_completed_trace():
    class LateBadAdapter(ScriptedAnalogAdapter):
        def advance(self, limit):
            if len(self.limits) == 0:
                self.limits.append(limit)
                return AnalogArrival(Fraction(1), (A2DNotification("unknown", 1),))
            return super().advance(limit)

    coordinator = make(LateBadAdapter())
    with pytest.raises(CosimError, match="unknown A2D"):
        coordinator.run()
    frozen = coordinator.trace_bytes()
    with pytest.raises(CosimError, match="single-use"):
        coordinator.run()
    assert coordinator.trace_bytes() == frozen

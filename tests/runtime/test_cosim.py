# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.

from fractions import Fraction
import json

from amsforge.runtime.cosim import CosimCoordinator
from amsforge.runtime.cosim_contracts import (
    A2DBinding, A2DNotification, D2ABinding, AnalogArrival,
)
from amsforge.runtime.physical_time import CosimConfig
from cosim_helpers import (
    FeedbackAnalogAdapter, ScriptedAnalogAdapter, event_module,
)


def setup_runtime(adapter_type=ScriptedAnalogAdapter, source=None, crossing_time=None):
    module = event_module(source or (
        "module m; integer clk, q, out, observed; "
        "initial begin observed=clk; out=0; end "
        "always @(posedge clk) q=1; endmodule"
    ))
    crossing_time = crossing_time or Fraction(17, 5_000_000_000)
    adapter = adapter_type((AnalogArrival(
        crossing_time, (A2DNotification("sense", 1),),
    ),))
    config = CosimConfig(Fraction(1, 1_000_000_000), Fraction(5, 1_000_000_000))
    coordinator = CosimCoordinator(
        module, adapter, config,
        a2d=(A2DBinding("sense", "clk", "clock"),),
        d2a=(D2ABinding("drive", "out", "drive", ((0, 0.0), (1, 1.8))),),
    )
    return coordinator, adapter


def test_crossing_before_horizon_runs_event_and_final_d2a():
    coordinator, adapter = setup_runtime()
    result = coordinator.run()

    state = dict(result.state)
    assert state["observed"] == 0
    assert state["q"] == 1
    assert adapter.limits == [Fraction(5, 1_000_000_000), Fraction(5, 1_000_000_000)]
    assert adapter.updates[0][0] == Fraction(0)
    assert [(item.bridge_id, item.channel, item.value) for item in adapter.updates[0][1]] == [
        ("drive", "drive", 0.0),
    ]
    assert result.final_time == Fraction(5, 1_000_000_000)
    assert json.loads(result.synchronization_ndjson.splitlines()[0])["operation"] == "analog-initialize"


def test_time_zero_a2d_baseline_precedes_initial_process():
    coordinator, _ = setup_runtime(source=(
        "module m; integer clk, out, observed, q; "
        "initial begin observed=clk; out=0; end "
        "always @(posedge clk) q=1; endmodule"
    ))
    result = coordinator.run()
    assert dict(result.state)["observed"] == 0
    q_records = [json.loads(line) for line in result.assignments_ndjson.splitlines()
                 if json.loads(line)["target"] == "q"]
    assert [item["time"] for item in q_records] == [
        {"numerator": 17, "denominator": 5_000_000_000},
    ]


def test_coordinator_is_single_use_and_repeat_runs_are_deterministic():
    first, _ = setup_runtime()
    second, _ = setup_runtime()
    result_a = first.run()
    result_b = second.run()
    assert result_a == result_b
    try:
        first.run()
    except ValueError as error:
        assert "single-use" in str(error)
    else:
        raise AssertionError("coordinator ran twice")


def test_event_before_crossing():
    source = (
        "module m; integer clk, q, out, z; initial begin out=0; #2 z=1; end "
        "always @(posedge clk) q=1; endmodule"
    )
    coordinator, adapter = setup_runtime(source=source)
    coordinator.run()
    assert adapter.limits == [
        Fraction(2, 1_000_000_000), Fraction(5, 1_000_000_000),
        Fraction(5, 1_000_000_000),
    ]


def test_simultaneous_boundary_orders_a2d_before_des_and_inclusive_event():
    source = (
        "module m; integer clk, q, out, z; initial begin out=0; #5 z=1; end "
        "always @(posedge clk) q=1; endmodule"
    )
    coordinator, _ = setup_runtime(source=source, crossing_time=Fraction(5, 1_000_000_000))
    coordinator.run()
    records = [json.loads(line) for line in coordinator.trace_bytes().splitlines()]
    operations = [record["operation"] for record in records
                  if record.get("time") == {"numerator": 1, "denominator": 200_000_000}]
    assert operations == ["analog-arrival", "a2d-commit", "des-drain", "analog-reevaluate"]


def test_crossing_before_scheduled_event():
    source = (
        "module m; integer clk, q, out, z; initial begin out=0; #5 z=1; end "
        "always @(posedge clk) q=1; endmodule"
    )
    coordinator, adapter = setup_runtime(source=source)
    coordinator.run()
    assert adapter.limits[0] == Fraction(5, 1_000_000_000)
    assert adapter.limits[1] == Fraction(5, 1_000_000_000)


def test_feedback_runs_next_same_time_iteration():
    module = event_module(
        "module m; integer clk, q, out; initial begin out=0; #1 out=1; end "
        "always @(posedge clk) q=1; endmodule"
    )
    adapter = FeedbackAnalogAdapter(1.8, "sense")
    config = CosimConfig(Fraction(1), Fraction(2))
    coordinator = CosimCoordinator(
        module, adapter, config,
        a2d=(A2DBinding("sense", "clk", "clock"),),
        d2a=(D2ABinding("drive", "out", "drive", ((0, 0.0), (1, 1.8))),),
    )
    result = coordinator.run()
    assert dict(result.state)["q"] == 1
    records = [json.loads(line) for line in result.synchronization_ndjson.splitlines()]
    at_one = [record for record in records if record["time"] == {"numerator": 1, "denominator": 1}]
    assert [record["iteration"] for record in at_one if record["operation"] == "des-drain"] == [0, 1]
    assert [json.loads(line)["delta"] for line in result.events_ndjson.splitlines()
            if json.loads(line)["event_id"] == module.event_processes[1].id] == [1]


def test_a2d_notification_batch_shares_delta_context():
    class BatchAdapter(ScriptedAnalogAdapter):
        def initialize(self, a2d, d2a):
            return AnalogArrival(Fraction(0), (
                A2DNotification("a-bridge", 0), A2DNotification("b-bridge", 0),
            ))

        def advance(self, limit):
            return AnalogArrival(limit)

        def reevaluate(self, time):
            return AnalogArrival(time, (
                A2DNotification("a-bridge", 1), A2DNotification("b-bridge", 1),
            ))

    module = event_module(
        "module m; integer a,b,q,y; "
        "always @(posedge a) q<=1; always @(posedge b) y=q; endmodule"
    )
    coordinator = CosimCoordinator(
        module, BatchAdapter(), CosimConfig(Fraction(1), Fraction(0)),
        a2d=(A2DBinding("a-bridge", "a", "a"), A2DBinding("b-bridge", "b", "b")),
        d2a=(),
    )

    try:
        coordinator.run()
    except ValueError as error:
        assert "uninitialized value q" in str(error)
    else:
        raise AssertionError("same-batch active process observed an NBA commit")

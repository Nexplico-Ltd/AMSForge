# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from dataclasses import replace
from itertools import count

import pytest

from amsforge.frontend.semantic import Domain, ValueType
from amsforge.frontend.source import SourcePosition, SourceSpan
from amsforge.ir.model import (
    IRBlockingAssignment,
    IRDeclaration,
    IREventProcess,
    IRExpr,
    IRModule,
)
from amsforge.ir.validate import IRValidationError
from amsforge.runtime import execute_event_ir


SPAN = SourceSpan("events.vams", SourcePosition(0, 1, 1), SourcePosition(1, 1, 2))
_ids = count()


def literal(value):
    return IRExpr(f"e{next(_ids)}", "literal", ValueType.INTEGER, SPAN, literal_value=value)


def reference(name):
    return IRExpr(f"r-{next(_ids)}", "reference", ValueType.INTEGER, SPAN, symbol=name)


def assignment(node_id, value, target="x"):
    return IRBlockingAssignment(node_id, reference(target), value, SPAN)


def process(node_id, *statements):
    return IREventProcess(node_id, "initial", tuple(statements), SPAN)


def module(processes, *names):
    declarations = tuple(
        IRDeclaration(f"d-{name}", name, "variable", ValueType.INTEGER, Domain.NONE, SPAN)
        for name in names
    )
    return IRModule("1.2", "events", (), declarations, (), SPAN, tuple(processes))


def test_executes_blocking_statements_immediately_and_records_each_assignment():
    add = IRExpr(f"sum-{next(_ids)}", "binary", ValueType.INTEGER, SPAN,
                 (reference("x"), literal(2)), operator="+")
    run = execute_event_ir(module([process("p0", assignment("s0", literal(1)), assignment("s1", add))], "x"))

    assert json.loads(run.state_json)["declarations"][0]["value"] == 3
    assert [json.loads(line)["process_id"] for line in run.assignments_ndjson.splitlines()] == ["p0", "p0"]
    assert [json.loads(line)["event_id"] for line in run.events_ndjson.splitlines()] == ["p0"]
    assert [json.loads(line)["value"] for line in run.assignments_ndjson.splitlines()] == [1, 3]
    assert all(json.loads(line)["tick"] == json.loads(line)["delta"] == 0
               for line in run.assignments_ndjson.splitlines())


def test_dispatch_and_assignment_records_preserve_process_source_order():
    mod = module([process("p0", assignment("s0", literal(4))),
                  process("p1", assignment("s1", literal(7), "y"))], "x", "y")
    run = execute_event_ir(mod)

    assert [json.loads(line)["event_id"] for line in run.events_ndjson.splitlines()] == ["p0", "p1"]
    assert [json.loads(line)["process_id"] for line in run.assignments_ndjson.splitlines()] == ["p0", "p1"]


def test_untouched_variable_is_uninitialized_and_null():
    run = execute_event_ir(module([process("p0", assignment("s0", literal(4)))], "x", "y"))

    y = json.loads(run.state_json)["declarations"][1]
    assert y["initialized"] is False
    assert y["value"] is None


@pytest.mark.parametrize("malformation", ["duplicate-process-id", "empty-process-list"])
def test_invalid_ir_is_rejected_before_execution(malformation):
    valid = module([process("p0", assignment("s0", literal(1)))], "x")
    if malformation == "duplicate-process-id":
        invalid = replace(valid, event_processes=(valid.event_processes[0], valid.event_processes[0]))
    else:
        invalid = replace(valid, event_processes=())

    with pytest.raises(IRValidationError):
        execute_event_ir(invalid)


def test_event_executor_rejects_analog_ir():
    from amsforge.frontend.analyzer import analyze_text
    from amsforge.ir import build_analog_ir

    analog_ir = build_analog_ir(analyze_text(
        "module m; electrical a; analog begin V(a) <+ 1; end endmodule", "analog.vams"))
    with pytest.raises(IRValidationError, match="event") as error:
        execute_event_ir(analog_ir)
    assert error.value.span == analog_ir.analog_processes[0].span


def test_scheduler_limit_is_source_located_at_undispatched_process():
    from amsforge.runtime.event_values import EventExecutionError

    mod = module([process("p0", assignment("s0", literal(1))),
                  process("p1", assignment("s1", literal(2), "y"))], "x", "y")
    second_span = SourceSpan("events.vams", SourcePosition(20, 2, 3), SourcePosition(30, 2, 13))
    second = replace(mod.event_processes[1], span=second_span)
    mod = replace(mod, event_processes=(mod.event_processes[0], second))
    with pytest.raises(EventExecutionError, match="dispatch limit exceeded") as error:
        execute_event_ir(mod, max_events_per_tick=1)
    assert error.value.span == second_span


def test_assignment_record_fields_and_scheduler_trace_bytes():
    from amsforge.runtime.scheduler import EventScheduler

    mod = module([process("p0", assignment("s0", literal(4))),
                  process("p1", assignment("s1", literal(7), "y"))], "x", "y")
    run = execute_event_ir(mod)
    assert all(set(json.loads(line)) == {
        "tick", "delta", "process_id", "statement_id", "target", "value"
    } for line in run.assignments_ndjson.splitlines())
    scheduler = EventScheduler()
    for item in mod.event_processes:
        scheduler.schedule(item.id, 0, "active")
    while scheduler.pop_next() is not None:
        pass
    assert run.events_ndjson == scheduler.trace_bytes()

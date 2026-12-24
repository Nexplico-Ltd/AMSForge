# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import FrozenInstanceError, replace

import pytest

from amsforge.backends.ngspice.lower import BackendLoweringError, lower_ngspice, prepare_backend
from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_analog_ir, build_event_ir


def test_names_are_stable_and_do_not_copy_source_identifiers():
    ir = build_analog_ir(analyze_text(
        "module m; electrical af_d0,a; endmodule", "m.vams"))
    context = prepare_backend(ir)
    assert context.names == {"af_d0": "af_d0", "a": "af_d1"}
    assert prepare_backend(ir) == context


def test_invalid_ir_fails_before_lowering_with_source_span():
    ir = build_analog_ir(analyze_text("module m; electrical a; endmodule", "m.vams"))
    bad = replace(ir, ports=("missing",))
    with pytest.raises(BackendLoweringError) as error:
        prepare_backend(bad)
    assert error.value.span == ir.span


def test_backend_context_and_names_are_immutable():
    ir = build_analog_ir(analyze_text(
        "module m; electrical a; endmodule", "m.vams"))
    context = prepare_backend(ir)
    with pytest.raises(TypeError):
        context.names["a"] = "changed"
    with pytest.raises(FrozenInstanceError):
        context.module = ir


def test_ngspice_rejects_event_ir_at_direct_lowering_boundary():
    ir = build_event_ir(analyze_text(
        "module m; integer x; initial x = 1; endmodule", "event.vams"))
    with pytest.raises(BackendLoweringError, match="event") as error:
        lower_ngspice(ir)
    assert error.value.span == ir.event_processes[0].span

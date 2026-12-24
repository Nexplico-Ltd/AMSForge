# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.

import pytest

from amsforge.runtime.cosim_contracts import (
    A2DBinding, D2ABinding, snapshot_bindings, validate_bindings,
)
from amsforge.runtime.event_values import EventExecutionError
from cosim_helpers import event_module


def test_binding_validation_accepts_binary_input_and_numeric_output():
    module = event_module(
        "module m; integer clk, trigger, drive, z; initial z=0; "
        "always @(posedge trigger) drive=1; endmodule"
    )
    validate_bindings(
        module,
        (A2DBinding("sense", "clk", "analog_clk"),),
        (D2ABinding("drive_out", "drive", "analog_drive", ((0, 0.0), (1, 1.8))),),
    )


@pytest.mark.parametrize(
    ("a2d", "d2a", "message"),
    [
        ((A2DBinding("same", "clk", "a"),), (D2ABinding("same", "drive", "b", ((0, 0),)),), "duplicate bridge id"),
        ((A2DBinding("a", "clk", "x"), A2DBinding("b", "clk", "y")), (), "duplicate A2D target"),
        ((), (D2ABinding("a", "drive", "x", ((0, 0),)), D2ABinding("b", "drive", "x", ((0, 1),))), "duplicate D2A channel"),
        ((A2DBinding("a", "missing", "x"),), (), "mutable integer"),
        ((), (D2ABinding("a", "missing", "x", ((0, 0),)),), "mutable numeric"),
        ((), (D2ABinding("a", "drive", "x", ((True, 0),)),), "finite numeric"),
        ((), (D2ABinding("a", "drive", "x", ((0, 0), (0.0, 1))),), "duplicate mapping key"),
    ],
)
def test_binding_validation_rejects_duplicate_or_invalid_bindings(a2d, d2a, message):
    module = event_module(
        "module m; integer clk, trigger, drive, z; initial z=0; "
        "always @(posedge trigger) drive=1; endmodule"
    )
    with pytest.raises(EventExecutionError, match=message):
        validate_bindings(module, a2d, d2a)


def test_a2d_target_with_nested_source_writer_is_rejected():
    module = event_module(
        "module m; integer clk, trigger, drive, z; initial z=0; "
        "always @(posedge trigger) begin if (drive) clk=1; drive=1; end endmodule"
    )
    with pytest.raises(EventExecutionError, match="source-process writer"):
        validate_bindings(module, (A2DBinding("sense", "clk", "input"),), ())


def test_binding_copies_mutable_value_map():
    rows = [[0, 0.0], [1, 1.8]]
    binding = D2ABinding("drive_out", "drive", "out", rows)
    rows[0][1] = 99.0
    rows.append([2, 2.0])
    assert binding.value_map == ((0, 0.0), (1, 1.8))


def test_binding_sequences_are_snapshotted():
    a2d = [A2DBinding("sense", "clk", "in")]
    d2a = [D2ABinding("out", "drive", "out", [[0, 0.0]])]
    frozen_a2d, frozen_d2a = snapshot_bindings(a2d, d2a)
    a2d.append(A2DBinding("later", "clk", "other"))
    d2a.append(D2ABinding("later", "drive", "later", ((1, 1.8),)))

    assert frozen_a2d == (A2DBinding("sense", "clk", "in"),)
    assert len(frozen_d2a) == 1
    assert frozen_d2a[0].value_map == ((0, 0.0),)


def test_empty_binding_domains_are_valid_individually():
    module = event_module("module m; integer clk, trigger, drive, z; initial z=0; always @(posedge trigger) drive=1; endmodule")
    validate_bindings(module, (), ())


def test_parameter_and_real_values_cannot_be_a2d_targets():
    module = event_module(
        "module m; integer trigger, drive, z; real analog; parameter integer P=1; "
        "initial z=0; always @(posedge trigger) drive=1; endmodule"
    )
    for target in ("P", "analog"):
        with pytest.raises(EventExecutionError, match="mutable integer"):
            validate_bindings(module, (A2DBinding("sense", target, "input"),), ())


def test_parameter_cannot_be_a_d2a_source():
    module = event_module(
        "module m; integer trigger, drive, z; parameter integer P=1; "
        "initial z=0; always @(posedge trigger) drive=1; endmodule"
    )
    with pytest.raises(EventExecutionError, match="mutable numeric"):
        validate_bindings(module, (), (D2ABinding("output", "P", "out", ((1, 1.0),)),))

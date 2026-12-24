# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from fractions import Fraction
from amsforge.runtime.cosim import CosimCoordinator
from amsforge.runtime.cosim_contracts import A2DBinding, A2DNotification, D2ABinding, AnalogArrival
from amsforge.runtime.physical_time import CosimConfig
from cosim_helpers import event_module, ScriptedAnalogAdapter
import pytest


def test_bridge_observer_reports_only_actual_transfer_boundaries():
    module = event_module('module m; integer clk,q,out; initial begin out=0; #1 out<=1; end always @(posedge clk) q=1; endmodule')
    transfers = []
    config = CosimConfig(Fraction(1), Fraction(2))
    results = []
    for observer in (None, transfers.append):
        adapter = ScriptedAnalogAdapter((AnalogArrival(Fraction(1), (A2DNotification('sense', 1),)),))
        coordinator = CosimCoordinator(module, adapter, config,
            a2d=(A2DBinding('sense', 'clk', 'clock'),),
            d2a=(D2ABinding('drive', 'out', 'drive', ((0,0.0),(1,1.8))),),
            on_bridge_transfer=observer)
        results.append(coordinator.run())
    assert results[0] == results[1]
    assert [(t.bridge_id,t.direction,t.time,t.value) for t in transfers] == [
        ('sense','a2d',Fraction(0),0), ('drive','d2a',Fraction(0),0.0),
        ('sense','a2d',Fraction(1),1), ('drive','d2a',Fraction(1),1.8)]
    assert [t.sequence for t in transfers] == [0,1,2,3]


def test_failed_drive_does_not_emit_a_transfer(tmp_path):
    from tests.ir.test_project_ir import build
    from tests.runtime.test_computed_delays import variable
    class FailedAdapter(ScriptedAnalogAdapter):
        def apply_updates(self, time, updates):
            raise OSError('drive failed')
    transfers = []
    module = build(tmp_path, 'module top; integer out; initial out=0; endmodule')
    coordinator = CosimCoordinator(module, FailedAdapter(), CosimConfig(Fraction(1), Fraction(1)),
        a2d=(), d2a=(D2ABinding('drive',variable(module,'out'),'drive',((0,0.0),(1,1.8))),),
        on_bridge_transfer=transfers.append)
    with pytest.raises(Exception, match='drive failed'):
        coordinator.run()
    assert transfers == []


def test_sampled_real_transfers_preserve_held_values_and_traces(tmp_path):
    from tests.ir.test_project_ir import build
    from tests.runtime.test_computed_delays import variable
    from tests.runtime.test_sampled_voltage import SamplingAdapter
    from amsforge.runtime.sampled_voltage import SampledRealBinding
    module = build(tmp_path, 'module top; real sample,a,b; integer clk; initial begin a=sample; #2 b=sample; end endmodule')
    commits, transfers, results = [], [], []
    for observed in (False, True):
        coordinator = CosimCoordinator(module, SamplingAdapter(), CosimConfig(Fraction(1),Fraction(3)),
            a2d=(A2DBinding('clock',variable(module,'clk'),'clock-node'),), d2a=(),
            sampled_real=(SampledRealBinding('control',variable(module,'sample'),'control-node'),),
            on_commit=commits.append if observed else None,
            on_bridge_transfer=transfers.append if observed else None)
        results.append(coordinator.run())
    assert results[0] == results[1]
    samples = [c for c in commits if c.statement_id == 'sampled-real']
    assert [(c.time,c.value,c.phase,c.delta) for c in samples] == [
        (Fraction(0),0.5,None,None), (Fraction(2),0.8,None,None), (Fraction(3),1.1,None,None)]
    assert [t.value for t in transfers if t.direction == 'sampled_real'] == [0.5,0.8,1.1]

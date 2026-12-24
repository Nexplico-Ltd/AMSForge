# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from fractions import Fraction
import pytest
from amsforge.runtime.cosim import CosimCoordinator
from amsforge.runtime.cosim_contracts import A2DBinding, D2ABinding, CosimError
from amsforge.runtime.physical_time import CosimConfig
from cosim_helpers import event_module, ScriptedAnalogAdapter


def test_capture_only_stops_do_not_commit_sampled_real_bridges(tmp_path):
    from tests.runtime.test_sampled_voltage import setup,SamplingAdapter
    adapter=SamplingAdapter()
    _,baseline=setup(tmp_path,adapter)
    observed=[]
    coordinator=CosimCoordinator(baseline.module,adapter,baseline.config,
        a2d=baseline.a2d,d2a=baseline.d2a,sampled_real=baseline.sampled_real,
        requested_observation_times=iter((Fraction(1),)),on_requested_observation=observed.append)
    coordinator.run()
    assert observed==[Fraction(1)]
    assert adapter.sample_times==[Fraction(0),Fraction(2),Fraction(3)]


def test_requested_sample_follows_nba_and_d2a_settling():
    module = event_module('module m; integer clk,q,out; initial begin out=0; out<=1; #1 out<=0; end always @(posedge clk) q=1; endmodule')
    adapter = ScriptedAnalogAdapter()
    records = []
    def observe(time):
        records.append((time, coordinator.session.state['out'], adapter.updates[-1][1][0].value))
    coordinator = CosimCoordinator(module, adapter, CosimConfig(Fraction(1), Fraction(2)),
        a2d=(A2DBinding('sense','clk','clock'),),
        d2a=(D2ABinding('drive','out','drive',((0,0.0),(1,1.8))),),
        requested_observation_times=iter((Fraction(0),Fraction(1,2),Fraction(1),Fraction(2))),
        on_requested_observation=observe)
    coordinator.run()
    assert records == [(Fraction(0),1,1.8),(Fraction(1,2),1,1.8),(Fraction(1),0,0.0),(Fraction(2),0,0.0)]
    assert adapter.limits == [Fraction(1,2),Fraction(1),Fraction(2)]


def test_requested_grid_is_consumed_with_one_time_lookahead():
    from tests.runtime.test_cosim import setup_runtime
    baseline, _ = setup_runtime()
    requests = []
    def times():
        for time in (Fraction(0),Fraction(1,10**9),Fraction(5,10**9)):
            requests.append(time)
            yield time
    observed = []
    coordinator = CosimCoordinator(baseline.module, ScriptedAnalogAdapter(), baseline.config,
        a2d=baseline.a2d, d2a=baseline.d2a,
        requested_observation_times=times(), on_requested_observation=observed.append)
    assert requests == [Fraction(0)]
    coordinator.run()
    assert observed == [Fraction(0),Fraction(1,10**9),Fraction(5,10**9)]


def test_legacy_and_post_settle_callbacks_keep_their_own_timing():
    module = event_module('module m; integer clk,q,out; initial begin out=0; out<=1; #1 out<=0; end always @(posedge clk) q=1; endmodule')
    legacy, requested = [], []
    coordinator = CosimCoordinator(module, ScriptedAnalogAdapter(), CosimConfig(Fraction(1),Fraction(2)),
        a2d=(A2DBinding('sense','clk','clock'),), d2a=(),
        observation_times=(Fraction(0),Fraction(1)),
        on_observation=lambda time:legacy.append((time,coordinator.session.state['out'])),
        requested_observation_times=iter((Fraction(0),Fraction(1))),
        on_requested_observation=lambda time:requested.append((time,coordinator.session.state['out'])))
    coordinator.run()
    assert legacy == [(Fraction(0),None),(Fraction(1),1)]
    assert requested == [(Fraction(0),1),(Fraction(1),0)]


@pytest.mark.parametrize('times', [(Fraction(-1),), (Fraction(0),Fraction(0)), (Fraction(3),), (0.5,), (None,)])
def test_invalid_requested_times_fail_without_success(times):
    module = event_module('module m; integer clk,out,q; initial out=0; always @(posedge clk) q=1; endmodule')
    with pytest.raises(CosimError):
        coordinator = CosimCoordinator(module, ScriptedAnalogAdapter(), CosimConfig(Fraction(1),Fraction(2)),
            a2d=(A2DBinding('sense','clk','clock'),), d2a=(),
            requested_observation_times=iter(times), on_requested_observation=lambda time:None)
        coordinator.run()

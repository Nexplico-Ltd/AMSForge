# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Replay reference adapter transactions through the Python-free coordinator."""
from dataclasses import asdict,replace
from fractions import Fraction as F
import importlib
import inspect
import json
import os
from pathlib import Path
import struct
import subprocess
import pytest
from tests.backend.test_native_cosim_abi import pinned_native_environment
from amsforge.prepared_mixed.payload import pack

CASES=[('test_cross_cosim',n) for n in (
    'test_cross_only_arrival_and_inclusive_horizon_drain',
    'test_identical_callback_replay_during_reevaluation_is_consumed_once',
    'test_duplicate_batch_is_rejected_before_assignment',
    'test_cross_d2a_uses_final_body_value',
    'test_source_order_and_existing_active_work_precede_nba',
    'test_same_time_source_cross_loop_has_bounded_source_diagnostic',
    'test_sampled_real_snapshot_is_committed_before_cross_body',
)]+[('test_sampled_voltage','test_sample_before_des_and_hold_across_reevaluation')]


def arrival(a):
    return dict(time=pack(a.time),notifications=[[n.bridge_id,n.value] for n in a.notifications],cross_notifications=[[n.monitor_id,n.direction,format(n.observation_id,'x')] for n in a.cross_notifications])


class Tape:
    def __init__(self,adapter):self.adapter=adapter;self.rows=[]
    def __getattr__(self,name):return getattr(self.adapter,name)
    def initialize(self,a2d,d2a):
        a=self.adapter.initialize(a2d,d2a);self.rows.append(dict(operation='initialize',result=arrival(a)));return a
    def advance(self,limit):
        a=self.adapter.advance(limit);self.rows.append(dict(operation='advance',time=pack(limit),result=arrival(a)));return a
    def reevaluate(self,time):
        a=self.adapter.reevaluate(time);self.rows.append(dict(operation='reevaluate',time=pack(time),result=arrival(a)));return a
    def apply_updates(self,time,updates):
        self.adapter.apply_updates(time,updates);self.rows.append(dict(operation='apply',time=pack(time),updates=pack(updates)))
    def sample_at(self,time):
        samples=self.adapter.sample_at(time);self.rows.append(dict(operation='sample',time=pack(time),result=[[s.bridge_id,struct.pack('>d',float(s.value)).hex()] for s in samples]));return samples


@pytest.mark.parametrize('module_name,name,variant',[(m,n,None) for m,n in CASES]+[('test_cross_cosim','test_replayed_or_stale_observation_identity_cannot_invent_work',v) for v in ((1,1),(1,-1),(2,1),(3,1))]+[('test_sampled_voltage','test_invalid_sample_batches_fail_before_dispatch',v) for v in ('missing','unknown','duplicate','nan','inf')])
def test_existing_cross_and_sampling_semantics_match_native(pinned_native_environment,monkeypatch,tmp_path,module_name,name,variant):
    from amsforge.runtime.rust_core.physical_lower import lower_physical
    module=importlib.import_module('tests.runtime.'+module_name);original=module.CosimCoordinator
    root=Path(__file__).resolve().parents[2]
    class Selected(original):
        def __init__(self,m,adapter,config,**kwargs):
            self.tape=Tape(adapter);self.native_commits=[];self.native_transfers=[]
            super().__init__(m,self.tape,config,on_commit=lambda c:self.native_commits.append(pack(c)),on_bridge_transfer=lambda t:self.native_transfers.append(pack(t)),**kwargs)
        def run(self):
            failure=None
            try:return super().run()
            except Exception as e:
                failure=dict(message=str(e),time=pack(getattr(e,'time',None)),iteration=pack(getattr(e,'iteration',None)),bridge_ids=list(getattr(e,'bridge_ids',())),span=asdict(e.span) if getattr(e,'span',None) else None)
                raise
            finally:
                # Preserve the existing test's scientific return values and assertions.
                events,_=self.session.physical_trace_bytes()
                expected=dict(state=pack(dict(self.session.state)),commits=self.native_commits,transfers=self.native_transfers,captures=[],events=[{k:pack(F(**v)) if k in ('nominal_time','effective_time') else pack(v) for k,v in row.items()} for row in map(json.loads,events.splitlines())],sync=[{k:pack(F(**v)) if k=='time' else pack(v) for k,v in row.items()} for row in map(json.loads,self.trace_bytes().splitlines())],failed=failure is not None,error=failure)
                span=self.module.span
                bindings=dict(a2d=tuple(replace(b,span=b.span or span) for b in self.a2d),d2a=tuple(replace(b,span=b.span or span) for b in self.d2a),sampled_real=tuple(replace(b,span=b.span or span) for b in self.sampled_real),cross=self.cross,settle_d2a_before_a2d=self._settle_d2a_before_a2d)
                program=lower_physical(self.module,self.config,tuple(b.target for b in self.a2d+self.sampled_real))
                policy={**pack(self.config),**pack(bindings),'until_tick':format(int(self.config.until_seconds/self.config.tick_period_seconds),'x'),'required_capabilities':[]}
                scenario=tmp_path/'scenario.json';scenario.write_text(json.dumps(dict(program=json.loads(program.payload),spans=[asdict(s) for s in program.spans],policy=policy,bindings=pack(bindings),tape=self.tape.rows)))
                output=tmp_path/'native.json';result=subprocess.run(['cargo','test','--manifest-path',str(root/'native/cosim-worker/Cargo.toml'),'--locked','--offline','--test','cross','prepared_cross_tape','--','--exact','--ignored'],env=dict(os.environ,AMSFORGE_NATIVE_CROSS_SCENARIO=str(scenario),AMSFORGE_NATIVE_CROSS_CAPTURE=str(output)),capture_output=True,text=True,timeout=90)
                assert result.returncode==0,result.stdout+result.stderr
                (tmp_path/'reference.json').write_text(json.dumps(expected));assert json.loads(output.read_bytes())==expected
    monkeypatch.setattr(module,'CosimCoordinator',Selected)
    fn=getattr(module,name);kwargs={}
    if 'tmp_path' in inspect.signature(fn).parameters:kwargs['tmp_path']=tmp_path
    if isinstance(variant,tuple):kwargs['bad']=module.arrival(2,*variant)
    elif variant is not None:
        from amsforge.runtime.sampled_voltage import SampledRealValue as S
        kwargs['payload']={'missing':(),'unknown':(S('unknown',.1),),'duplicate':(S('control',.1),S('control',.2)),'nan':(S('control',float('nan')),),'inf':(S('control',float('inf')),)}[variant]
    fn(**kwargs)

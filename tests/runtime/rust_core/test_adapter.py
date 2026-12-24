# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
from dataclasses import asdict
import json
from types import SimpleNamespace
import pytest
from amsforge.runtime.event_values import EventExecutionError
from .test_lower import build
from .reference import capture_python
pytestmark=pytest.mark.rust_native


def test_adapter_replays_every_commit_in_order():
    from amsforge.runtime.rust_core.adapter import RustEventSession
    module=build('module m; integer x; initial begin x=0; x=0; x<=1; #1 x=2; end endmodule')
    events,assignments,commits=[],[],[]
    session=RustEventSession(module,event_sink=events,assignment_sink=assignments,on_commit=lambda c:commits.append(asdict(c)))
    assert session.initial_state()=={'x':None}
    session.run_through(1)
    expected=capture_python(module,(1,))
    assert (events,assignments,commits)==(expected['events'],expected['assignments'],expected['commits'])
    assert json.loads(session.state_json())['declarations'][0]['value']==2
    session.close()


def test_output_failure_precedes_later_runtime_error():
    from amsforge.runtime.rust_core.adapter import RustEventSession
    module=build('module m; integer x; initial begin x=2147483647; x=x+1; end endmodule')
    class Broken:
        def append(self,row):raise OSError('earlier output failure')
    session=RustEventSession(module,event_sink=[],assignment_sink=Broken())
    with pytest.raises(OSError,match='earlier output failure'): session.run_through(0)
    with pytest.raises(EventExecutionError,match='terminal'): session.run_through(1)
    with pytest.raises(EventExecutionError,match='terminal'): session.state_json()


def test_adapter_rejects_malformed_batch_terminally(monkeypatch):
    from amsforge.runtime.rust_core.adapter import RustEventSession
    from amsforge.runtime.rust_core.loader import RustEngineError
    from amsforge.runtime.rust_core.wire import encode_wire
    session=RustEventSession(build('module m; integer x; initial x=1; endmodule'),event_sink=[],assignment_sink=[])
    original=session._core
    class Corrupt:
        def advance(self,*a,**kw):return SimpleNamespace(payload=encode_wire([{'kind':'event','record':{'tick':-1}}]),status='empty',completed_dispatches=1)
        def close(self):original.close()
    session._core=Corrupt()
    with pytest.raises(RustEngineError):session.run_through(0)
    with pytest.raises(EventExecutionError,match='terminal'):session.run_through(1)


@pytest.mark.parametrize('seed',range(8))
def test_generated_differential_arithmetic_and_resume(seed):
    import random
    from amsforge.runtime.rust_core.adapter import RustEventSession
    rng=random.Random(seed)
    body=['x=1;']
    for _ in range(12):
        v=rng.randint(-20,20)
        body.append(f'if (x < {v}) x=x+1; else x=x-1;')
        body.append(f'y<=x+{rng.randint(-10,10)}; #0 x=x; #1 x=x;')
    module=build('module m; integer x,y; initial begin '+' '.join(body)+' end endmodule')
    events,assignments,commits=[],[],[]
    session=RustEventSession(module,event_sink=events,assignment_sink=assignments,on_commit=lambda c:commits.append(asdict(c)))
    for horizon in (0,2,6,20):session.run_through(horizon)
    expected=capture_python(module,(0,2,6,20))
    assert (events,assignments,commits)==(expected['events'],expected['assignments'],expected['commits']),seed


_SPLIT_PROGRAMS=(
    'module m; integer x; initial begin x=1; x=2; end endmodule',
    'module m; integer x,y; initial begin x=1; y<=x; #1 x=2; y<=x+1; end endmodule',
    'module m; integer x,y,z; initial z=0; initial #1 x=5; initial #1 y<=6; endmodule',
)


@pytest.mark.parametrize('source',_SPLIT_PROGRAMS)
@pytest.mark.parametrize('limits',[dict(max_records=1),dict(max_dispatches=1),dict(max_records=1,max_dispatches=1),dict(max_records=2)])
def test_adapter_resumes_across_forced_batch_splits(source,limits):
    from amsforge.runtime.rust_core.adapter import RustEventSession
    module=build(source)
    events,assignments,commits=[],[],[]
    session=RustEventSession(module,event_sink=events,assignment_sink=assignments,on_commit=lambda c:commits.append(asdict(c)))
    original=session._core
    calls=[]
    class Limited:
        def advance(self,until_tick,**kw):
            calls.append(until_tick)
            return original.advance(until_tick,**limits)
        def __getattr__(self,name):return getattr(original,name)
    session._core=Limited()
    session.run_through(2)
    expected=capture_python(module,(2,))
    assert (events,assignments,commits)==(expected['events'],expected['assignments'],expected['commits'])
    assert [c['sequence'] for c in commits]==list(range(len(commits)))
    assert len(calls)>1
    session.close()


def test_rejected_instruction_table_names_the_element_and_source_location(monkeypatch):
    import amsforge.runtime.rust_core.adapter as adapter
    from amsforge.runtime.rust_core.loader import RustEngineError
    from amsforge.runtime.rust_core.lower import LoweredProgram,lower_eligible
    module=build('module m; integer x; initial x=1; endmodule')
    lowered=lower_eligible(module)
    data=json.loads(lowered.payload)
    data['expressions'][0]['value_type']='bogus'
    corrupt=LoweredProgram(json.dumps(data,sort_keys=True,separators=(',',':')).encode(),lowered.spans)
    monkeypatch.setattr(adapter,'lower_eligible',lambda m:corrupt)
    with pytest.raises(RustEngineError,match=r'expression 0.*rust-test\.vams:1:\d+') as error:
        adapter.RustEventSession(module,event_sink=[],assignment_sink=[])
    assert 'instruction' in str(error.value)


def test_long_identifiers_do_not_overflow_default_batch_bounds():
    from amsforge.runtime.rust_core.adapter import RustEventSession
    name = 'x' + 'a' * 2999
    module = build(f'module m; integer {name}; initial begin ' + f'{name}=1;' * 400 + ' end endmodule')
    events, assignments = [], []
    session = RustEventSession(module, event_sink=events, assignment_sink=assignments)
    session.run_through(0)
    expected = capture_python(module, (0,))
    assert (events, assignments) == (expected['events'], expected['assignments'])
    session.close()


def test_one_oversized_watched_commit_is_delivered_without_a_header_size_cap():
    from amsforge.runtime.rust_core.adapter import RustEventSession
    name = 'x' + 'a' * 1048576
    module = build(f'module m; integer {name}; initial {name}=1; endmodule')
    events, assignments, commits = [], [], []
    session = RustEventSession(module, event_sink=events, assignment_sink=assignments,
                               on_commit=commits.append, commit_targets=[name])
    session.run_through(0)
    assert len(assignments) == len(commits) == 1
    assert assignments[0]['target'] == commits[0].target == name
    assert assignments[0]['value'] == commits[0].value == 1
    session.close()

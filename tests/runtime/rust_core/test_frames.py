# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Corrupted native batch frames must stop the session with a clear engine failure."""
import json
from types import SimpleNamespace
import pytest
from .test_lower import build
pytestmark=pytest.mark.rust_native

SOURCE='module m; integer x,y; initial begin x=1; y=2; x<=3; end endmodule'


def parts(payload):
    n=int.from_bytes(payload[:4],'little')
    header=json.loads(payload[4:4+n])
    events=payload[4+n:4+n+header['event_bytes']]
    assignments=payload[4+n+header['event_bytes']:]
    return header,events,assignments


def build_frame(header,events,assignments):
    raw=json.dumps(header,separators=(',',':')).encode()
    return len(raw).to_bytes(4,'little')+raw+events+assignments


def real_batch():
    from amsforge.runtime.rust_core.lower import lower_eligible
    from amsforge_rust_runtime import Core
    core=Core(lower_eligible(build(SOURCE)).payload)
    batch=core.advance(0)
    assert batch.status=='empty'
    return batch


def session_with(frames,commits=True):
    from amsforge.runtime.rust_core.adapter import RustEventSession
    session=RustEventSession(build(SOURCE),event_sink=[],assignment_sink=[],on_commit=(lambda c:None) if commits else None)
    original=session._core
    queue=list(frames)
    class Replay:
        def advance(self,*a,**kw):return queue.pop(0)
        def close(self):original.close()
    session._core=Replay()
    return session


def served(payload,status='empty',dispatches=None):
    header,_,_=parts(payload)
    return SimpleNamespace(payload=payload,status=status,completed_dispatches=header['completed_dispatches'] if dispatches is None else dispatches)


def mutated(edit,*,events=None,assignments=None):
    header,ev,asg=parts(real_batch().payload)
    edit(header)
    ev=ev if events is None else events
    asg=asg if assignments is None else assignments
    header['event_bytes'],header['assignment_bytes']=len(ev),len(asg)
    return build_frame(header,ev,asg)


def run(payload,status=None,commits=True):
    from amsforge.runtime.rust_core.loader import RustEngineError
    try:header=parts(payload)[0]
    except (ValueError,KeyError):header={'status':'empty','completed_dispatches':0}
    session=session_with([SimpleNamespace(payload=payload,status=status or header['status'],completed_dispatches=header.get('completed_dispatches',0) if type(header.get('completed_dispatches',0)) is int and header.get('completed_dispatches',0)>=0 else 0)],commits)
    with pytest.raises(RustEngineError) as error:session.run_through(0)
    with pytest.raises(Exception,match='terminal'):session.run_through(0)
    return str(error.value)


def test_a_genuine_frame_is_accepted():
    session=session_with([served(real_batch().payload)])
    session.run_through(0)


def test_truncated_and_garbage_frames_are_rejected():
    assert 'frame' in run(b'{')
    payload=real_batch().payload
    assert 'length' in run((10**6).to_bytes(4,'little')+payload[4:])
    assert 'header' in run((3).to_bytes(4,'little')+b'abc'+payload[4:])


@pytest.mark.parametrize('edit,needle',[
    (lambda h:h.pop('error'),'header'),
    (lambda h:h.update(extra=1),'header'),
    (lambda h:h.update(protocol=1),'header'),
    (lambda h:h.update(status='finished'),'status'),
    (lambda h:h.update(event_lines=h['event_lines']+1),'count'),
    (lambda h:h.update(commit_count=h['commit_count']+1),'differ'),
    (lambda h:h.update(completed_dispatches=-1),'counts'),
    (lambda h:h.update(completed_dispatches=5000),'status'),
    (lambda h:h.update(sequence_start='7'),'sequence'),
    (lambda h:h.update(sequence_start='01'),'commit sequence'),
    (lambda h:h.update(first_event=None,last_event=None),'coordinates'),
    (lambda h:h.update(last_event=h['first_event'] if h['event_lines']>1 else ['0','0',0,'9']),'order'),
    (lambda h:h.update(error={'category':'execution','message':'x','span_index':0}),'disagree'),
    (lambda h:h['commits'].pop(),'delivery'),
    (lambda h:h['commits'][0].__setitem__(0,'zzz'),'target'),
    (lambda h:h['commits'][0].__setitem__(4,'9'),'sequence'),
    (lambda h:h['commits'][0].__setitem__(7,'nobody'),'identity'),
    (lambda h:h['commits'][0].__setitem__(1,'z'),'value'),
    (lambda h:h['commits'][0].__setitem__(2,'99999999999'),'integer'),
    (lambda h:h['commits'][0].pop(),'tuple'),
])
def test_corrupted_headers_are_rejected(edit,needle):
    message=run(mutated(edit))
    assert needle in message,message


def test_trace_blobs_must_match_their_declared_line_counts():
    header,events,assignments=parts(real_batch().payload)
    assert 'count' in run(mutated(lambda h:None,events=events[:-1]))
    assert 'count' in run(mutated(lambda h:None,assignments=assignments+b'\n'))
    assert 'count' in run(mutated(lambda h:None,events=b'',assignments=assignments))


def test_replayed_frames_that_regress_the_event_order_are_rejected():
    from amsforge.runtime.rust_core.loader import RustEngineError
    payload=mutated(lambda h:h.update(status='batch'))
    session=session_with([served(payload,'batch'),served(payload,'batch')])
    with pytest.raises(RustEngineError,match='order|sequence'):session.run_through(0)


def test_an_oversized_batch_is_rejected():
    header,events,assignments=parts(real_batch().payload)
    assert 'bounds' in run(mutated(lambda h:h.update(event_lines=2000),events=b'\n'*2000))


def test_error_records_are_mapped_and_must_agree_with_the_status():
    from amsforge.runtime.rust_core.loader import RustEngineError
    from amsforge.runtime.event_values import EventExecutionError
    module=build(SOURCE)
    good=mutated(lambda h:h.update(status='error',error={'category':'execution','message':'boom','span_index':0}))
    session=session_with([served(good,'error')])
    with pytest.raises(EventExecutionError,match='boom'):session.run_through(0)
    engine=mutated(lambda h:h.update(status='error',error={'category':'engine','message':'native fault','span_index':0}))
    with pytest.raises(RustEngineError,match='native fault'):session_with([served(engine,'error')]).run_through(0)
    bad_span=mutated(lambda h:h.update(status='error',error={'category':'execution','message':'x','span_index':10**6}))
    with pytest.raises(RustEngineError,match='error record'):session_with([served(bad_span,'error')]).run_through(0)
    assert module is not None


def test_status_disagreeing_with_the_header_is_rejected():
    payload=real_batch().payload
    session=session_with([served(payload,'horizon')])
    from amsforge.runtime.rust_core.loader import RustEngineError
    with pytest.raises(RustEngineError,match='disagrees'):session.run_through(0)


def test_commit_sequence_must_be_continuous_without_a_recorder():
    payload = mutated(lambda header: header.update(sequence_start='7', commits=[]))
    assert 'sequence' in run(payload, commits=False)


def test_unrequested_commit_tuples_are_rejected_without_a_recorder():
    assert 'commit' in run(real_batch().payload, commits=False)

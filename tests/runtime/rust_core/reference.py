# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Independent capture of reference behavior and the private native boundary."""
from dataclasses import asdict
from amsforge.runtime.event_session import EventSession
from amsforge.runtime.event_values import EventExecutionError


def capture_python(module, horizons: tuple[int,...]) -> dict:
    events, assignments, commits = [], [], []
    session=EventSession(module,event_sink=events,assignment_sink=assignments,on_commit=lambda c:commits.append(asdict(c)))
    error=None
    for horizon in horizons:
        try: session.run_through(horizon)
        except EventExecutionError as e:
            error=(str(e),e.span);break
    return dict(state=session.state.copy(),events=events,assignments=assignments,commits=commits,error=error)


def decode_frame(payload):
    """Decode a protocol 4 frame into (header, event records, assignment records, commit records)."""
    import json,struct
    n=int.from_bytes(payload[:4],'little')
    header=json.loads(payload[4:4+n])
    events_end=4+n+header['event_bytes']
    def lines(blob):return [json.loads(line) for line in bytes(blob).split(b'\n')[:-1]]
    commits=[]
    for target,kind,text,tick,sequence,delta,phase,process_id,statement_id,insertion in header['commits']:
        value=int(text) if kind=='i' else struct.unpack('>d',bytes.fromhex(text))[0]
        commits.append(dict(target=target,value=value,time=int(tick),sequence=int(sequence),delta=int(delta),phase=phase,
                            process_id=process_id,statement_id=statement_id,bridge_id=None,insertion_sequence=int(insertion),nominal_time=None))
    return header,lines(payload[4+n:events_end]),lines(payload[events_end:]),commits


def capture_native(module, horizons, **limits):
    from amsforge_rust_runtime import Core
    from amsforge.runtime.rust_core.lower import lower_eligible
    from amsforge.runtime.rust_core.wire import decode_wire
    program=lower_eligible(module)
    core=Core(program.payload)
    result=dict(state=None,events=[],assignments=[],commits=[],error=None)
    for horizon in horizons:
        while True:
            batch=core.advance(horizon,**limits)
            header,events,assignments,commits=decode_frame(batch.payload)
            result['events']+=events;result['assignments']+=assignments;result['commits']+=commits
            if header['error'] is not None:
                result['error']=(header['error']['message'],program.spans[header['error']['span_index']])
            if batch.status!='batch':break
        if result['error']:break
    result['state']=decode_wire(core.snapshot())['state']
    return result,core

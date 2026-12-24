# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import pytest
from .test_lower import build
from .reference import capture_native,capture_python
pytestmark=pytest.mark.rust_native


@pytest.mark.parametrize('records,bytes_limit',[(1,1048576),(2,100),(1024,500),(1024,1048576)])
def test_batch_partition_does_not_change_semantics(records,bytes_limit):
    module=build('module m; integer x,y; initial begin x=1; x<=2; #0 y=x; #3 x=4; end endmodule')
    native,_=capture_native(module,(0,3),max_records=records,max_payload_bytes=bytes_limit)
    assert native==capture_python(module,(0,3))


def test_assignment_and_observation_are_never_split_across_batches():
    from amsforge.runtime.rust_core.lower import lower_eligible
    from amsforge_rust_runtime import Core
    from .reference import decode_frame
    module=build('module m; integer x; initial begin x=1; x=2; end endmodule')
    core=Core(lower_eligible(module).payload)
    seen=[]
    while True:
        batch=core.advance(0,max_records=1)
        header,events,assignments,commits=decode_frame(batch.payload)
        assert header['assignment_lines']==header['commit_count']==len(assignments)
        seen+=[(c['sequence'],c['value']) for c in commits]
        if batch.status!='batch':break
    assert seen==[(0,1),(1,2)]


def test_oversized_record_transfers_alone():
    from amsforge.runtime.rust_core.lower import lower_eligible
    from amsforge_rust_runtime import Core
    from .reference import decode_frame
    module=build('module m; integer x; initial x=1; endmodule')
    core=Core(lower_eligible(module).payload)
    for _ in range(10):
        batch=core.advance(0,max_payload_bytes=1)
        header,events,assignments,commits=decode_frame(batch.payload)
        assert len(events)+len(assignments)+header['commit_count']<=2
        if batch.status!='batch':break
        assert events or assignments,'A too-small byte budget must still make progress.'
    else: pytest.fail('No horizon completion after bounded batches.')


def test_record_free_work_stops_at_dispatch_budget():
    from amsforge.runtime.rust_core.lower import lower_eligible
    from amsforge_rust_runtime import Core
    module=build('module m; integer x; always begin #1 x=1; end endmodule')
    core=Core(lower_eligible(module).payload)
    batch=core.advance(100,max_dispatches=1)
    assert batch.completed_dispatches==1
    assert batch.status=='batch'
    assert core.next_time()==1


def test_long_run_retains_only_live_state_and_bounded_transfer():
    import os
    from pathlib import Path
    from amsforge.runtime.rust_core.lower import lower_eligible
    from amsforge_rust_runtime import Core
    module=build('module m; integer x; always begin #1 x=1; end endmodule')
    core=Core(lower_eligible(module).payload)
    def drain(horizon):
        while True:
            batch=core.advance(horizon)
            assert len(batch.payload)<=1048576
            if batch.status!='batch':break
    drain(2000)
    page=os.sysconf('SC_PAGE_SIZE')
    before=int(Path('/proc/self/statm').read_text().split()[1])*page
    drain(40000)
    after=int(Path('/proc/self/statm').read_text().split()[1])*page
    assert after<=before+8*1024*1024


@pytest.mark.parametrize('watched', [False, True])
def test_byte_budget_accounts_for_the_next_record_and_commit_header(watched):
    import json
    from amsforge.runtime.rust_core.lower import lower_eligible
    from amsforge_rust_runtime import Core
    name = 'x' + 'a' * 2999
    module = build(f'module m; integer {name}; initial begin ' + f'{name}=1;' * 400 + ' end endmodule')
    core = Core(lower_eligible(module).payload, watched=[name] if watched else [])
    assignments = 0
    for _ in range(100):
        batch = core.advance(0)
        header_length = int.from_bytes(batch.payload[:4], 'little')
        header = json.loads(batch.payload[4:4 + header_length])
        assert len(batch.payload) <= 1048576
        assignments += header['assignment_lines']
        if batch.status != 'batch':
            break
    else:
        pytest.fail('Batching did not complete.')
    assert assignments == 400

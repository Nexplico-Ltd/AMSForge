# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Composed project features preserve source identity, output, and atomicity."""
import json
from dataclasses import asdict
import pytest
from amsforge.cli import main
from .project_cases import project_module
from .reference import capture_native, capture_python
from tests.integration.test_project_cli import fixture
pytestmark=pytest.mark.rust_native

SOURCE='''module unit(c,q); input integer c; output integer q; integer n=0;
 always @(posedge c) begin n=(n+1)&255; q <= #($ceil(3.0/2.0)) (n&1); end
endmodule
module top; integer c=0,x=0,shared=0,seen=0;
 unit u(.c(c),.q(x));
 always begin #($ceil(4.0/2.0)) c=1-c; end
 always @(posedge c) shared=1;
 always @(negedge c) shared=0;
 always @(x or shared) begin seen=x; seen=x; end
endmodule'''


@pytest.mark.parametrize('limits', [dict(max_records=1),dict(max_payload_bytes=100),dict(max_dispatches=1),{}])
def test_combined_batch_partition_is_invisible(tmp_path,limits):
    module=project_module(tmp_path,SOURCE)
    assert module.schema_version=='1.11'
    native,_=capture_native(module,(0,2,4,8,12),**limits)
    assert native==capture_python(module,(12,))
    assert [r['sequence'] for r in native['commits']]==list(range(len(native['commits'])))


def recording_inputs(tmp_path):
    project=fixture(tmp_path,SOURCE)
    request=tmp_path/'probes.json'
    request.write_text(json.dumps(dict(schema_version='1.0',probes=[dict(select=s,operation='event_value') for s in ('top.x','top.seen','top.u.n')])))
    plan=tmp_path/'plan.json'
    assert main(['probe','validate','--project',str(project),'--config',str(request),'--output',str(plan)])==0
    policy=tmp_path/'policy.json';policy.write_text('{"schema_version":"1.0","accepted_analog_samples":false}')
    return project,plan,policy


def test_new_constructs_preserve_recording_and_same_value_commits(tmp_path,monkeypatch):
    from amsforge.probes.recording import RecordingReader
    project,plan,policy=recording_inputs(tmp_path)
    arguments=['simulate','--project',str(project),'--until-tick','12','--probe-plan',str(plan),'--recording-policy',str(policy)]
    for engine in ('python','rust'):
        assert main([*arguments,'--event-engine',engine,'--output-dir',str(tmp_path/engine)])==0
    for name in ('model.ir.json','origin-map.json','events.ndjson','assignments.ndjson','state.json','probe-observations.ndjson.gz'):
        assert (tmp_path/'python'/name).read_bytes()==(tmp_path/'rust'/name).read_bytes(),name
    readers=[RecordingReader(tmp_path/engine) for engine in ('python','rust')]
    observations=[list(r.iter_observations()) for r in readers]
    assert observations[0]==observations[1]
    assert any(o.initialized and o.value==0 and o.acquisition=='initial' for o in observations[1])
    seen_id=next(s.signal_id for s in readers[1].metadata.signals if s.canonical_path==('top','seen'))
    seen=[o for o in observations[1] if o.signal_id==seen_id and o.acquisition=='event_commit']
    assert len(seen)==18
    assert [(o.tick,o.delta,o.value) for o in seen[::2]]==[(2,0,0),(4,0,0),(4,1,1),(6,0,1),(8,0,1),(8,1,0),(10,0,0),(12,0,0),(12,1,1)]
    for first,second in zip(seen[::2],seen[1::2]):
        assert (first.tick,first.delta,first.value)==(second.tick,second.delta,second.value)
        assert second.source_sequence==first.source_sequence+1
    assignments=[json.loads(line) for line in (tmp_path/'rust'/'assignments.ndjson').read_text().splitlines()]
    origins=json.loads((tmp_path/'rust'/'origin-map.json').read_text())
    assert assignments and origins
    left,right=[asdict(r.metadata) for r in readers]
    prov=[dict(row.pop('provenance')) for row in (left,right)]
    identities=[json.loads(row.pop('execution_identity')) for row in prov]
    native_identity=identities[1].pop('event_engine')
    assert native_identity['protocol_version']==4
    assert identities[0]==identities[1] and prov[0]==prov[1] and left==right
    manifest=json.loads((tmp_path/'rust'/'manifest.json').read_text())
    assert native_identity==manifest['event_engine']
    def unavailable():raise AssertionError('Offline reading must not load a live extension')
    monkeypatch.setattr('amsforge.runtime.rust_core.loader.load_runtime',unavailable)
    (tmp_path/'source.vams').unlink()
    assert list(RecordingReader(tmp_path/'rust').iter_observations())==observations[1]


def test_combined_failure_preserves_existing_destination(tmp_path):
    project=fixture(tmp_path,SOURCE.replace('n=(n+1)&255;', 'n=(n+1)&255; n=n/(n-n);'))
    output=tmp_path/'existing';output.mkdir();(output/'keep').write_text('preserved')
    base=['simulate','--project',str(project),'--event-engine','rust','--until-tick','12']
    assert main([*base,'--output-dir',str(output)])==1
    assert (output/'keep').read_text()=='preserved'
    assert main([*base,'--output-dir',str(tmp_path/'failed')])==1
    assert not (tmp_path/'failed').exists()
    assert not list(tmp_path.glob('.failed.amsforge-*'))


def test_source_cross_remains_rejected_with_its_source_span():
    from amsforge.ir import validate_ir
    from amsforge.ir.partition import partition_mixed_ir
    from amsforge.runtime.event_values import EventExecutionError
    from amsforge.runtime.rust_core.lower import lower_eligible
    from tests.ir.test_cross_ir import cross_ir
    module=cross_ir()
    for candidate in (module,partition_mixed_ir(module).event):
        validate_ir(candidate)
        with pytest.raises(EventExecutionError,match='source cross') as error:
            lower_eligible(candidate)
        assert error.value.span==candidate.cross_events[0].span


@pytest.mark.parametrize('seed',range(4))
def test_seeded_project_compositions_match_reference(tmp_path,seed):
    import random
    generator=random.Random(seed)
    period,mask=generator.randint(2,7),generator.randint(0,7)
    source=SOURCE.replace('$ceil(4.0/2.0)',f'$ceil({period*2}.0/2.0)').replace('(n+1)&255',f'((n+1)^{mask})&255')
    module=project_module(tmp_path,source)
    native,_=capture_native(module,(0,7,23),max_records=1)
    assert native==capture_python(module,(23,)),seed


def test_combined_sink_failure_is_terminal(tmp_path):
    from amsforge.runtime.rust_core.adapter import RustEventSession
    module=project_module(tmp_path,SOURCE)
    delivered=[]
    class FailingSink:
        def append(self,row):
            delivered.append(row)
            if len(delivered)==2:raise OSError('composed output failure')
    session=RustEventSession(module,event_sink=[],assignment_sink=FailingSink())
    with pytest.raises(OSError,match='composed output failure'):
        session.run_through(12)
    assert len(delivered)==2
    with pytest.raises(Exception,match='terminal'):
        session.run_through(14)
    assert len(delivered)==2


def test_combined_runtime_error_preserves_prefix(tmp_path):
    module=project_module(tmp_path,SOURCE.replace('n=(n+1)&255;', 'n=(n+1)&255; n=n/(n-n);'))
    native,core=capture_native(module,(12,),max_records=1)
    assert native==capture_python(module,(12,))
    assert native['error'] is not None and 'division by zero' in native['error'][0]
    with pytest.raises(ValueError,match='terminal'):core.advance(13)


def test_composed_explicit_rust_does_not_fall_back(tmp_path,monkeypatch):
    from amsforge.runtime.rust_core.loader import RustEngineError
    project=fixture(tmp_path,SOURCE)
    def missing():raise RustEngineError('matching extension unavailable')
    monkeypatch.setattr('amsforge.runtime.rust_core.loader.load_runtime',missing)
    assert main(['simulate','--project',str(project),'--event-engine','rust','--until-tick','12','--output-dir',str(tmp_path/'run')])==1
    assert not (tmp_path/'run').exists()

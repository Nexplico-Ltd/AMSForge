# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Line templates come from the real encoders and must reproduce them byte for byte."""
import json
import pytest
from .test_lower import build
from .reference import decode_frame
pytestmark=pytest.mark.rust_native

SOURCE='module m; integer x,y; real r; initial begin x=1; r=0.1; x<=x+1; #2 r=1e-7; y=x; end endmodule'


def lowered():
    from amsforge.runtime.rust_core.lower import lower_eligible
    return lower_eligible(build(SOURCE))


def frames(templates):
    from amsforge_rust_runtime import Core
    core=Core(lowered().payload,templates=templates)
    out=[]
    while True:
        batch=core.advance(10)
        n=int.from_bytes(batch.payload[:4],'little')
        out.append(bytes(batch.payload[4+n:]))
        if batch.status!='batch':return b''.join(out)


def test_templates_derived_from_a_trace_sink_equal_the_native_canonical_form(tmp_path):
    from amsforge.runtime.rust_core.templates import derive_templates
    from amsforge.runtime.trace_sink import TraceSink
    data=json.loads(lowered().payload)
    sink=TraceSink(tmp_path)
    try:templates=derive_templates(data,sink.render,sink.render,data['declarations'])
    finally:sink.abort()
    assert frames(templates)==frames(None)


def test_derived_templates_follow_the_sink_encoder_not_a_built_in_layout():
    from amsforge.runtime.rust_core.templates import derive_templates
    data=json.loads(lowered().payload)
    legacy=lambda record:json.dumps({k:record[k] for k in ('tick','delta','phase','insertion_sequence','event_id')},separators=(',',':'))
    plain=lambda record:json.dumps(record,sort_keys=True,separators=(',',':'),ensure_ascii=False)
    templates=json.loads(derive_templates(data,legacy,plain,data['declarations']))
    first=templates['events'][0]
    assert first['segments'][0]=='{"tick":' and first['fields']==['tick','delta','insertion_sequence']
    blob=frames(json.dumps(templates).encode())
    assert blob.startswith(b'{"tick":0,"delta":0,"phase":"active","insertion_sequence":0,"event_id":')


def test_a_template_that_cannot_isolate_its_numbers_is_rejected():
    from amsforge.runtime.rust_core.loader import RustEngineError
    from amsforge.runtime.rust_core.templates import split_line
    with pytest.raises(RustEngineError,match='unique'):split_line('{"a":1000000000063,"b":1000000000063}',('tick',))
    with pytest.raises(RustEngineError,match='unique'):split_line('{"a":1}',('tick',))


def test_trace_sink_bulk_lines_equal_per_record_appends(tmp_path):
    from amsforge.runtime.trace_sink import TraceSink
    records=[{'tick':i,'value':i/3,'name':'é"\\'} for i in range(5)]
    one,two=TraceSink(tmp_path),TraceSink(tmp_path)
    for record in records:one.append(record)
    two.append(records[0])
    two.write_lines(''.join(two.render(r)+'\n' for r in records[1:]).encode('utf-8'),4)
    assert one.finish().read_bytes()==two.finish().read_bytes()


def test_decoded_native_frames_match_the_python_reference_records():
    from .reference import capture_native,capture_python
    module=build(SOURCE)
    native,_=capture_native(module,(0,1,3))
    assert native==capture_python(module,(0,1,3))
    assert any(type(a['value']) is float for a in native['assignments'])


@pytest.mark.parametrize('sentinel', [1000000000039, 1000000000061, 1000000000063, 1000000000099])
def test_template_sentinels_inside_identifiers_are_literal_text(sentinel):
    from amsforge.runtime.rust_core.adapter import RustEventSession
    from .reference import capture_python
    name = f'x{sentinel}'
    module = build(f'module m; integer {name}; initial begin {name}=1; {name}<=2; end endmodule')
    events, assignments = [], []
    session = RustEventSession(module, event_sink=events, assignment_sink=assignments)
    session.run_through(0)
    expected = capture_python(module, (0,))
    assert (events, assignments) == (expected['events'], expected['assignments'])
    session.close()


def test_template_sentinels_inside_mapped_source_paths_are_literal_text(tmp_path):
    from amsforge.runtime.rust_core.templates import derive_templates
    from amsforge.runtime.trace_sink import TraceSink
    data = json.loads(lowered().payload)
    path = 'source/1000000000039/1000000000061/1000000000063/1000000000099.vams'
    sink = TraceSink(tmp_path, mapper=lambda row: {**row, 'source': path})
    try:
        templates = derive_templates(data, sink.render, sink.render, data['declarations'])
    finally:
        sink.abort()
    assert path.encode() in frames(templates)


@pytest.mark.parametrize('legacy', [False, True])
@pytest.mark.parametrize('sequence', [0, 9, 10, 99, 100, 10**30])
@pytest.mark.parametrize('source_path', ['escaped-é/1000000000121.vams', 'captured:1000000000121'])
def test_captured_event_templates_match_both_sink_encoders(legacy, sequence, source_path):
    from amsforge.runtime.rust_core.templates import derive_templates
    data = json.loads(lowered().payload)
    statement = next(s for b in data['blocks'] for s in b if s['op'] == 'nba')
    statement['op'] = 'delayed_update'
    def encoder(row):
        mapped = {**row, 'source': source_path}
        return json.dumps(mapped, sort_keys=not legacy, separators=(',', ':'), ensure_ascii=False)
    templates = json.loads(derive_templates(data, encoder, encoder, data['declarations']))
    captured = templates['captured_event']
    values = dict(tick=7, delta=2, insertion_sequence=3, captured_sequence=sequence)
    rendered = captured['segments'][0] + ''.join(str(values[field])+captured['segments'][i+1] for i,field in enumerate(captured['fields']))
    expected = encoder(dict(tick=7, delta=2, phase='nonblocking-update', insertion_sequence=3, event_id=f'captured:{sequence}'))
    assert rendered == expected
    assert any(a['statement_id'] == statement['id'] for a in templates['assignments'])

# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
from io import StringIO
import json
from dataclasses import replace
from tests.probes.test_recording_reader import make_recording
from tests.probes.test_inspection_service import many


def test_json_contract_and_reproducibility(tmp_path,make_context):
    from amsforge.probes.inspection.service import prepare_inspection
    from amsforge.probes.inspection.model import InspectionQuery
    from amsforge.probes.inspection.render import write_inspection
    run,_=make_recording(tmp_path,make_context,rows=many)
    outputs=[]
    for _ in range(2):
        with prepare_inspection(run,InspectionQuery(limit=2)) as prepared:
            output=StringIO();write_inspection(prepared,output,format='json');outputs.append(output.getvalue())
    assert outputs[0]==outputs[1]
    data=json.loads(outputs[0])
    assert data['schema_version']=='1.0' and data['status']=='completed'
    assert (data['matched_count'],data['displayed_count'],data['truncated'])==(201,2,True)
    assert data['timeline'][0]['observation']['value'] is None
    assert data['timeline'][1]['coordinate']=={'numerator':1,'denominator':1}
    assert data['timeline'][1]['coordinate_basis']=='event_tick'
    assert data['timeline'][1]['assignment']['status']=='unavailable'
    assert data['signals'][0]['canonical_path']==['top','x']
    assert 'recording_policy' in data and 'provenance' in data and len(data['input_digests'])==2
    assert '/amsforge-inspection-' not in outputs[0]


def test_text_retains_null_order_and_escapes_control_names(tmp_path,make_context):
    from amsforge.probes.inspection.service import prepare_inspection
    from amsforge.probes.inspection.model import InspectionQuery
    from amsforge.probes.inspection.render import write_inspection
    from amsforge.probes.recording.codec import render_recording_metadata
    from amsforge.probes.recording.model import Observation
    def rows(sid):
        yield Observation(0,sid,'event_value','initial','integer',False,None,tick=0)
        yield Observation(1,sid,'event_value','event_commit','integer',True,1,tick=0,delta=1,phase='nonblocking-update',source_sequence=0)
    run,meta=make_recording(tmp_path,make_context,rows=rows)
    meta=replace(meta,signals=(replace(meta.signals[0],canonical_path=('top','evil\x1b[2J\n')),))
    (run/'probe-recording.json').write_bytes(render_recording_metadata(meta))
    with prepare_inspection(run,InspectionQuery()) as result:
        output=StringIO();write_inspection(result,output,format='text')
    text=output.getvalue()
    assert 'uninitialized' in text and 'nonblocking-update' in text and 'delta=1' in text
    assert 'event_tick' in text and 'causality unspecified' in text and 'unavailable' in text
    assert '\x1b' not in text and '\\u001b' in text


def test_ambiguous_candidates_stream_with_bounded_memory(tmp_path,make_context):
    import tracemalloc
    from fractions import Fraction as F
    from amsforge.probes.inspection.service import prepare_inspection
    from amsforge.probes.inspection.model import InspectionQuery,ArtifactRef,InspectionRow,Coordinate,EvidenceMatch
    from amsforge.probes.inspection.render import write_inspection
    run,_=make_recording(tmp_path,make_context)
    class Discard:
        count=0
        def write(self,text):self.count+=len(text)
    with prepare_inspection(run,InspectionQuery()) as prepared:
        for i in range(20000):
            prepared.store.add_evidence('sync',ArtifactRef('synchronization.ndjson','a'*64,i,i+1),{'value':1},bridge_key='fanout')
        # Exercise the actual evidence serializer with its actual indexed iterator.
        from amsforge.probes.inspection.render import write_evidence
        sink=Discard();tracemalloc.start()
        try:
            write_evidence(prepared,EvidenceMatch('ambiguous',candidate_key='fanout',candidate_count=20000),sink)
            peak=tracemalloc.get_traced_memory()[1]
        finally:tracemalloc.stop()
        assert peak<16*1024*1024 and sink.count>20000*40


def test_all_rows_render_without_materializing_same_time_group(tmp_path,make_context):
    import tracemalloc
    from amsforge.probes.recording.model import Observation
    from amsforge.probes.inspection.service import prepare_inspection
    from amsforge.probes.inspection.model import InspectionQuery
    from amsforge.probes.inspection.render import write_inspection
    def rows(sid):
        yield Observation(0,sid,'event_value','initial','integer',False,None,tick=0)
        for i in range(1,10001):yield Observation(i,sid,'event_value','event_commit','integer',True,i%2,tick=0,source_sequence=i-1)
    run,_=make_recording(tmp_path,make_context,rows=rows)
    class Discard:
        def write(self,text):pass
    with prepare_inspection(run,InspectionQuery(limit=None)) as prepared:
        tracemalloc.start()
        try:
            write_inspection(prepared,Discard(),format='json')
            peak=tracemalloc.get_traced_memory()[1]
        finally:tracemalloc.stop()
        assert peak<16*1024*1024

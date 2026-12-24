# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
from dataclasses import replace
from fractions import Fraction as F
import json
import pytest
from tests.probes.test_recording_reader import make_recording
from amsforge.probes.recording.codec import render_recording_metadata
from amsforge.probes.recording.model import Observation


def prepare(tmp_path,make_context,assignments=None,sync=None,context=None):
    from amsforge.probes.inspection.inputs import InspectionInputs
    from amsforge.probes.inspection.store import InspectionStore
    from amsforge.probes.inspection.alignment import index_evidence,AlignmentContext
    run,meta=make_recording(tmp_path,make_context)
    meta=replace(meta,capture_evidence=(('event_commit_contract','passive-commit-v1'),('bridge_transfer_contract','passive-transfer-v1')))
    (run/'probe-recording.json').write_bytes(render_recording_metadata(meta))
    for name,rows in [('assignments.ndjson',assignments),('synchronization.ndjson',sync)]:
        if rows is not None:(run/name).write_text(''.join(json.dumps(r)+'\n' for r in rows))
    if context is not None:
        from amsforge.ir.codec import render_ir_json
        (run/'model.ir.json').write_text(render_ir_json(context.module))
        (run/'origin-map.json').write_text(json.dumps({'origins':json.loads(render_ir_json(context.module))['origins'], 'symbols':[{'qualified':'.'.join((*a.instance_path,a.original_symbol)),'symbol':a.symbol} for a in context.design.aliases]}))
    return run,meta


def assignment(value=1,**kw):
    return dict(tick=0,delta=0,process_id='p',statement_id='s',target='x',value=value,**kw)


def observation(meta,source=0,**kw):
    return Observation(1,meta.signals[0].signal_id,'event_value','event_commit','integer',True,1,tick=0,delta=0,phase='active',source_sequence=source,references=(('process_id','p'),('statement_id','s')),**kw)


def run_alignment(run,tmp_path):
    from contextlib import ExitStack
    from amsforge.probes.inspection.inputs import InspectionInputs
    from amsforge.probes.inspection.store import InspectionStore
    from amsforge.probes.inspection.alignment import index_evidence,AlignmentContext
    stack=ExitStack()
    try:
        inputs=stack.enter_context(InspectionInputs(run));store=stack.enter_context(InspectionStore(tmp_path))
        index_evidence(inputs,store)
        return stack,AlignmentContext(inputs,store)
    except BaseException:
        stack.close();raise


def test_global_ordinal_and_unavailable_checks(tmp_path,make_context):
    run,meta=prepare(tmp_path,make_context,[assignment(),assignment(value=9),assignment()])
    stack,align=run_alignment(run,tmp_path)
    with stack:
        match=align.assignment(observation(meta,2))
        assert match.status=='matched' and match.reference.record_index==2
        assert 'target_identity' in match.unavailable_checks
        assert align.assignment(replace(observation(meta),source_sequence=None)).status=='unresolved'
        assert align.assignment(replace(observation(meta),acquisition='initial')).status=='not_applicable'


@pytest.mark.parametrize('field,value',[('process_id','wrong'),('statement_id','wrong'),('value',1.0),('value',2),('tick',1),('delta',1),('bridge_id','extra')])
def test_explicit_contradictions_fail(tmp_path,make_context,field,value):
    row=assignment();row[field]=value
    run,meta=prepare(tmp_path,make_context,[row]);stack,align=run_alignment(run,tmp_path)
    from amsforge.probes.inspection.model import InspectionError
    with stack,pytest.raises(InspectionError):align.assignment(observation(meta))


@pytest.mark.parametrize('direction,operation,value',[('a2d','a2d-commit',1),('d2a','d2a-apply',1.0),('sampled_real','sampled-real-commit',1.0)])
@pytest.mark.parametrize('candidates',[0,1,2])
def test_bridge_index_and_ambiguity(tmp_path,make_context,direction,operation,value,candidates):
    base={'time':{'numerator':0,'denominator':1},'iteration':0}
    sync=[dict(base,operation='analog-initialize')]+[dict(base,operation=operation,bridge_id='b',value=value) for _ in range(candidates)]
    run,meta=prepare(tmp_path,make_context,sync=sync);stack,align=run_alignment(run,tmp_path)
    row=Observation(1,meta.signals[0].signal_id,'bridge_value','bridge_transfer','integer' if direction=='a2d' else 'real',True,value,physical_time=F(0),source_sequence=0,references=(('bridge_id','b'),('direction',direction),('iteration',0)))
    from amsforge.probes.inspection.model import InspectionError
    with stack:
        if candidates==0:
            with pytest.raises(InspectionError):align.bridge(row)
        else:
            match=align.bridge(row)
            assert match.status==('matched' if candidates==1 else 'ambiguous')
            if candidates==1:assert match.reference.record_index==1
            else:assert [r.record_index for r in align.iter_candidates(match)]==[1,2]


def test_missing_evidence_and_baseline_without_scheduler_fields(tmp_path,make_context):
    run,meta=prepare(tmp_path,make_context)
    stack,align=run_alignment(run,tmp_path)
    with stack:assert align.assignment(observation(meta)).status=='unavailable'
    (tmp_path/'inspection.sqlite').unlink()
    base=assignment();base.pop('delta')
    (run/'assignments.ndjson').write_text(json.dumps(base)+'\n')
    stack,align=run_alignment(run,tmp_path)
    with stack:assert align.assignment(replace(observation(meta),delta=None)).status=='matched'


def test_saved_target_mapping_and_statement_validation(tmp_path,make_context):
    context=make_context();p=context.module.event_processes[0];s=p.statements[0]
    row={'tick':0,'delta':0,'process_id':p.id,'statement_id':s.id,'target':s.target.symbol,'value':1}
    run,meta=prepare(tmp_path,make_context,[row],context=context)
    obs=replace(observation(meta),references=(('process_id',p.id),('statement_id',s.id)))
    stack,align=run_alignment(run,tmp_path)
    with stack:assert 'target_identity' in align.assignment(obs).checked_fields
    (tmp_path/'inspection.sqlite').unlink()
    row['target']='wrong';(run/'assignments.ndjson').write_text(json.dumps(row)+'\n')
    stack,align=run_alignment(run,tmp_path)
    from amsforge.probes.inspection.model import InspectionError
    with stack,pytest.raises(InspectionError):align.assignment(obs)


@pytest.mark.parametrize('row',[
    {'tick':-1,'target':'x','value':1,'process_id':'p','statement_id':'s'},
    {'time':{'numerator':1,'denominator':0},'operation':'des-drain','iteration':0},
    {'time':{'numerator':0,'denominator':1},'operation':'unknown','iteration':0},
])
def test_malformed_known_trace_schema_fails(tmp_path,make_context,row):
    sync='operation' in row
    run,meta=prepare(tmp_path,make_context,**({'sync':[row]} if sync else {'assignments':[row]}))
    from amsforge.probes.inspection.model import InspectionError
    with pytest.raises(InspectionError):run_alignment(run,tmp_path)

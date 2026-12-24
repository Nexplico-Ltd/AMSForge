# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
from dataclasses import replace
from fractions import Fraction as F
import json
import gzip
import pytest
from tests.probes.test_recording_reader import make_recording
from tests.probes.inspection_helpers import replace_observations
from amsforge.probes.recording.model import Observation


def many(sid):
    yield Observation(0,sid,'event_value','initial','integer',False,None,tick=0)
    for i in range(1,201):
        yield Observation(i,sid,'event_value','event_commit','integer',True,0,tick=i,source_sequence=i-1)


def test_complete_validation_and_display_limits(tmp_path,make_context):
    from amsforge.probes.inspection.service import prepare_inspection
    from amsforge.probes.inspection.model import InspectionQuery as Q
    run,meta=make_recording(tmp_path,make_context,rows=many)
    for query,want in [(Q(),(201,200,True)),(Q(limit=None),(201,201,False)),(Q(start_tick=300),(0,0,False))]:
        with prepare_inspection(run,query) as result:
            summary=result.summary
            assert (summary.matched_count,summary.displayed_count,summary.truncated)==want
            rows=list(result.iter_rows())
            assert len(rows)==want[1]
            if rows:
                assert rows[0].observation.initialized is False
                assert rows[1].assignment.status=='unavailable'


@pytest.mark.parametrize('query', ['limited','range'])
def test_corruption_after_limit_or_range_fails_before_result(tmp_path,make_context,query):
    from amsforge.probes.inspection.service import prepare_inspection
    from amsforge.probes.inspection.model import InspectionQuery as Q
    from amsforge.probes.recording.model import RecordingError
    run,meta=make_recording(tmp_path,make_context,rows=many)
    rows=[json.loads(line) for line in gzip.decompress((run/'probe-observations.ndjson.gz').read_bytes()).splitlines()]
    rows[-1]['sequence']=999
    replace_observations(run,rows)
    with pytest.raises((ValueError,RecordingError)):
        with prepare_inspection(run,Q(limit=1) if query=='limited' else Q(stop_tick=0)):pytest.fail('must not expose a result')


def test_sources_and_native_execution_are_unneeded(tmp_path,make_context,monkeypatch):
    from amsforge.probes.inspection.service import prepare_inspection
    from amsforge.probes.inspection.model import InspectionQuery as Q
    from amsforge.runtime import EventSession
    import ctypes
    run,_=make_recording(tmp_path,make_context)
    (tmp_path/'source.vams').unlink();(tmp_path/'project.json').unlink()
    def forbidden(*args,**kwargs):raise AssertionError('offline inspection started execution')
    monkeypatch.setattr(EventSession,'__init__',forbidden);monkeypatch.setattr(ctypes,'CDLL',forbidden)
    with prepare_inspection(run,Q()) as result:
        rows=list(result.iter_rows())
        assert [r.observation.value for r in rows]==[0,1]
        assert rows[0].same_coordinate_count==2
        assert rows[0].order_basis=='recorded_capture_order_causality_unspecified'


def test_evidence_contradiction_outside_filter_fails(tmp_path,make_context):
    from amsforge.probes.inspection.service import prepare_inspection
    from amsforge.probes.inspection.model import InspectionQuery as Q,InspectionError
    from amsforge.probes.recording.codec import render_recording_metadata
    run,meta=make_recording(tmp_path,make_context)
    meta=replace(meta,capture_evidence=(('event_commit_contract','passive-commit-v1'),))
    (run/'probe-recording.json').write_bytes(render_recording_metadata(meta))
    (run/'assignments.ndjson').write_text(json.dumps({'tick':0,'delta':0,'process_id':'wrong','statement_id':'wrong','target':'x','value':9})+'\n')
    with pytest.raises(InspectionError):
        with prepare_inspection(run,Q(start_tick=100)):pytest.fail('contradictory evidence hidden by filter')

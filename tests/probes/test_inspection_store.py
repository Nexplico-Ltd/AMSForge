# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
from fractions import Fraction as F
from dataclasses import replace
from types import SimpleNamespace
from amsforge.probes.recording.model import Observation

SID='sig_'+'a'*64


def test_exact_order_bounds_ties_and_large_ticks(tmp_path):
    from amsforge.probes.inspection.store import InspectionStore
    from amsforge.probes.inspection.model import Coordinate,ResolvedQuery,ArtifactRef
    q=ResolvedQuery((SimpleNamespace(signal_id=SID),),None,None,'seconds',F(1),2)
    coords=[F.from_float(.1),F(1,10),F(1,10),F(2**80+1),F(2**80)]
    with InspectionStore(tmp_path) as store:
        for i,time in enumerate(coords):
            row=Observation(i,SID,'event_value','event_commit','integer',True,i,tick=i,delta=4-i,phase='active')
            store.add_observation(row,Coordinate(time,'physical_time'))
        assert [r.sequence for r in store.iter_observations(q)]==[1,2]
        assert store.count_matching(q)==5
        assert [r.sequence for r in store.iter_observations(replace(q,limit=None))]==[1,2,0,4,3]
        assert store.coordinate_count(F(1,10))==2
        assert [r.sequence for r in store.iter_observations(replace(q,start=F(1,10),stop=F(1,10),limit=None))]==[1,2]
        for i in (2,0,1):store.add_evidence('sync',ArtifactRef('synchronization.ndjson','a'*64,i,i+1),{'value':i},bridge_key='same')
        assert store.evidence_at('sync',1)[1]['value']==1
        assert store.evidence_at('sync',10) is None
        assert store.bridge_candidate_count('same')==3
        candidates=store.bridge_candidates('same')
        assert iter(candidates) is candidates
        assert [ref.record_index for ref,row in candidates]==[0,1,2]

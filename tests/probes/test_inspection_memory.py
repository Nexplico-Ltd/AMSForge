# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import json
import os
from pathlib import Path
import subprocess
import sys
import pytest

WORKER='''
import json, resource, sys, tracemalloc
from pathlib import Path
from fractions import Fraction
from types import SimpleNamespace
from amsforge.probes.inspection.store import InspectionStore
from amsforge.probes.inspection.model import Coordinate, ResolvedQuery, ArtifactRef
from amsforge.probes.recording.model import Observation
sid='sig_'+'a'*64
count=int(sys.argv[2]);tracemalloc.start()
with InspectionStore(Path(sys.argv[1])) as store:
    for i in range(count):
        store.add_observation(Observation(i,sid,'event_value','event_commit','integer',True,i%2,tick=0),Coordinate(Fraction(0),'event_tick'))
        store.add_evidence('sync',ArtifactRef('synchronization.ndjson','a'*64,i,i+1),{'value':1},bridge_key='same')
    query=ResolvedQuery((SimpleNamespace(signal_id=sid),),None,None,'ticks',None,None)
    assert sum(1 for _ in store.iter_observations(query))==count
    assert sum(1 for _ in store.bridge_candidates('same'))==count
    assert store.coordinate_count(Fraction(0))==count
    peak=tracemalloc.get_traced_memory()[1]
print(json.dumps({'python':peak,'rss':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024}))
'''


def test_inspection_storage_memory_does_not_grow_with_same_time_group(tmp_path):
    results=[]
    for count in (10000,100000):
        path=tmp_path/str(count);path.mkdir()
        result=subprocess.run([sys.executable,'-c',WORKER,str(path),str(count)],capture_output=True,text=True,timeout=240)
        assert result.returncode==0,result.stderr
        data=json.loads(result.stdout)
        assert data['python']<16*1024*1024
        results.append(data)
    assert results[1]['rss']-results[0]['rss']<64*1024*1024

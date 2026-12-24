# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from fractions import Fraction
import json
from pathlib import Path
import pytest
from amsforge.project import load_project
from amsforge.bridges.config import parse_bridge_config
from amsforge.project_commands import _prepared,_artifacts
from amsforge.cdr_observations import render_cdr_observations
from amsforge.runtime.physical_time import time_record


@pytest.fixture
def observations(tmp_path):
    root=Path(__file__).resolve().parents[2]/'benchmarks/cdr'
    config=parse_bridge_config((root/'bridges.json').read_text(),'bridges.json')
    design,module,resolved=_prepared(load_project(root/'project.json'),config)
    artifacts=_artifacts(design,module,resolved)
    for name,text in artifacts.items():(tmp_path/name).write_text(text)
    origins=json.loads(artifacts['origin-map.json'])
    aliases={v['qualified']:v['symbol'] for v in origins['symbols']}
    records=[]
    for symbol,value,time in [('sliced_bit',0,0),('recovered_clock',0,0),
         ('stimulus_bit',1,0),('sliced_bit',1,1),('recovered_clock',1,1),
         ('recovered_data',1,1),('recovered_clock',0,2)]:
        # Pick the actual source assignment for non-bridge signals.
        from amsforge.ir.extended_validate import walk_nodes
        target=aliases['cdr_top.'+symbol]
        statement=next((n for n in walk_nodes(module.event_processes)
                        if hasattr(n,'target') and n.target.symbol==target),None)
        records.append(dict(target=target,value=value,time=time_record(Fraction(time,10**9)),
            statement_id=statement.id if statement else 'baseline',
            bridge_id=symbol if symbol in ('sliced_bit','recovered_clock') else None))
    (tmp_path/'assignments.ndjson').write_text(''.join(json.dumps(r)+'\n' for r in records))
    grid=[dict(time=time_record(Fraction(i,10**9)),voltage=.01*i) for i in range(4097)]
    (tmp_path/'cdr-grid-raw.ndjson').write_text(''.join(json.dumps(r)+'\n' for r in grid))
    return tmp_path,origins


def render(fixture):
    path,origins=fixture
    return render_cdr_observations(path,horizon=Fraction(4096,10**9),ui=Fraction(1,10**9),origins=origins)


def test_cdr_observations_are_complete_and_stable(observations):
    result=render(observations)
    assert result==render(observations)
    grid=[json.loads(line) for line in result['cdr-vctrl.ndjson'].splitlines()]
    assert len(grid)==4097
    assert grid[-1]['time']==time_record(Fraction(4096,10**9))
    events=[json.loads(line) for line in result['cdr-events.ndjson'].splitlines()]
    assert {r['signal'] for r in events}=={'input_data','sliced_data','recovered_data','recovered_clock','up','dn'}
    assert all(r['source_path'] and r['instance_path'] and r['origin_id'] for r in events)


@pytest.mark.parametrize('damage',['endpoint','duplicate_clock','nan','origin'])
def test_cdr_observations_reject_incomplete_evidence(observations,damage):
    path,origins=observations
    if damage=='origin':origins['origins']=[]
    elif damage=='duplicate_clock':
        p=path/'assignments.ndjson';rows=p.read_text().splitlines();rows.insert(2,rows[1]);p.write_text('\n'.join(rows)+'\n')
    else:
        p=path/'cdr-grid-raw.ndjson';rows=p.read_text().splitlines()
        if damage=='endpoint':rows.pop()
        else:rows[1]=json.dumps(dict(time=time_record(Fraction(1,10**9)),voltage=float('nan')))
        p.write_text('\n'.join(rows)+'\n')
    with pytest.raises(ValueError):render(observations)

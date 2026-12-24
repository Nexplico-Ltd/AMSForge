# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import hashlib
import json
from amsforge.cli import main
from tests.integration.test_project_probe_recording import inputs


def test_project_inspection_retains_every_write_and_saved_target(tmp_path,capsys):
    project,plan,policy=inputs(tmp_path)
    run=tmp_path/'run'
    assert main(['simulate','--event-engine','python','--project',str(project),'--probe-plan',str(plan),'--recording-policy',str(policy),'--until-tick','2','--output-dir',str(run)])==0
    before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in run.iterdir() if p.is_file()}
    capsys.readouterr()
    args=['probe','inspect','--run',str(run),'--format','json','--all']
    assert main(args)==0
    first=capsys.readouterr().out;data=json.loads(first)
    assert [r['observation']['value'] for r in data['timeline']]==[None,0,0,1,0]
    commits=data['timeline'][1:]
    assert all(r['assignment']['status']=='matched' for r in commits)
    assert all('target_identity' in r['assignment']['checked_fields'] for r in commits)
    assert all(r['source_statement']['span'] for r in commits)
    assert [r['observation']['phase'] for r in commits]==['active','active','nonblocking-update','active']
    project.unlink();project.with_name('source.vams').unlink()
    assert main(args)==0 and capsys.readouterr().out==first
    assert before=={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in run.iterdir() if p.is_file()}


def test_unselected_assignment_contradiction_is_not_hidden(tmp_path,capsys):
    from tests.integration.test_project_cli import fixture
    source='module top; integer x=0,y=0; initial begin x=1; y=2; end endmodule'
    project=fixture(tmp_path,source)
    config=tmp_path/'probes.json';plan=tmp_path/'plan.json';policy=tmp_path/'policy.json';run=tmp_path/'run'
    config.write_text(json.dumps({'schema_version':'1.0','probes':[{'select':'top.*','operation':'event_value'}]}))
    policy.write_text(json.dumps({'schema_version':'1.0','accepted_analog_samples':False}))
    assert main(['probe','validate','--project',str(project),'--config',str(config),'--output',str(plan)])==0
    assert main(['simulate','--event-engine','python','--project',str(project),'--probe-plan',str(plan),'--recording-policy',str(policy),'--output-dir',str(run)])==0
    assignments=run/'assignments.ndjson'
    rows=[json.loads(line) for line in assignments.read_text().splitlines()];rows[-1]['value']=99
    assignments.write_text(''.join(json.dumps(r)+'\n' for r in rows))
    capsys.readouterr()
    assert main(['probe','inspect','--run',str(run),'--signal','top.x','--limit','1'])==2
    captured=capsys.readouterr();assert captured.out=='' and 'mismatch' in captured.err

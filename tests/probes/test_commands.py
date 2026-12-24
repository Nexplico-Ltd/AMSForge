# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from pathlib import Path
import pytest
from amsforge.cli import main


def config_file(tmp_path,selector='top.x'):
    path=tmp_path/'probes.json'
    path.write_text(json.dumps({'schema_version':'1.0','probes':[{'select':selector,'operation':'event_value'}]}))
    return path


def test_probe_cli_inventory_validation_and_error_codes(make_context,tmp_path,capsys):
    context=make_context();project=context.design.sources[0].path.parent/'project.json'
    assert main(['probe','list','--project',str(project),'--format','json'])==0
    assert json.loads(capsys.readouterr().out)['signals'][0]['canonical_path']==['top','x']
    output=tmp_path/'plan.json'
    args=['probe','validate','--project',str(project),'--config',str(config_file(tmp_path)),'--format','json']
    assert main([*args,'--output',str(output)])==0
    assert json.loads(capsys.readouterr().out)['status']=='valid'
    assert main(args+['--previous-plan',str(output)])==0
    capsys.readouterr()
    config_file(tmp_path,'top.missing')
    assert main(args)==2
    assert json.loads(capsys.readouterr().out)['status']=='invalid'
    assert main(['probe','validate','--project',str(project),'--config',str(tmp_path/'absent'),'--format','json'])==1
    capsys.readouterr()
    assert main(['probe','list'])==2


def test_cli_pending_approval_flow(make_context,tmp_path,capsys):
    context=make_context();project=context.design.sources[0].path.parent/'project.json'
    config=config_file(tmp_path,'top.*')
    old=tmp_path/'old.json';pending=tmp_path/'pending.json';approval=tmp_path/'approval.json'
    args=['probe','validate','--project',str(project),'--config',str(config),'--format','json']
    assert main(args+['--output',str(old)])==0;capsys.readouterr()
    make_context('module top; integer x=0,y=0; initial begin x=1;y=2;end endmodule')
    assert main(args+['--previous-plan',str(old),'--output',str(pending)])==3
    data=json.loads(capsys.readouterr().out)
    token=data['pending_plan']['approval_token']
    assert main(['probe','approve','--plan',str(pending),'--token',token,'--output',str(approval)])==0
    capsys.readouterr()
    assert main(args+['--previous-plan',str(old),'--approval',str(approval)])==0
    assert json.loads(capsys.readouterr().out)['status']=='valid'


def test_atomic_artifact_publication_preserves_destinations(tmp_path,monkeypatch):
    from amsforge.probes.commands import publish_probe_artifact
    import amsforge.probes.commands as commands
    dest=tmp_path/'out.json';dest.write_text('existing')
    with pytest.raises(OSError):publish_probe_artifact(dest,'new')
    assert dest.read_text()=='existing'
    link=tmp_path/'link';link.symlink_to(dest)
    with pytest.raises(OSError):publish_probe_artifact(link,'new')
    fresh=tmp_path/'fresh'
    real_link=commands.os.link
    def race(source,target,**kwargs):
        Path(target).write_text('raced')
        return real_link(source,target,**kwargs)
    monkeypatch.setattr(commands.os,'link',race)
    with pytest.raises(OSError):publish_probe_artifact(fresh,'new')
    assert fresh.read_text()=='raced'
    assert not list(tmp_path.glob('.*.amsforge-probe-*'))


def test_cli_malformed_config_is_validation_failure(make_context,tmp_path,capsys):
    context=make_context();project=context.design.sources[0].path.parent/'project.json'
    config=tmp_path/'bad.yaml';config.write_text('schema_version: "1.0"\nprobes: []')
    assert main(['probe','validate','--project',str(project),'--config',str(config),'--format','json'])==2
    assert json.loads(capsys.readouterr().out)['diagnostics']


@pytest.mark.parametrize('failure', ['parent', 'write', 'publish'])
def test_atomic_artifact_failure_cleans_private_temporary(tmp_path,monkeypatch,failure):
    import amsforge.probes.commands as commands
    destination=tmp_path/'output.json'
    if failure=='parent':destination=tmp_path/'missing'/'output.json'
    else:
        def fail(*args,**kwargs):raise OSError('injected publication failure')
        monkeypatch.setattr(commands.os,'fsync' if failure=='write' else 'link',fail)
    with pytest.raises(OSError):commands.publish_probe_artifact(destination,'new')
    assert not destination.exists()
    assert not list(tmp_path.glob('.*.amsforge-probe-*'))


def test_cli_yaml_json_parity_without_simulation(make_context,tmp_path,capsys,monkeypatch):
    from amsforge.runtime import EventSession
    def forbidden(*args,**kwargs):raise AssertionError('observation validation must remain passive')
    monkeypatch.setattr(EventSession,'__init__',forbidden)
    context=make_context();project=context.design.sources[0].path.parent/'project.json'
    config=config_file(tmp_path)
    yaml=tmp_path/'probes.yaml'
    yaml.write_text('schema_version: "1.0"\nprobes:\n  - select: top.x\n    operation: event_value\n')
    fingerprints=[]
    for path in (config,yaml):
        assert main(['probe','validate','--project',str(project),'--config',str(path),'--format','json'])==0
        fingerprints.append(json.loads(capsys.readouterr().out)['probe_plan']['fingerprint'])
    assert fingerprints[0]==fingerprints[1]

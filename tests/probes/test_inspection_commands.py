# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import json
from pathlib import Path
import pytest
from amsforge.cli import main
from tests.probes.test_recording_reader import make_recording


def test_cli_json_text_filters_and_file(tmp_path,make_context,capsys):
    run,_=make_recording(tmp_path,make_context)
    base=['probe','inspect','--run',str(run)]
    assert main(base)==0
    assert 'coordinate | signal' in capsys.readouterr().out
    assert main(base+['--format','json','--signal','top.x','--signal','top.x','--from-tick','0','--to-tick','0','--all'])==0
    data=json.loads(capsys.readouterr().out)
    assert data['matched_count']==2 and len(data['timeline'])==2
    output=tmp_path/'inspection.json'
    assert main(base+['--format','json','--output',str(output),'--tick-period','.1','--from','0','--to','0'])==0
    assert capsys.readouterr().out=='' and json.loads(output.read_bytes())['time_unit']=='seconds'
    saved=output.read_bytes()
    assert main(base+['--output',str(output)])==1 and output.read_bytes()==saved
    capsys.readouterr()


@pytest.mark.parametrize('args',[
    ['--all','--limit','1'],['--limit','0'],['--tick-period','0'],['--format','html'],
    ['--from','-1'],['--from-tick','1','--to-tick','0'],['--from','0','--from-tick','0'],
    ['--signal','unknown'],['--from','0'],['--from-tick','true'],
])
def test_invalid_options_never_emit_result(tmp_path,make_context,capsys,args):
    run,_=make_recording(tmp_path,make_context)
    assert main(['probe','inspect','--run',str(run),*args])==2
    captured=capsys.readouterr()
    assert captured.out=='' and captured.err


def test_missing_mandatory_and_dangling_output(tmp_path,make_context,capsys):
    assert main(['probe','inspect','--run',str(tmp_path)])==2
    assert capsys.readouterr().out==''
    run,_=make_recording(tmp_path,make_context)
    output=tmp_path/'dangling';output.symlink_to(tmp_path/'absent')
    assert main(['probe','inspect','--run',str(run),'--output',str(output)])==1
    assert output.is_symlink()


@pytest.mark.parametrize('failure',['render','disk','change','interrupt'])
def test_failure_cleans_without_publication(tmp_path,make_context,monkeypatch,capsys,failure):
    from amsforge.probes.inspection import publish
    run,_=make_recording(tmp_path,make_context)
    original=publish.write_inspection
    roots=[]
    def render(prepared,stream,**kwargs):
        roots.append(prepared.inputs.root)
        original(prepared,stream,**kwargs)
        if failure=='change':(run/'probe-recording.json').write_bytes((run/'probe-recording.json').read_bytes()+b' ')
        elif failure=='interrupt':raise KeyboardInterrupt
        else:raise OSError('injected '+failure)
    monkeypatch.setattr(publish,'write_inspection',render)
    out=tmp_path/'output.json'
    args=['probe','inspect','--run',str(run),'--output',str(out)]
    if failure=='interrupt':
        with pytest.raises(KeyboardInterrupt):main(args)
    else:assert main(args)==(2 if failure=='change' else 1)
    assert not out.exists() and roots and all(not root.exists() for root in roots)
    assert not list(tmp_path.glob('.*.amsforge-inspection-*'))
    assert capsys.readouterr().out==''


def test_output_race_and_broken_pipe(tmp_path,make_context,monkeypatch,capsys):
    from amsforge.probes.inspection import publish
    run,_=make_recording(tmp_path,make_context);out=tmp_path/'output'
    link=publish.os.link
    def race(source,target,**kwargs):
        Path(target).write_text('raced');return link(source,target,**kwargs)
    monkeypatch.setattr(publish.os,'link',race)
    assert main(['probe','inspect','--run',str(run),'--output',str(out)])==1
    assert out.read_text()=='raced'
    assert not list(tmp_path.glob('.*.amsforge-inspection-*'))
    class Broken:
        def write(self,text):raise BrokenPipeError('closed consumer')
    from amsforge.probes.inspection.model import InspectionQuery
    with pytest.raises(BrokenPipeError):publish.publish_inspection(run,InspectionQuery(),format='json',output=None,stdout=Broken())

# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
import pytest
from tests.integration.cp_pll_containers import prepare


@pytest.mark.parametrize('launcher',('docker','podman'))
def test_installed_direct_fst_export(launcher,tmp_path):
    container=prepare(launcher,tmp_path)
    root=container.artifacts
    (root/'top.vams').write_text('module top; integer x; initial begin x=0; x<=1; #1 x=0; end endmodule\n')
    (root/'project.json').write_text(json.dumps({'schema_version':'1.0','top':'top','sources':['top.vams']}))
    (root/'probes.json').write_text(json.dumps({'schema_version':'1.0','probes':[{'select':'top.x','operation':'event_value'}]}))
    (root/'policy.json').write_text('{"schema_version":"1.0","accepted_analog_samples":false}')
    commands=[['probe','validate','--project','/artifacts/project.json','--config','/artifacts/probes.json','--output','/artifacts/plan.json'],
        ['simulate','--project','/artifacts/project.json','--event-engine','python','--probe-plan','/artifacts/plan.json','--recording-policy','/artifacts/policy.json','--until-tick','2','--output-dir','/artifacts/run']]
    for name in ('first','second'):
        commands.append(['probe','export','--run','/artifacts/run','--format','fst','--tick-period','0.1','--output-dir',f'/artifacts/{name}'])
    for command in commands:
        result=container.command(command)
        assert result.returncode==0,result.stdout+result.stderr
    assert (root/'first/waveforms.fst').read_bytes()==(root/'second/waveforms.fst').read_bytes()
    read=container.command(['/opt/amsforge/tools/fst/bin/amsforge-fst-read','/artifacts/first/waveforms.fst'],entrypoint='env')
    assert read.returncode==0,read.stderr
    rows=[json.loads(line) for line in read.stdout.splitlines()]
    assert [(r['time'],r['value']) for r in rows if r['kind']=='value']==[(0,'1'),(1,'0')]
    metadata=json.loads((root/'first/export.json').read_text())
    assert metadata['writer']['source']['commit']=='518618135dea24344fb5499132e1d0da2e80dd7a'

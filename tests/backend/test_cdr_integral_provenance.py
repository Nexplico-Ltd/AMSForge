# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Published integral state remains inspectable through source origins."""
import json
from pathlib import Path
from amsforge.cli import main
from amsforge.project import load_project
from amsforge.project_commands import publish_project_compile
from tests.backend.test_cdr_integral_lowering import build
from amsforge.backends.ngspice.lower import lower_ngspice


def test_compiled_cdr_records_integral_strategy(tmp_path):
    root=Path(__file__).resolve().parents[2]/'benchmarks/cdr'
    for name in ['a','b']:
        assert main(['compile','--project',str(root/'project.json'),'--bridges',str(root/'bridges.json'),
                     '--backend','ngspice','--output-dir',str(tmp_path/name)])==0
    for filename in ['model.va','origin-map.json','manifest.json']:
        assert (tmp_path/'a'/filename).read_bytes()==(tmp_path/'b'/filename).read_bytes()
    manifest=json.loads((tmp_path/'a/manifest.json').read_text())
    origin_map=json.loads((tmp_path/'a/origin-map.json').read_text())
    assert manifest['analog_integral_strategy']=='constant-frequency-split-integral-modulo-v2'
    assert manifest['generated_integrals']==origin_map['generated_integrals']
    origins={o['id']:o for o in manifest['origins']}
    for state in manifest['generated_integrals']:
        assert origins[state['origin_id']]['instance_path'][-1]=='oscillator'
        assert state['span']['path'].endswith('vco.vams')
        assert state['helper_name'] not in origin_map['backend_names']


def test_two_instances_map_helpers_to_correct_origins(tmp_path):
    ir=build(tmp_path,'module osc; real phase; analog begin phase=idtmod(1.0,0.6,1.0); end endmodule module top; osc a(); osc b(); endmodule')
    from amsforge.backends.ngspice.integral import integral_provenance
    metadata=integral_provenance(lower_ngspice(ir))
    origins={o.id:o.instance_path for o in ir.origins}
    assert [origins[s['origin_id']] for s in metadata['generated_integrals']]==[('top','a'),('top','b')]
    assert len({s['helper_name'] for s in metadata['generated_integrals']})==2


def test_nonintegral_project_keeps_existing_manifest_contract(tmp_path):
    build(tmp_path,'module top(p); inout p; electrical p; analog begin V(p)<+1.0; end endmodule')
    publish_project_compile(load_project(tmp_path/'project.json'),None,tmp_path/'out')
    for filename in ['manifest.json','origin-map.json']:
        record=json.loads((tmp_path/'out'/filename).read_text())
        assert 'analog_integral_strategy' not in record
        assert 'generated_integrals' not in record

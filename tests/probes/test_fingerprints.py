# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from amsforge.probes.model import ProbeRequest
import subprocess
import sys
import pytest


@pytest.mark.parametrize('before,after',[
    ('module top; integer x; initial x=1; endmodule','module top; real x; initial x=1; endmodule'),
    ('module child(i); input integer i; endmodule module top; integer x,y; child u(.i(x)); initial x=1; endmodule',
     'module child(i); input integer i; endmodule module top; integer x,y; child u(.i(y)); initial x=1; endmodule'),
    ('module child(i); input integer i; endmodule module top; integer x; child u(.i(x)); initial x=1; endmodule',
     'module child(i); output integer i; endmodule module top; integer x; child u(.i(x)); initial x=1; endmodule'),
])
def test_probe_relevant_semantic_changes_are_detected(make_context,before,after):
    from amsforge.probes.fingerprints import elaboration_fingerprint
    assert elaboration_fingerprint(make_context(before))!=elaboration_fingerprint(make_context(after))


def test_cross_process_fingerprint_reproducibility(make_context):
    from amsforge.probes.fingerprints import elaboration_fingerprint
    context=make_context()
    code='''from amsforge.project import load_project
from amsforge.elaboration import elaborate_project
from amsforge.ir.build_project import build_project_ir
from amsforge.probes.inventory import ProbeContext
from amsforge.probes.fingerprints import elaboration_fingerprint
import sys
d=elaborate_project(load_project(sys.argv[1]))
print(elaboration_fingerprint(ProbeContext(d,build_project_ir(d))))
'''
    path=context.design.sources[0].path.parent/'project.json'
    out=subprocess.check_output([sys.executable,'-c',code,str(path)],text=True)
    assert out.strip()==elaboration_fingerprint(context)


def test_backend_binding_changes_have_independent_fingerprint(mixed_context):
    from amsforge.probes.capability import build_probe_environment
    a=build_probe_environment(mixed_context,deck_bytes=b'N1 out af_instance\n')
    b=build_probe_environment(mixed_context,deck_bytes=b'N1 other af_instance\n')
    assert a.fingerprint!=b.fingerprint


def test_elaboration_hash_ignores_formatting_and_tracks_parameters(make_context):
    from amsforge.probes.fingerprints import elaboration_fingerprint
    a=make_context('module top; parameter integer p=1; integer x; initial x=p; endmodule')
    b=make_context('module top;\n parameter integer p=1;\n integer x; initial x=p; endmodule')
    c=make_context('module top; parameter integer p=2; integer x; initial x=p; endmodule')
    assert elaboration_fingerprint(a)==elaboration_fingerprint(b)
    assert elaboration_fingerprint(a)!=elaboration_fingerprint(c)


def test_plan_hash_ignores_source_order_and_retains_selection_policy(make_context):
    from .test_validation import validated
    a=validated(make_context(),(ProbeRequest('top.x','event_value'),ProbeRequest('top.x','event_value'))).probe_plan
    b=validated(make_context(),(ProbeRequest('top.x','event_value'),)).probe_plan
    c=validated(make_context(),(ProbeRequest('top.*','event_value'),)).probe_plan
    assert a.fingerprint==b.fingerprint and a.fingerprint!=c.fingerprint

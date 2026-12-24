# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Synthetic identity manifests; these fixtures never establish physical qualification."""
from copy import deepcopy
import os
from pathlib import Path
import sys
import pytest
from scripts.performance.native_comparison import contracts as c, storage as s


@pytest.fixture
def frozen_inputs(tmp_path, monkeypatch):
    from scripts.performance.native_comparison import freeze
    root=tmp_path/'inputs'; root.mkdir(); (root/'asset').write_text('frozen')
    inv=s.inventory(root)
    cases=[]
    for definition in c.case_definitions():
        values={k:None for k in c.FIELDS['case'].split()}
        values.update(definition,inputs=str(root),inventory=inv,fixture_inventory={},cli_args=['simulate'],
            production_seconds=90,cli_seconds=120,validation_seconds=1,scientific_files=['asset'],provenance_files=['manifest.json'])
        cases.append(c.record('case',**values))
    capture=c.record('capture',cases=cases,controls={},inventory={},dependencies={})
    cp=tmp_path/'capture.json'; s.write_new(cp,capture)
    executable=str(Path(sys.executable).resolve())
    execution=dict(python=executable,native_worker=executable,tools={'python':{'path':executable,'sha256':s.file_digest(executable)}},
        images={'docker':'sha256:'+'a'*64,'podman':'sha256:'+'b'*64},environment=dict(os.environ,OMP_NUM_THREADS='1'),
        packages=[],dependencies={},build={'source':'c'*64,'release':'d'*64},cache_policy='warm filesystem, no precompiled model reuse')
    ep=tmp_path/'execution.json'; s.write_new(ep,execution)
    pp=tmp_path/'prerequisites.json'; s.write_new(pp,{'stages':[]})
    # These are contract fixtures, not decoded scientific bundles or real runtime identities.
    monkeypatch.setattr(freeze,'validate_capture',lambda value: None)
    monkeypatch.setattr(freeze,'verify_execution',lambda value: freeze.verify_tools(value))
    return cp,ep,pp,execution

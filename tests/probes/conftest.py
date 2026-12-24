# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
import pytest
from pathlib import Path
from amsforge.project import load_project
from amsforge.elaboration import elaborate_project
from amsforge.ir.build_project import build_project_ir


@pytest.fixture
def make_context(tmp_path):
    def make(source='module top; integer x=0; initial x=1; endmodule', bridges=None):
        from amsforge.probes.inventory import ProbeContext
        (tmp_path / 'source.vams').write_text(source)
        path = tmp_path / 'project.json'
        path.write_text(json.dumps({'schema_version':'1.0','top':'top','sources':['source.vams']}))
        design = elaborate_project(load_project(path))
        module = build_project_ir(design, bridges, _analysis_only=bridges is None)
        return ProbeContext(design, module, bridges)
    return make


@pytest.fixture
def mixed_context(make_context):
    from amsforge.bridges.config import parse_bridge_config
    root=Path(__file__).parents[1]/'integration'/'fixtures'
    source=(root/'sampled_project.vams').read_text().replace('sampled_project','top')
    config=parse_bridge_config((root/'sampled_project.bridges.json').read_text().replace('sampled_project','top'),'bridges.json')
    return make_context(source,config)

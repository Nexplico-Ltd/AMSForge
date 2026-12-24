# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Captured source-cross project fixtures with explicit backend bindings."""
import json
from pathlib import Path

SOURCE = '''module top(clk);
output clk; electrical clk; integer count;
parameter real vth=0.9; real phase;
analog begin
 phase=idtmod(1e9,0.0,1.0);
 V(clk)<+1.8*phase;
 @(cross(V(clk)-vth,+1)) count=count+1;
end endmodule'''


def cross_config(target='top.clk'):
    return dict(schema_version='1.1', module='top', bridges=dict(a2d=[], d2a=[], sampled_real=[]),
        runtime=dict(tick_period_seconds=dict(numerator=1,denominator=10**12)),
        backends=dict(ngspice=dict(a2d=[],d2a=[],sampled_real=[],
            cross=[dict(target=target,node='clk',observation='model_output')],
            max_step_seconds=dict(numerator=1,denominator=10**12),wall_timeout_seconds=120)))


def cross_project(tmp_path: Path, *, source: str | None = None):
    (tmp_path/'source.vams').write_text(SOURCE if source is None else source)
    project=tmp_path/'project.json'
    project.write_text(json.dumps(dict(schema_version='1.0',top='top',sources=['source.vams'])))
    config=tmp_path/'bridges.json';config.write_text(json.dumps(cross_config()))
    deck=tmp_path/'testbench.cir'
    deck.write_text('Source cross fixture\npre_osdi model.osdi\n.model af_instance af_model\nN1 clk af_instance\n.tran 1p 4n\n.end\n')
    return project,config,deck

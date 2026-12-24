# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import json
from pathlib import Path
import pytest
from amsforge.cli import main
pytestmark=pytest.mark.rust_native


@pytest.mark.parametrize('source_text',[
    'module m; integer x; initial begin x=0; x<=1; #1 x=2; end endmodule',
    'module m; real r; initial begin r=-0.0; #1 r=0.1; r=r+0.2; end endmodule',
    'module m; integer x; initial begin x=0; #18446744073709551617 x=1; end endmodule',
])
def test_single_source_retains_legacy_event_key_order(tmp_path,source_text):
    source=tmp_path/'model.vams'
    source.write_text(source_text)
    for engine in ('python','rust'):
        assert main(['simulate',str(source),'--event-engine',engine,'--output-dir',str(tmp_path/engine)])==0
    for name in ('model.ir.json','events.ndjson','assignments.ndjson','state.json'):
        assert (tmp_path/'python'/name).read_bytes()==(tmp_path/'rust'/name).read_bytes(),name
    assert (tmp_path/'rust'/'events.ndjson').read_bytes().startswith(b'{"tick":0,"delta":0,"phase":')
    manifest=json.loads((tmp_path/'rust'/'manifest.json').read_bytes())
    assert manifest['event_engine']['engine']=='rust'
    assert 'event_engine' not in json.loads((tmp_path/'python'/'manifest.json').read_bytes())


def test_explicit_rust_never_falls_back_when_extension_missing(tmp_path,monkeypatch,capsys):
    import amsforge.runtime.rust_core.loader as loader
    def missing():raise loader.RustEngineError('install matching extension')
    monkeypatch.setattr(loader,'load_runtime',missing)
    source=tmp_path/'model.vams';source.write_text('module m; integer x; initial x=1; endmodule')
    assert main(['simulate',str(source),'--event-engine','rust','--output-dir',str(tmp_path/'run')])==1
    assert not (tmp_path/'run').exists()
    assert 'install' in capsys.readouterr().err


@pytest.mark.parametrize('option', [['--bridges','missing.json','--testbench','missing.cir','--until-tick','1'], ['--testbench','missing.cir']])
def test_rust_rejects_analog_or_mixed_selection(tmp_path,option):
    assert main(['simulate','missing.vams','--event-engine','rust',*option,'--output-dir',str(tmp_path/'run')])!=0
    assert not (tmp_path/'run').exists()

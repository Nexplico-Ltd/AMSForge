# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
import pytest
from amsforge.cli import main
from tests.backend.test_mixed_simulate import inputs


def test_mixed_ir_cli(tmp_path):
    source, bridges, deck = inputs(tmp_path)
    output = tmp_path / 'model.ir.json'
    assert main(['compile', str(source), '--bridges', str(bridges), '--emit-ir', str(output)]) == 0
    assert json.loads(output.read_text())['schema_version'] == '1.8'


def test_mixed_backend_cli(tmp_path):
    source, bridges, deck = inputs(tmp_path)
    output = tmp_path / 'build'
    command = ['compile', str(source), '--bridges', str(bridges), '--backend', 'ngspice', '--output-dir', str(output)]
    assert main(command) == 0
    assert sorted(p.name for p in output.iterdir()) == ['bridges.json', 'model.cir', 'model.ir.json', 'model.va']
    original = (output / 'model.va').read_bytes()
    assert main(command) != 0
    assert (output / 'model.va').read_bytes() == original


@pytest.mark.parametrize('options', [[], ['--until-tick', '1'], ['--testbench', 'deck.cir'], ['--until-tick', '-1']])
def test_mixed_requires_explicit_inputs(tmp_path, options):
    source, bridges, deck = inputs(tmp_path)
    assert main(['simulate', str(source), '--bridges', str(bridges), '--output-dir', str(tmp_path / 'run'), *options]) != 0
    assert not (tmp_path / 'run').exists()


def test_mixed_atomic_compile_failure(tmp_path, capsys):
    source, bridges, deck = inputs(tmp_path)
    output = tmp_path / 'ir.json'
    output.write_text('preserve')
    data = json.loads(bridges.read_text())
    data['bridges']['a2d'][0]['target'] = 'unknown'
    bridges.write_text(json.dumps(data))
    assert main(['compile', str(source), '--bridges', str(bridges), '--emit-ir', str(output)]) != 0
    assert output.read_text() == 'preserve'
    assert 'bridge' in capsys.readouterr().err.lower()

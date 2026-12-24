# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import hashlib
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]/'benchmarks/cdr'


def load(path):
    from amsforge.verification.inputs import load_cdr_run
    from amsforge.verification.reference import load_reference
    return load_cdr_run(path, load_reference(ROOT))


def test_optional_supervision_evidence_is_checked_offline(saved_run):
    path = saved_run / 'manifest.json'
    manifest = json.loads(path.read_text())
    digest = manifest['ngspice_shared_library_sha256']
    manifest['ngspice_thread_policy'] = {
        'schema_version': '1.0', 'command': 'set num_threads=1',
        'requested': 1, 'observed': 1,
        'setup_phase': 'before_osdi_and_circuit_load', 'library_sha256': digest,
        'omp_num_threads_environment': None,
    }
    budget = manifest['wall_timeout_seconds'] = 1800.
    manifest['execution_supervision'] = {
        'schema_version': '1.0', 'mode': 'process-group-worker',
        'deadline_seconds': budget, 'cleanup_reserve_seconds': min(5, .1 * budget),
        'wall_seconds': 1., 'parent_peak_rss_bytes': 100,
        'worker_peak_rss_bytes': 200, 'descendants_peak_rss_bytes': 0,
        'combined_peak_rss_bytes': 300, 'parent_peak_cpu_seconds': .1,
        'worker_peak_cpu_seconds': .2, 'combined_peak_cpu_seconds': .3,
        'descendants_reaped': True,
    }
    path.write_text(json.dumps(manifest))
    assert load(saved_run).manifest['ngspice_thread_policy']['observed'] == 1
    manifest['ngspice_thread_policy']['observed'] = 8
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='thread policy'):
        load(saved_run)


@pytest.mark.parametrize('damage', [None, 'unknown', 'hash', 'null'])
def test_optional_discontinuity_evidence_validated_offline(saved_run, discontinuity_evidence, damage):
    path = saved_run/'manifest.json'
    manifest = json.loads(path.read_bytes())
    block = discontinuity_evidence
    if damage == 'unknown': block['extra'] = True
    if damage == 'hash': block['library_sha256'] = 'd'*64
    if damage == 'null': block = None
    manifest['ngspice_discontinuity_capability'] = block
    path.write_text(json.dumps(manifest))
    if damage is not None:
        with pytest.raises(ValueError, match='discontinuity'): load(saved_run)
    else:
        assert load(saved_run).manifest['ngspice_discontinuity_capability'] == block


def test_saved_run_verifies_after_checkout_removal(saved_run):
    run=load(saved_run)
    assert len(run.vctrl)==4097
    assert len(run.events)>8000
    assert run.manifest['project_revision']=='a'*40
    assert all(hashlib.sha256(a.content).hexdigest()==a.sha256 for a in run.artifacts)


def test_original_and_resolved_bridge_evidence_checked(saved_run):
    assert (saved_run/'inputs/bridges.json').read_bytes() != (saved_run/'bridges.json').read_bytes()
    (saved_run/'bridges.json').write_text('{}')
    with pytest.raises(ValueError, match='bridge'):
        load(saved_run)


def test_rebuild_preserves_recorded_bridge_location_without_reading_it(saved_run):
    path=saved_run/'model.ir.json';raw=json.loads(path.read_bytes())
    for bridge in raw['bridges']:bridge['config_path']='/removed checkout 日本語/bridges.json'
    path.write_text(json.dumps(raw))
    assert len(load(saved_run).vctrl)==4097


def test_inputs_read_once(saved_run):
    run=load(saved_run)
    previous=run.events[0].copy()
    (saved_run/'cdr-events.ndjson').write_text('changed after capture')
    assert run.events[0]==previous
    assert next(a for a in run.artifacts if a.name=='cdr-events.ndjson').content.startswith(b'{')


def test_capture_reads_each_file_once_even_when_disk_changes(saved_run,monkeypatch):
    original=Path.read_bytes
    counts={}
    def reading(path):
        content=original(path)
        if path.is_relative_to(saved_run):
            counts[path]=counts.get(path,0)+1
            if path.name=='cdr-events.ndjson':path.write_text('changed during verification')
        return content
    monkeypatch.setattr(Path,'read_bytes',reading)
    run=load(saved_run)
    assert len(run.events)>8000
    assert all(count==1 for count in counts.values())


def test_known_but_wrong_signal_origin_is_rejected(saved_run):
    manifest=json.loads((saved_run/'manifest.json').read_bytes())
    origins=json.loads((saved_run/'origin-map.json').read_bytes())['origins']
    rows=[json.loads(line) for line in (saved_run/'cdr-events.ndjson').read_bytes().splitlines()]
    wrong=next(o for o in origins if o['original_symbol']=='data_voltage')
    rows[0].update(origin_id=wrong['id'],instance_path=wrong['instance_path'],source_path=wrong['declaration_span']['path'])
    content=b''.join((json.dumps(row)+'\n').encode() for row in rows)
    (saved_run/'cdr-events.ndjson').write_bytes(content)
    manifest['cdr_observations']['cdr-events.ndjson']=hashlib.sha256(content).hexdigest()
    (saved_run/'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError,match='origin'):load(saved_run)


@pytest.mark.parametrize('damage', ['observation','origin','metadata','schema','legacy','traversal','symlink','deck','storage_type'])
def test_run_rejects_inconsistent_evidence(saved_run, damage):
    manifest_path=saved_run/'manifest.json';manifest=json.loads(manifest_path.read_bytes())
    if damage=='observation':(saved_run/'cdr-vctrl.ndjson').write_text('{}\n')
    elif damage=='origin':(saved_run/'origin-map.json').write_text('{}')
    elif damage=='metadata':manifest['image_digest']='unavailable: host execution'
    elif damage=='storage_type':manifest['ngspice_storage_capability']='invalid'
    elif damage=='schema':manifest['ir_schema_version']='1.10'
    elif damage=='legacy':manifest.pop('cdr_input_evidence')
    elif damage=='traversal':manifest['cdr_input_evidence']['artifacts']['../escape']='a'*64
    elif damage=='symlink':
        target=saved_run/'inputs/project.json';content=target.read_bytes();target.unlink()
        outside=saved_run.parent/'external-project.json';outside.write_bytes(content);target.symlink_to(outside)
    elif damage=='deck':(saved_run/'testbench.cir').write_text('different deck')
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError):load(saved_run)


def test_profiled_saved_run_relocates_without_original_inputs(profiled_saved_run,tmp_path,monkeypatch):
    import shutil
    moved=tmp_path/'moved';shutil.move(str(profiled_saved_run),moved)
    monkeypatch.setattr('subprocess.run',lambda *a,**k:pytest.fail('saved-run verification started a tool'))
    run=load(moved)
    assert run.manifest['ngspice_solver']['observed_options']==dict(reltol=1e-6,abstol=1e-12,vntol=1e-9)
    assert {'ngspice-runtime.cir','ngspice-solver-options.txt','inputs/solver-profile.json'} <= {a.name for a in run.artifacts}


@pytest.mark.parametrize('damage',['step','storage','precision','listing','missing','block','orphan','unsupported'])
def test_solver_evidence_rejects_coherent_runtime_tampering(profiled_saved_run,damage):
    root=profiled_saved_run;path=root/'manifest.json';manifest=json.loads(path.read_bytes())
    name='ngspice-runtime.cir'
    if damage=='step':(root/name).write_bytes((root/name).read_bytes().replace(b'9.9999999999999998e-13',b'2e-12'))
    elif damage=='storage':(root/name).write_bytes((root/name).read_bytes().replace(b'.save none',b'.save all'))
    elif damage=='precision':(root/name).write_bytes((root/name).read_bytes().replace(b'9.9999999999999995e-07',b'1e-3'))
    elif damage=='listing':
        name='ngspice-solver-options.txt';(root/name).write_bytes((root/name).read_bytes().replace(b'1e-6',b'1e-3'))
    elif damage=='missing':(root/name).unlink()
    elif damage=='block':manifest['ngspice_solver']=[]
    elif damage=='orphan':del manifest['ngspice_solver']
    else:
        from amsforge.backends.ngspice.solver_evidence import build_solver_evidence
        from amsforge.backends.ngspice.solver_profile import parse_solver_profile
        from amsforge.backends.ngspice.runtime_deck import prepare_runtime_deck
        from fractions import Fraction
        raw=(root/'inputs/solver-profile.json').read_bytes().replace(b'1e-06',b'2e-06')
        block,artifacts=build_solver_evidence(raw,prepare_runtime_deck((root/'inputs/testbench.cir').read_bytes(),max_step_seconds=Fraction(1,10**12),save_none=True,precision=parse_solver_profile(raw)),b'stdout reltol = 2e-6\nstdout abstol = 1e-12\nstdout vntol = 1e-9\n')
        for n,content in artifacts.items():(root/n).write_bytes(content)
        manifest['ngspice_solver']=block
        manifest['cdr_input_evidence']['artifacts']['inputs/solver-profile.json']=block['artifacts']['inputs/solver-profile.json']
    if damage in ('step','storage','precision','listing'):
        manifest['ngspice_solver']['artifacts'][name]=hashlib.sha256((root/name).read_bytes()).hexdigest()
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError):load(root)


@pytest.mark.parametrize('damage', [None, 'node', 'threshold'])
def test_saved_crossing_evidence_checked_against_captured_endpoints(saved_run, damage):
    from tests.backend.crossing_evidence import evidence
    path=saved_run/'manifest.json';manifest=json.loads(path.read_text())
    block=evidence()
    if damage=='node':block['endpoints'][0]['node']='phase'
    if damage=='threshold':block['endpoints'][0]['threshold_volts']=1.
    manifest['ngspice_crossing_refinement']=block;path.write_text(json.dumps(manifest))
    if damage:
        with pytest.raises(ValueError, match='crossing'):load(saved_run)
    else:assert load(saved_run).manifest['ngspice_crossing_refinement']==block


def test_legacy_integral_strategy_remains_readable(saved_run):
    manifest_path=saved_run/'manifest.json';origins_path=saved_run/'origin-map.json'
    manifest=json.loads(manifest_path.read_text());origins=json.loads(origins_path.read_text())
    for value in (manifest,origins):
        value['analog_integral_strategy']='zero-origin-integral-modulo-v1'
        value['generated_integrals'][0].pop('constant_frequency_ir_expr_id',None)
    manifest_path.write_text(json.dumps(manifest));origins_path.write_text(json.dumps(origins))
    assert load(saved_run).manifest['analog_integral_strategy']=='zero-origin-integral-modulo-v1'


def test_conditioned_integral_evidence_must_bind_the_actual_constant_operand(saved_run):
    assert load(saved_run).manifest['analog_integral_strategy']=='constant-frequency-split-integral-modulo-v2'
    for name in ('manifest.json','origin-map.json'):
        path=saved_run/name;value=json.loads(path.read_text())
        value['generated_integrals'][0]['constant_frequency_ir_expr_id']='unknown-expression'
        path.write_text(json.dumps(value))
    with pytest.raises(ValueError,match='integral'):load(saved_run)

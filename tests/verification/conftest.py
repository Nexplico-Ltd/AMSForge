# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Golden-derived observations: a synthetic oracle fixture, not physical evidence."""
import hashlib
import json
from pathlib import Path
import shutil

import pytest

from amsforge.bridges.config import parse_bridge_config
from amsforge.cdr_evidence import capture_cdr_inputs
from amsforge.project import load_project
from amsforge.project_commands import _prepared, _artifacts, _manifest

ROOT = Path(__file__).resolve().parents[2]/'benchmarks/cdr'


@pytest.fixture
def discontinuity_evidence(tmp_path):
    from tests.backend.test_ngspice_discontinuity import fixture
    from amsforge.backends.ngspice.discontinuity import verify_discontinuity_capability
    library, _, _ = fixture(tmp_path)
    value = verify_discontinuity_capability(library)
    value['library_sha256'] = 'c'*64
    library.unlink()
    return value


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


def ndjson(rows):
    return b''.join(encoded(row) for row in rows)


@pytest.fixture(scope='session')
def synthetic_run(tmp_path_factory):
    root = tmp_path_factory.mktemp('cdr-synthetic')
    project = load_project(ROOT/'project.json')
    bridge = (ROOT/'bridges.json').read_bytes()
    deck = (ROOT/'testbench.cir').read_bytes()
    design, module, resolved = _prepared(project, parse_bridge_config(bridge.decode(), 'bridges.json'))
    artifacts = {k: v.encode() for k, v in _artifacts(design, module, resolved).items()}
    artifacts.update(capture_cdr_inputs(project, bridge_bytes=bridge, deck_bytes=deck, policy_bytes=None))
    origins = json.loads(artifacts['origin-map.json'])
    aliases = {r['qualified']: r['symbol'] for r in origins['symbols']}
    by_symbol = {d.name: d.origin_id for d in module.declarations}
    by_origin = {o['id']: o for o in origins['origins']}
    names = dict(input_data='stimulus_bit', sliced_data='sliced_bit', recovered_clock='recovered_clock',
                 recovered_data='recovered_data', up='up', dn='dn')
    def event(row, operation):
        oid = by_symbol[aliases['cdr_top.'+names[row['signal']]]]
        origin = by_origin[oid]
        return {**row, 'operation': operation, 'origin_id': oid,
                'instance_path': origin['instance_path'], 'source_path': origin['declaration_span']['path']}
    golden = json.loads((ROOT/'reference/golden/nominal.json').read_bytes())
    rows = [event(dict(signal=name, value=0, time=dict(numerator=0, denominator=1)), 'initializer')
            for name in names]
    levels = {name: 0 for name in names}
    for row in golden['events']:
        name = row['signal']
        if name == 'recovered_data' or levels[name] != row['value']:
            rows.append(event(row, 'assignment'))
        levels[name] = row['value']
    artifacts['cdr-events.ndjson'] = ndjson(rows)
    artifacts['cdr-vctrl.ndjson'] = ndjson(dict(time=r['time'], vctrl_volts=r['control']) for r in golden['waveforms'])
    artifacts['testbench.cir'] = deck
    manifest = _manifest(project, design, module, status='completed', config_bytes=bridge, deck_bytes=deck)
    manifest.update(openvaf='OpenVAF 23.5.0', ngspice='ngspice-44.2', project_revision='a'*40,
                    runtime_profile='amsforge-ci', base_image='synthetic fixture', image_digest='sha256:'+'b'*64,
                    until_tick=4096000000, until_seconds=dict(numerator=64, denominator=15625000),
                    tick_period_seconds=dict(numerator=1, denominator=10**15),
                    event_time_tolerance_seconds=dict(numerator=0, denominator=1),
                    max_step_seconds=dict(numerator=1, denominator=10**12),
                    cdr_observation_ui_seconds=dict(numerator=1, denominator=10**9),
                    ngspice_shared_library_sha256='c'*64,
                    ngspice_storage_capability=dict(capability='circuit-scoped-save-none-v2', library_sha256='c'*64),
                    analog_integral_strategy=origins['analog_integral_strategy'], generated_integrals=origins['generated_integrals'],
                    cdr_input_evidence=dict(schema_version='1.0', artifacts={k:hashlib.sha256(v).hexdigest() for k,v in artifacts.items() if k.startswith('inputs/')}),
                    cdr_observations={k:hashlib.sha256(artifacts[k]).hexdigest() for k in ('cdr-events.ndjson','cdr-vctrl.ndjson')})
    artifacts['manifest.json'] = encoded(manifest)
    for name, content in artifacts.items():
        path = root/name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(content)
    return root


@pytest.fixture
def saved_run(synthetic_run, tmp_path):
    destination = tmp_path/'saved run 日本語'
    shutil.copytree(synthetic_run, destination)
    return destination


@pytest.fixture
def reference_copy(tmp_path):
    destination = tmp_path/'reference'
    shutil.copytree(ROOT, destination)
    return destination


@pytest.fixture(scope='session')
def verification_value(synthetic_run):
    from amsforge.verification.inputs import load_cdr_run
    from amsforge.verification.reference import load_reference
    from amsforge.verification.identity import verifier_identity
    from amsforge.verification.measure import measure_cdr_run
    from amsforge.verification.compare import compare_cdr
    from amsforge.verification.result import build_verification
    reference=load_reference(ROOT);run=load_cdr_run(synthetic_run,reference)
    measurements=measure_cdr_run(run,reference)
    return build_verification(run,reference,measurements,compare_cdr(measurements,reference),verifier_identity())


@pytest.fixture
def profiled_saved_run(saved_run):
    """Synthetic solver listing; this fixture is not physical evidence."""
    from amsforge.backends.ngspice.solver_evidence import build_solver_evidence
    from amsforge.backends.ngspice.solver_profile import parse_solver_profile
    from amsforge.backends.ngspice.runtime_deck import prepare_runtime_deck
    from fractions import Fraction
    raw=(ROOT/'execution/solver-nominal.json').read_bytes()
    deck=prepare_runtime_deck((saved_run/'inputs/testbench.cir').read_bytes(),max_step_seconds=Fraction(1,10**12),save_none=True,precision=parse_solver_profile(raw))
    block,artifacts=build_solver_evidence(raw,deck,b'stdout reltol = 1e-6\nstdout abstol = 1e-12\nstdout vntol = 1e-9\n')
    for name,content in artifacts.items():(saved_run/name).write_bytes(content)
    manifest=json.loads((saved_run/'manifest.json').read_bytes())
    manifest['ngspice_solver']=block
    manifest['cdr_input_evidence']['artifacts']['inputs/solver-profile.json']=block['artifacts']['inputs/solver-profile.json']
    (saved_run/'manifest.json').write_bytes(encoded(manifest))
    return saved_run

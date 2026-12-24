# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Small qualification orchestration tests; no simulator or build is launched."""
from dataclasses import asdict
import importlib
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest


def helper():
    try:
        return importlib.import_module('tests.backend.native_cp_pll_acceptance')
    except ModuleNotFoundError as exc:
        pytest.fail(f'qualification helper is not implemented: {exc}')


@pytest.fixture
def root(tmp_path):
    source = Path(__file__).resolve().parents[2] / 'benchmarks/cp_pll'
    target = tmp_path / 'benchmark'
    shutil.copytree(source, target)
    from tests.cp_pll_workspace import sources_for_tests
    staged = sources_for_tests()
    # Respect ADR-027: only explicitly configured frozen inputs are copied.
    inventory = json.loads((source / 'external_sources.json').read_text())['files']
    for name in inventory:
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(staged / name, path)
    return target


def prepared(root, tmp_path, step=10):
    return helper().prepare_case(step, root=root, artifacts=tmp_path / 'artifacts',
                                 output=tmp_path / f'prepared-{step}')


def native_identity(path):
    from amsforge.runtime.rust_core.native_worker import NativeWorkerIdentity
    return NativeWorkerIdentity(Path(path), {}, {})


def measurement(**changes):
    from amsforge.performance.model import Metric
    rss = asdict(Metric(100_000_000, 'bytes', 'linux-procfs-sampling',
                        'process tree', 'partial', 'Sampled concurrent sum.'))
    result = dict(attempt_id='test-attempt', exit_code=0, timed_out=False, cancelled=False, descendant_failure=False,
                  cleanup_verified=True, process_id=123, wall_seconds=1799.0,
                  resource_samples=5, log_truncated_bytes=0,
                  metrics={'sampled_tree_rss_bytes': rss})
    result.update(changes)
    return result


def test_prepare_captures_exact_bundle_and_fixed_logical_paths(root, tmp_path):
    h = helper()
    path = prepared(root, tmp_path)
    meta = json.loads(path.read_text())
    from amsforge.prepared_mixed.prepare import read_prepared_bundle
    bundle = read_prepared_bundle(Path(meta['bundle']))
    assert bundle.job.until_tick == 40_000_000_000
    assert meta['event_engine'] == 'rust'
    assert bundle.job.config_path == tmp_path / 'artifacts/runtime.bridges.json'
    assert bundle.job.deck_path == tmp_path / 'artifacts/runtime.cir'
    assert bundle.job.policy_bytes == (root / 'closed_loop_policy.json').read_bytes()
    assert bundle.job.solver_profile_bytes is None
    assert b'.tran 10e-12 4e-5 0 10e-12' in bundle.job.deck_bytes
    original = Path(meta['bundle']).read_bytes()
    with pytest.raises(FileExistsError):
        h.prepare_case(10, root=root, artifacts=tmp_path / 'artifacts', output=path.parent)
    assert Path(meta['bundle']).read_bytes() == original
    refined = h.prepare_case(2, root=root, artifacts=tmp_path / 'artifacts', output=tmp_path / 'refined')
    refmeta = json.loads(refined.read_text())
    refbundle = read_prepared_bundle(Path(refmeta['bundle']))
    assert refbundle.job.config_path == bundle.job.config_path
    assert b'.tran 2e-12 4e-5 0 2e-12' in refbundle.job.deck_bytes
    assert refbundle.backend.wall_timeout_seconds == 1800


@pytest.mark.parametrize('step', [0, 1, 20, True])
def test_prepare_rejects_unapproved_steps_before_creating_outputs(root, tmp_path, step):
    with pytest.raises(ValueError, match='step'):
        prepared(root, tmp_path, step)
    assert not (tmp_path / 'artifacts').exists()


def test_prepare_refuses_changed_policy_and_external_sources(root, tmp_path):
    h = helper()
    policy = root / 'closed_loop_policy.json'
    policy.write_text(policy.read_text().replace('1800', '1801'))
    with pytest.raises(ValueError, match='frozen'):
        prepared(root, tmp_path)
    shutil.copyfile(Path(__file__).parents[2] / 'benchmarks/cp_pll/closed_loop_policy.json', policy)
    (root / 'adapted/vco.vams').write_text('changed')
    with pytest.raises(ValueError, match='hash mismatch'):
        h.prepare_case(10, root=root, artifacts=tmp_path / 'artifacts', output=tmp_path / 'other')


@pytest.mark.parametrize('boundary', ['worker', 'cli'])
def test_run_uses_separate_fresh_process_and_preserves_raw_failure(root, tmp_path, monkeypatch, boundary):
    h = helper()
    case = prepared(root, tmp_path)
    from scripts.performance import runner
    seen = {}
    def execute(argv, directory, **kwargs):
        seen.update(argv=argv, **kwargs)
        if boundary == 'worker':
            import os
            os.fstat(kwargs['pass_fds'][0])
        return measurement(exit_code=7)
    monkeypatch.setattr(runner, 'execute', execute)
    monkeypatch.setattr(h, '_snapshot', lambda p: native_identity(p))
    output = tmp_path / boundary
    report = h.run_case(case, boundary=boundary, output=output, native_worker='/native', python='/python')
    assert report['status'] == 'failed'
    raw = json.loads((output / 'measurement.json').read_text())
    assert raw['exit_code'] == 7 and raw['wall_seconds'] == 1799
    assert seen['timeout'] == 1800 and seen['interval'] == .01
    if boundary == 'worker':
        assert seen['argv'][:2] == ['/native', 'run']
        assert '--supervisor-fd' in seen['argv']
    else:
        assert seen['argv'][:3] == ['/python', '-B', '-c']
        assert seen['argv'][4] == str(output / 'parent-memory.json')
        assert seen['argv'][seen['argv'].index('--cosim-backend') + 1] == 'rust-native'
        assert seen['argv'][seen['argv'].index('--until-tick') + 1] == '40000000000'
    with pytest.raises(FileExistsError):
        h.run_case(case, boundary=boundary, output=output, native_worker='/native')


def test_cleanup_exception_is_retained_and_cannot_verify(root, tmp_path, monkeypatch):
    h = helper()
    case = prepared(root, tmp_path)
    from scripts.performance import runner
    def fail(*a, **kw):
        raise runner.CleanupError('descendant remained alive')
    monkeypatch.setattr(runner, 'execute', fail)
    monkeypatch.setattr(h, '_snapshot', lambda p: native_identity(p))
    report = h.run_case(case, boundary='worker', output=tmp_path / 'run', native_worker='/native')
    assert report['status'] == 'failed'
    assert 'descendant remained alive' in report['error']
    assert json.loads((tmp_path / 'run/measurement.json').read_text())['status'] == 'failed'


@pytest.mark.parametrize('damage', [
    {'resource_samples': 0}, {'wall_seconds': 1800.1}, {'timed_out': True},
    {'cancelled': True}, {'cleanup_verified': False}, {'descendant_failure': True},
    {'exit_code': 1}, {'wall_seconds': True}, {'metrics': {}},
])
def test_verify_never_accepts_missing_resources_or_process_failure(root, tmp_path, damage):
    h = helper()
    case = prepared(root, tmp_path)
    output = tmp_path / 'external'
    output.mkdir()
    raw = output / 'measurement.json'
    raw.write_text(json.dumps(measurement(**damage)))
    report = h.verify_case(case, boundary='worker', output=output, native_worker='/absent')
    assert report['status'] == 'failed'
    assert (output / 'acceptance.json').exists()
    assert report.get('trace_sha256') is None


def test_nominal_rss_limit_is_concurrent_tree_and_refinement_is_not_capped(root, tmp_path, monkeypatch):
    h = helper()
    case = prepared(root, tmp_path)
    raw = measurement()
    raw['metrics']['sampled_tree_rss_bytes']['value'] = 536_870_913
    output = tmp_path / 'large'
    output.mkdir()
    (output / 'measurement.json').write_text(json.dumps(raw))
    report = h.verify_case(case, boundary='worker', output=output, native_worker='/absent')
    assert report['status'] == 'failed' and 'RSS' in report['error']
    # Resource policy is exercised without running scientific/native checks.
    assert h._check_measurement(raw, step_ps=2, boundary='worker')['peak_rss_bytes'] == 536_870_913
    raw['metrics']['sampled_tree_rss_bytes']['value'] = 536_870_912
    assert h._check_measurement(raw, step_ps=10, boundary='worker')['peak_rss_bytes'] == 536_870_912


@pytest.mark.parametrize(('boundary', 'mismatched_source', 'sealed_damage'), [
    ('worker', False, None), ('cli', False, None), ('cli', True, None),
    ('cli', False, 'deck'), ('cli', False, 'missing'), ('cli', False, 'bundle')])
def test_worker_verification_uses_snapshot_bundle_and_separate_budget(root, tmp_path, monkeypatch, boundary, mismatched_source, sealed_damage):
    h = helper()
    case = prepared(root, tmp_path)
    output = tmp_path / 'worker'
    output.mkdir()
    (output / 'measurement.json').write_text(json.dumps(measurement()))
    (output / 'parent-memory.json').write_text('{"parent_python_peak_rss_bytes": 40000000}')
    result = output / 'simulation'
    result.mkdir()
    meta = json.loads(case.read_text())
    manifest = dict(status='completed', until_tick=40_000_000_000,
                    numerical_policy_sha256=h.digest(root / 'closed_loop_policy.json'),
                    bridges_sha256=meta['config_sha256'], testbench_sha256=meta['deck_sha256'],
                    cosim_backend={'kind': 'rust-native', 'prepared_bundle_sha256': 'c' * 64},
                    event_engine={'implementation': 'native-worker'},
                    execution_supervision=dict(mode='process-group-worker', combined_peak_rss_bytes=100_000_000,
                                               parent_peak_rss_bytes=40_000_000, descendants_reaped=True,
                                               deadline_seconds=1800, wall_seconds=1798))
    from amsforge.project import load_project
    project = load_project(root / 'pll.project.json')
    manifest.update(project_path=str(project.manifest_path), project_sha256=project.manifest_sha256,
                    sources=[dict(path=str(s.path), sha256=s.sha256) for s in project.sources])
    if mismatched_source:
        manifest['sources'][0]['sha256'] = '0' * 64
    (result / 'manifest.json').write_text(json.dumps(manifest))
    for name in h.TRACE_FILES + h.CANONICAL_FILES:
        (result / name).write_text(name)
    from amsforge import project_job_publish
    calls = {}
    from amsforge.runtime.rust_core.native_worker import NativeWorkerIdentity
    selected = NativeWorkerIdentity(Path('/native'), {'implementation': 'native-worker'}, {})
    monkeypatch.setattr(h, '_snapshot', lambda p: selected)
    def validate(job, outcome, result, record, **kwargs):
        calls.update(job=job, outcome=outcome, kwargs=kwargs)
    monkeypatch.setattr(project_job_publish, 'validate_worker_result', validate)
    def validate_cli(manifest, result, actual, selected, prepared_digest):
        calls.update(cli_selected=selected, cli_digest=prepared_digest)
    monkeypatch.setattr(project_job_publish, '_validate_native_identity', validate_cli)
    (result / 'native-build-identity.json').write_text('{}')
    (result / 'testbench.cir').write_text('captured deck')
    (output / 'terminal.json').write_text('{}')
    if boundary == 'cli':
        h.seal_case_output(output, attempt_id='test-attempt')
    if sealed_damage == 'deck':
        (result / 'testbench.cir').write_text('changed')
    elif sealed_damage == 'missing':
        (result / 'state.json').unlink()
    elif sealed_damage == 'bundle':
        manifest['cosim_backend']['prepared_bundle_sha256'] = 'd' * 64
        (result / 'manifest.json').write_text(json.dumps(manifest))
    sealed_inventory = {str(p.relative_to(result)): p.read_bytes() for p in result.rglob('*') if p.is_file()}
    checked = []
    def normalize(view):
        for name in ('origin-map.json', 'assignments.ndjson', 'voltages.ndjson'):
            assert (view / name).read_bytes() == (result / name).read_bytes()
        (view / 'edges-normalized.ndjson').write_text('normalized edges')
        (view / 'voltages-normalized.ndjson').write_text('normalized voltages')
    def correlate(edges, volts, policy):
        assert edges.parent == output / 'verification'
        assert volts.parent == output / 'verification'
        checked.append((edges.name, volts.name, policy['loop']['wall_timeout_seconds']))
        return {'measurements': {'locked': True}}
    monkeypatch.setattr(h, '_reference_checks', lambda root: SimpleNamespace(
        normalize=normalize, correlate=correlate))
    import time
    start = time.monotonic()
    report = h.verify_case(case, boundary=boundary, output=output, native_worker='/native', validation_seconds=3)
    assert {str(p.relative_to(result)): p.read_bytes() for p in result.rglob('*') if p.is_file()} == sealed_inventory
    if sealed_damage:
        assert report['status'] == 'failed', report
        assert 'sealed' in report['error']
        return
    if mismatched_source:
        assert report['status'] == 'failed', report
        assert 'input identity' in report['error']
        return
    assert report['status'] == 'accepted', report
    assert report['resources']['scope'] == (
        'native worker and descendants; excludes verifier and container overhead' if boundary == 'worker'
        else 'public CLI Python parent, worker and descendants')
    assert report['resources']['container_peak_memory_bytes'] is None
    if boundary == 'worker':
        assert calls['kwargs']['native_identity'] is selected
        assert calls['kwargs']['prepared_bundle_sha256'] == h.digest(Path(meta['bundle']))
        assert start < calls['outcome'].deadline_monotonic <= start + 4
    else:
        assert calls['cli_selected'] is selected
        assert calls['cli_digest'] == 'c' * 64
    assert checked == [('edges-normalized.ndjson', 'voltages-normalized.ndjson', 1800)]
    assert set(report['trace_sha256']) == set(h.TRACE_FILES)
    assert {str(p.relative_to(result)): p.read_bytes() for p in result.rglob('*') if p.is_file()} == sealed_inventory
    assert report['verification'] == str(output / 'verification')
    assert report['normalized_sha256'] == {n: h.digest(output / 'verification' / n)
                                          for n in ('edges-normalized.ndjson', 'voltages-normalized.ndjson')}


def test_validation_budget_interrupts_slow_independent_checks(tmp_path):
    h = helper()
    import time
    with pytest.raises(TimeoutError, match='validation'):
        with h._validation_budget(.02):
            time.sleep(.1)


def test_compare_requires_accepted_nominal_repeats_and_refinement(tmp_path, monkeypatch):
    h = helper()
    paths = []
    (tmp_path / 'closed_loop_policy.json').write_text('{}')
    for i, step in enumerate((10, 10, 2)):
        path = tmp_path / str(i)
        path.mkdir()
        for name in h.TRACE_FILES + h.CANONICAL_FILES:
            (path / name).write_text(name)
        view = path / 'verification'
        view.mkdir()
        for name in ('edges-normalized.ndjson', 'voltages-normalized.ndjson'):
            (view / name).write_text(name)
        (path / 'manifest.json').write_text('{}')
        (path / 'measurement.json').write_text('{}')
        report = dict(status='accepted', step_ps=step, boundary='worker', root=str(tmp_path),
                      attempt_id=f'attempt-{i}', native_identity={'engine': {}, 'build': {}},
                      evidence_sha256={str(path / n): h.digest(path / n) for n in ('manifest.json','measurement.json')},
                      verification=str(view), normalized_sha256={n: h.digest(view / n) for n in
                          ('edges-normalized.ndjson', 'voltages-normalized.ndjson')},
                      policy_sha256=h.digest(tmp_path / 'closed_loop_policy.json'), canonical_sha256={n: h.digest(path / n) for n in h.CANONICAL_FILES},
                      trace_sha256={n: h.digest(path / n) for n in h.TRACE_FILES}, result=str(path))
        (path / 'acceptance.json').write_text(json.dumps(report))
        paths.append(path)
    (tmp_path / 'closed_loop_policy.json').write_text('{}')
    seen = []
    monkeypatch.setattr(h, '_reference_checks', lambda root: SimpleNamespace(
        compare_runs=lambda a, b, p: seen.append((a, b)) or {'maximum_voltage_change_volts': 0}))
    report = h.compare_cases(*paths)
    assert report['status'] == 'accepted'
    assert seen == [(paths[0] / 'verification', paths[2] / 'verification')]
    damaged = json.loads((paths[1] / 'acceptance.json').read_text())
    damaged['trace_sha256']['assignments.ndjson'] = 'different'
    (paths[1] / 'acceptance.json').write_text(json.dumps(damaged))
    with pytest.raises(ValueError, match='repeat'):
        h.compare_cases(*paths)


def test_prepare_refuses_changed_base_deck(root, tmp_path):
    h = helper()
    deck = root / 'pll.cir'
    deck.write_text(deck.read_text().replace('reltol=1e-6', 'reltol=1e-3'))
    with pytest.raises(ValueError, match='frozen'):
        prepared(root, tmp_path)


def test_process_evidence_cannot_change_boundary_or_be_reported_as_failed_success():
    h = helper()
    for changed in ({'boundary': 'cli'}, {'status': 'failed'}):
        with pytest.raises(ValueError):
            h._check_measurement(measurement(**changed), step_ps=10, boundary='worker')


def test_external_worker_requires_actual_worker_tree_not_container_client():
    h = helper()
    raw = measurement(command=['docker', 'run', '--rm', 'image'])
    with pytest.raises(ValueError, match='container client'):
        h._check_measurement(raw, step_ps=10, boundary='worker')


@pytest.mark.parametrize('damage', ['trace', 'policy', 'derived'])
def test_compare_rehashes_retained_outputs(tmp_path, monkeypatch, damage):
    h = helper()
    paths = []
    (tmp_path / 'closed_loop_policy.json').write_text('{}')
    for i, step in enumerate((10, 10, 2)):
        path = tmp_path / str(i)
        path.mkdir()
        for name in h.TRACE_FILES + h.CANONICAL_FILES:
            (path / name).write_text(name)
        view = path / 'verification'
        view.mkdir()
        for name in ('edges-normalized.ndjson', 'voltages-normalized.ndjson'):
            (view / name).write_text(name)
        (path / 'manifest.json').write_text('{}')
        (path / 'measurement.json').write_text('{}')
        report = dict(status='accepted', step_ps=step, boundary='worker', root=str(tmp_path),
                      attempt_id=f'attempt-{i}', native_identity={'engine': {}, 'build': {}},
                      evidence_sha256={str(path / n): h.digest(path / n) for n in ('manifest.json','measurement.json')},
                      verification=str(view), normalized_sha256={n: h.digest(view / n) for n in
                          ('edges-normalized.ndjson', 'voltages-normalized.ndjson')},
                      policy_sha256=h.digest(tmp_path / 'closed_loop_policy.json'),
                      canonical_sha256={n: h.digest(path / n) for n in h.CANONICAL_FILES},
                      trace_sha256={n: h.digest(path / n) for n in h.TRACE_FILES}, result=str(path))
        (path / 'acceptance.json').write_text(json.dumps(report))
        paths.append(path)
    (tmp_path / 'closed_loop_policy.json').write_text('{}')
    monkeypatch.setattr(h, '_reference_checks', lambda root: SimpleNamespace(compare_runs=lambda *a: {}))
    if damage == 'trace':
        (paths[0] / 'assignments.ndjson').write_text('corrupted after acceptance')
    elif damage == 'derived':
        (paths[2] / 'verification/voltages-normalized.ndjson').write_text('changed derived trace')
    else:
        (tmp_path / 'closed_loop_policy.json').write_text('{"changed":true}')
    with pytest.raises(ValueError, match='policy' if damage == 'policy' else 'retained'):
        h.compare_cases(*paths)


@pytest.mark.parametrize('change', [
    {'parent_peak_rss_bytes': 536_870_913}, {'parent_peak_rss_bytes': 0},
    {'descendants_reaped': False}, {'deadline_seconds': 1801}, {'wall_seconds': 1800.1},
])
def test_cli_supervision_preserves_parent_caps_and_whole_job_budget(change):
    h = helper()
    evidence = dict(mode='process-group-worker', combined_peak_rss_bytes=100_000_000,
                    parent_peak_rss_bytes=40_000_000, descendants_reaped=True,
                    deadline_seconds=1800, wall_seconds=1799)
    evidence.update(change)
    assert hasattr(h, '_check_cli_supervision'), 'CLI supervision policy is missing'
    with pytest.raises(ValueError):
        h._check_cli_supervision(evidence, step_ps=10)


def test_reference_normalizer_rejects_incomplete_real_waveform(root, tmp_path):
    h = helper()
    output = tmp_path / 'incomplete'
    output.mkdir()
    (output / 'origin-map.json').write_text('{"symbols": []}')
    (output / 'assignments.ndjson').write_text('')
    (output / 'voltages.ndjson').write_text(json.dumps(dict(
        time=dict(numerator=0, denominator=1), voltages={'v(cp_out)': 0, 'v(auxiliary)': 0})) + '\n')
    with pytest.raises(ValueError, match='incomplete 40 us'):
        h._reference_checks(root).normalize(output)


@pytest.mark.parametrize('value', [None, 0, True, 536_870_913])
def test_cli_parent_high_water_requires_final_positive_integer_and_nominal_cap(tmp_path, value):
    h = helper()
    path = tmp_path / 'parent-memory.json'
    if value is not None:
        path.write_text(json.dumps({'parent_python_peak_rss_bytes': value}))
    assert hasattr(h, '_check_parent_memory'), 'final parent high-water gate is missing'
    with pytest.raises((OSError, ValueError)):
        h._check_parent_memory(path, step_ps=10)


def test_cli_parent_high_water_refinement_records_without_nominal_gate(tmp_path):
    h = helper()
    path = tmp_path / 'parent-memory.json'
    path.write_text('{"parent_python_peak_rss_bytes": 536870913}\n')
    assert hasattr(h, '_check_parent_memory'), 'final parent high-water evidence is missing'
    evidence = h._check_parent_memory(path, step_ps=2)
    assert evidence['parent_python_peak_rss_bytes'] == 536_870_913
    assert evidence['parent_memory_sha256'] == h.digest(path)


def test_measured_cli_wrapper_retains_final_hwm_even_on_cli_failure(tmp_path):
    h = helper()
    # A tiny substitute module proves wrapper finalization without simulation.
    module = tmp_path / 'amsforge.py'
    module.write_text('raise SystemExit(7)\n')
    memory = tmp_path / 'parent-memory.json'
    assert hasattr(h, '_cli_command'), 'measured CLI wrapper is missing'
    command = h._cli_command(__import__('sys').executable, ['simulate'], memory)
    import os
    import subprocess
    run = subprocess.run(command, cwd=tmp_path, env=dict(os.environ, PYTHONPATH=str(tmp_path)),
                         capture_output=True, timeout=5)
    assert run.returncode == 7, run.stderr
    record = json.loads(memory.read_text())
    assert type(record['parent_python_peak_rss_bytes']) is int
    assert record['parent_python_peak_rss_bytes'] > 0


@pytest.mark.parametrize('value', [None, 0, True, 536_870_913])
def test_verify_cli_cannot_accept_bad_final_parent_hwm(tmp_path, monkeypatch, value):
    h = helper()
    output = tmp_path / 'cli'
    output.mkdir()
    (output / 'measurement.json').write_text(json.dumps(measurement()))
    if value is not None:
        (output / 'parent-memory.json').write_text(json.dumps({'parent_python_peak_rss_bytes': value}))
    # Isolate the memory acceptance gate from preparation and native processes.
    meta = dict(root=str(tmp_path), step_ps=10, policy_sha256='p', bundle_sha256='b')
    monkeypatch.setattr(h, '_case', lambda case: meta)
    report = h.verify_case(tmp_path / 'case.json', boundary='cli', output=output)
    assert report['status'] == 'failed'
    assert 'parent' in report['error']
    assert 'trace_sha256' not in report


def test_real_oracle_failure_does_not_change_sealed_result_inventory(tmp_path):
    h = helper()
    output = tmp_path / 'run'
    result = output / 'simulation'
    result.mkdir(parents=True)
    (result / 'origin-map.json').write_text('{"symbols": []}')
    (result / 'assignments.ndjson').write_text('')
    (result / 'voltages.ndjson').write_text(json.dumps(dict(
        time=dict(numerator=0, denominator=1), voltages={'v(cp_out)': 0, 'v(auxiliary)': 0})) + '\n')
    (result / 'sealed-extra.json').write_text('untouched')
    original = {p.name: p.read_bytes() for p in result.iterdir()}
    assert hasattr(h, '_verification_view'), 'immutable oracle view is missing'
    view = h._verification_view(result, output)
    assert set(p.name for p in view.iterdir()) == {'origin-map.json', 'assignments.ndjson', 'voltages.ndjson'}
    with pytest.raises(ValueError, match='incomplete 40 us'):
        h._reference_checks(tmp_path).normalize(view)
    assert (view / 'edges-normalized.ndjson').is_file()
    assert (view / 'voltages-normalized.ndjson').is_file()
    assert {p.name: p.read_bytes() for p in result.iterdir()} == original
    # Copy isolation protects sealed bytes even if a future oracle rewrites input.
    (view / 'assignments.ndjson').write_text('changed only in verification view')
    assert (result / 'assignments.ndjson').read_bytes() == b''
    with pytest.raises(FileExistsError):
        h._verification_view(result, output)


def accepted_triplet(tmp_path):
    """Minimal retained artifacts for aggregation guards, not physical evidence."""
    h = helper()
    (tmp_path / 'closed_loop_policy.json').write_text('{}')
    paths = []
    for index, step in enumerate((10, 10, 2)):
        output = tmp_path / f'run-{index}'
        output.mkdir()
        result = output / 'simulation'
        result.mkdir()
        for name in h.TRACE_FILES + h.CANONICAL_FILES:
            (result / name).write_text(name)
        for name in ('manifest.json', 'native-build-identity.json', 'testbench.cir'):
            (result / name).write_text('{}')
        for name in ('measurement.json', 'parent-memory.json', 'terminal.json'):
            (output / name).write_text('{}')
        view = output / 'verification'
        view.mkdir()
        for name in ('edges-normalized.ndjson', 'voltages-normalized.ndjson'):
            (view / name).write_text(name)
        evidence = {str(path): h.digest(path) for path in (
            result / 'manifest.json', result / 'native-build-identity.json', output / 'measurement.json',
            output / 'parent-memory.json', output / 'terminal.json')}
        report = dict(status='accepted', step_ps=step, boundary='worker', root=str(tmp_path),

            attempt_id=f'attempt-{index}', native_identity=dict(engine={'worker_sha256': 'a' * 64},
                build={'core_source_sha256': 'b' * 64}, runtime_build_sha256=h.digest(result / 'native-build-identity.json')),
            evidence_sha256=evidence, result=str(result), verification=str(view),
            normalized_sha256={n: h.digest(view / n) for n in ('edges-normalized.ndjson','voltages-normalized.ndjson')},
            policy_sha256=h.digest(tmp_path / 'closed_loop_policy.json'),
            canonical_sha256={n: h.digest(result / n) for n in h.CANONICAL_FILES},
            trace_sha256={n: h.digest(result / n) for n in h.TRACE_FILES})
        (output / 'acceptance.json').write_text(json.dumps(report))
        paths.append(output)
    return paths


@pytest.mark.parametrize('alias', ['same-directory', 'symlink', 'same-result'])
def test_comparison_requires_two_independent_nominal_attempts(tmp_path, monkeypatch, alias):
    h = helper()
    paths = accepted_triplet(tmp_path)
    monkeypatch.setattr(h, '_reference_checks', lambda root: SimpleNamespace(compare_runs=lambda *a: {}))
    if alias == 'same-directory':
        paths[1] = paths[0]
    elif alias == 'symlink':
        other = tmp_path / 'alias'
        other.symlink_to(paths[0], target_is_directory=True)
        paths[1] = other
    else:
        report = json.loads((paths[1] / 'acceptance.json').read_text())
        report['result'] = str(paths[0] / 'simulation')
        (paths[1] / 'acceptance.json').write_text(json.dumps(report))
    with pytest.raises(ValueError, match='independent'):
        h.compare_cases(*paths)


@pytest.mark.parametrize('field', ['engine', 'build'])
def test_refinement_must_use_the_same_native_executable_and_core(tmp_path, monkeypatch, field):
    h = helper()
    paths = accepted_triplet(tmp_path)
    monkeypatch.setattr(h, '_reference_checks', lambda root: SimpleNamespace(compare_runs=lambda *a: {}))
    report = json.loads((paths[2] / 'acceptance.json').read_text())
    report['native_identity'][field] = {'different': 'identity'}
    (paths[2] / 'acceptance.json').write_text(json.dumps(report))
    with pytest.raises(ValueError, match='native.*identity'):
        h.compare_cases(*paths)


@pytest.mark.parametrize('name', ['measurement.json', 'parent-memory.json', 'manifest.json', 'terminal.json'])
def test_final_comparison_rehashes_all_execution_proof(tmp_path, monkeypatch, name):
    h = helper()
    paths = accepted_triplet(tmp_path)
    monkeypatch.setattr(h, '_reference_checks', lambda root: SimpleNamespace(compare_runs=lambda *a: {}))
    changed = paths[1] / ('simulation/manifest.json' if name == 'manifest.json' else name)
    changed.write_text('{"tampered":true}')
    with pytest.raises(ValueError, match='evidence'):
        h.compare_cases(*paths)


@pytest.mark.parametrize('damage', ['deck', 'missing', 'bundle'])
def test_cli_seal_binds_every_published_file_and_original_bundle_identity(tmp_path, damage):
    h = helper()
    output = tmp_path / 'run'
    result = output / 'simulation'
    result.mkdir(parents=True)
    manifest = dict(cosim_backend=dict(kind='rust-native', prepared_bundle_sha256='a' * 64))
    (result / 'manifest.json').write_text(json.dumps(manifest))
    (result / 'testbench.cir').write_text('original captured deck')
    (result / 'state.json').write_text('{}')
    h.seal_case_output(output, attempt_id='attempt-1')
    if damage == 'deck':
        (result / 'testbench.cir').write_text('changed deck')
    elif damage == 'missing':
        (result / 'state.json').unlink()
    else:
        manifest['cosim_backend']['prepared_bundle_sha256'] = 'b' * 64
        (result / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='sealed'):
        h.verify_output_seal(output, attempt_id='attempt-1')

# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Frozen CP-PLL qualification orchestration, independent of the RC matrix.

Run as ``python -m tests.backend.native_cp_pll_acceptance --help``. Preparation
never runs tools. Run launches either a direct worker or a separate public CLI;
verify also accepts results produced by a host-orchestrated Python-free image.
External measurement.json must contain the actual worker's execute()-shaped
measurements, not measurements of a Docker client. Missing measurements fail.

Nominal RSS is a sampled concurrent process-tree sum, not unique memory. Direct
worker scope excludes the verifier and container overhead. CLI scope includes
its Python parent, worker and descendants. A measured Python -B -c wrapper
records final parent ru_maxrss in parent-memory.json even on CLI failure.
Wrapper startup, CLI execution and this final write are all in CLI wall time.
Final parent high-water RSS and sampled tree RSS independently gate nominal
CLI runs. Container cgroup peak is reported
separately, never substituted for process-tree RSS. Refinement retains the
historical absence of a 512 MiB RSS gate. RSS is checked after execution; the
existing execute() monitor enforces timeout and cleanup, not a live RSS kill.
All failed attempts and raw observations are retained. Never retry into the
same output directory. No golden data, reference or policy is regenerated.
Sealed simulation results remain immutable. Three oracle inputs are copied to
a new output/verification view; only this view receives normalized files.
Copying, normalization, correlation and derived hashing use the independent
validation budget, outside worker/CLI timing. Comparisons rehash original
artifacts and normalized view files before checking timestep convergence.
"""
from contextlib import contextmanager
from dataclasses import asdict, is_dataclass, replace
import argparse
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import signal
import shutil
import sys
import threading
import time

ROOT = Path('/workspace/benchmarks/cp_pll')
ARTIFACTS = Path('/artifacts')
HORIZON = 40_000_000_000
WALL_SECONDS = 1800
RSS_BYTES = 512 * 1024**2
VALIDATION_SECONDS = 600
TRACE_FILES = ('state.json', 'events.ndjson', 'assignments.ndjson',
               'synchronization.ndjson', 'voltages.ndjson', 'sampled-voltages.ndjson')
CANONICAL_FILES = ('model.ir.json', 'model.va', 'model.cir', 'origin-map.json')
NORMALIZED_FILES = ('edges-normalized.ndjson', 'voltages-normalized.ndjson')
FROZEN = {
    'pll.project.json': '1b561014957d0b3b9dde981371de7fcdb9a6d6634d1393fb5674f4a46f87684a',
    'pll.bridges.json': '35ae0cab786bf0421b5deb0cb3342eb83dadd669748e7a2284619cd762715a63',
    'pll.cir': 'dbdbc0bc1037ce7a8c37848a37f19eba2af66a679638a582c14dda56d0032a79',
    'reference_clock.vams': 'f7367c730b8336259649308dc8963afba5b4f258fa9594ee701b9648a5d645fe',
    'external_sources.json': '9dbadf6c004e907beb782606a200dd923c81035f25388a1c2856439fc43a6314',
    'closed_loop_provenance.json': '1d83d9704f33c040f4d0d84c4483986fb75d816392d5fefc36e068d59737cd30',
    'closed_loop_policy.json': 'bd9cdadc53b379304ce0f2c34290ced1a5742875aa46c1ffba321766ed12e9f1',
    'reference/provenance.json': 'a74c655587a27b8cceb9e9b27381ee04a321d8cbb0fe293029001f84256ec730',
    'reference/golden/nominal.json': '3a0cfdea927e381416a5dbd22be1ad66ad2aea6654091c4637619739d7bf5c2c',
    'reference/golden/continuous.json': '58956d45e38fa22543a7575f87c6a0e40a3dd86a18d9361c2dbd831428b97a43',
}


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _read(path):
    from amsforge.prepared_mixed.codec import strict_json
    return strict_json(Path(path).read_bytes())


def _default(value):
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f'cannot encode {type(value).__name__}')


def _write(path, value):
    with Path(path).open('x') as stream:
        json.dump(value, stream, sort_keys=True, indent=2, allow_nan=False, default=_default)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _inventory(paths):
    return {str(p): digest(p) for p in paths}


def _verify_inventory(files):
    for name, expected in files.items():
        path = Path(name)
        _require(path.is_file() and not path.is_symlink() and digest(path) == expected,
                 'captured input identity changed: ' + name)


def _frozen_inputs(root):
    from tests.cp_pll_workspace import validate_source_directory
    for name, expected in FROZEN.items():
        _require(digest(root / name) == expected, 'frozen CP-PLL input changed: ' + name)
    validate_source_directory(root, _read(root / 'external_sources.json')['files'])
    provenance = _read(root / 'reference/provenance.json')
    for name, expected in provenance['source_hashes'].items():
        path = root / name if name == 'closed_loop_measure.py' else root / 'reference' / name
        _require(digest(path) == expected, 'frozen reference source changed: ' + name)
    for name, expected in provenance['data_hashes'].items():
        _require(digest(root / name) == expected, 'frozen reference data changed: ' + name)
    _require(digest(root / 'reference/convergence.json') == provenance['convergence_sha256'],
             'frozen reference convergence changed')


def prepare_case(step_ps, *, root=ROOT, artifacts=ARTIFACTS, output):
    """Capture exact 10/2 ps inputs at fixed logical paths; return metadata path.

    The caller mounts frozen adapted/upstream sources beneath root before calling.
    Both nominal repeats use this same metadata/bundle. Prepare refinement only
    after nominal CLI runs finish: runtime.* are intentionally canonical paths.
    """
    _require(type(step_ps) is int and step_ps in (10, 2), 'step must be 10 or 2 ps')
    root, artifacts, output = (Path(p).resolve() for p in (root, artifacts, output))
    _frozen_inputs(root)
    output.mkdir(parents=True, exist_ok=False)
    artifacts.mkdir(parents=True, exist_ok=True)
    config = _read(root / 'pll.bridges.json')
    _require(config['backends']['ngspice']['wall_timeout_seconds'] == WALL_SECONDS,
             'CP-PLL wall budget changed')
    config['backends']['ngspice']['max_step_seconds'] = dict(numerator=step_ps, denominator=10**12)
    deck = (root / 'pll.cir').read_text()
    _require(deck.count('.tran 1e-11 4e-5 0 1e-11') == 1, 'unexpected frozen transient deck')
    config_path, deck_path = artifacts / 'runtime.bridges.json', artifacts / 'runtime.cir'
    config_path.write_text(json.dumps(config, sort_keys=True, indent=2) + '\n')
    deck_path.write_text(deck.replace('.tran 1e-11 4e-5 0 1e-11',
                                     f'.tran {step_ps}e-12 4e-5 0 {step_ps}e-12'))
    from amsforge.project import load_project
    from amsforge.project_job_protocol import capture_job
    from amsforge.prepared_mixed.prepare import prepare_mixed, write_prepared_bundle
    policy_path = root / 'closed_loop_policy.json'
    job = capture_job(load_project(root / 'pll.project.json'), config_path.read_bytes(),
                      deck_path.read_bytes(), policy_path.read_bytes(), None, HORIZON,
                      output / 'unused-public-result', os.urandom(16).hex(),
                      config_path=config_path, deck_path=deck_path, policy_path=policy_path,
                      event_engine='rust')
    prepared = prepare_mixed(job)
    _require(prepared.physical_program is not None, 'CP-PLL is not eligible for native execution')
    bundle = write_prepared_bundle(output / 'bundle', prepared, nonce=job.nonce)
    files = [p for p in (output / 'bundle').rglob('*') if p.is_file()]
    files += [root / name for name in FROZEN]
    meta = dict(schema_version='1.0', root=str(root), artifacts=str(artifacts), step_ps=step_ps,
                until_tick=HORIZON, event_engine='rust', bundle=str(bundle), bundle_sha256=digest(bundle),
                config_path=str(config_path), deck_path=str(deck_path), policy_path=str(policy_path),
                config_sha256=digest(config_path), deck_sha256=digest(deck_path),
                policy_sha256=digest(policy_path), files=_inventory(files))
    metadata = output / 'case.json'
    _write(metadata, meta)
    return metadata


def _case(path, *, live=False):
    meta = _read(path)
    _require(meta['schema_version'] == '1.0' and meta['until_tick'] == HORIZON
             and type(meta['step_ps']) is int and meta['step_ps'] in (10, 2), 'invalid prepared case')
    _verify_inventory(meta['files'])
    _require(digest(meta['bundle']) == meta['bundle_sha256'], 'prepared bundle identity changed')
    if live:
        _verify_inventory({meta['config_path']: meta['config_sha256'], meta['deck_path']: meta['deck_sha256']})
    return meta


def _snapshot(path):
    from amsforge.runtime.rust_core.native_worker import resolve_executable, snapshot
    return snapshot(resolve_executable() if path is None else Path(path))


def _cgroup_peak():
    try:
        return int(Path('/sys/fs/cgroup/memory.peak').read_text())
    except (OSError, ValueError):
        return None


def _cli_command(python, arguments, memory):
    """Measure the same Python process that runs the CLI, including final HWM."""
    wrapper = """import json,os,resource,runpy,sys
from pathlib import Path
memory=Path(sys.argv[1])
sys.argv=['amsforge',*sys.argv[2:]]
try:
    runpy.run_module('amsforge',run_name='__main__')
finally:
    with memory.open('x') as stream:
        json.dump({'parent_python_peak_rss_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024},stream)
        stream.write('\\n')
        stream.flush()
        os.fsync(stream.fileno())
"""
    return [str(python), '-B', '-c', wrapper, str(memory), *arguments]


def _check_parent_memory(path, *, step_ps):
    record = _read(path)
    value = record.get('parent_python_peak_rss_bytes')
    _require(type(value) is int and value > 0, 'missing final parent Python high-water RSS')
    if step_ps == 10:
        _require(value <= RSS_BYTES, 'nominal final parent Python RSS exceeds 512 MiB')
    return dict(parent_python_peak_rss_bytes=value, parent_memory_sha256=digest(path),
                parent_memory_method='Linux ru_maxrss * 1024 in measured CLI process finally block')


def _check_cli_supervision(evidence, *, step_ps):
    _require(evidence.get('mode') == 'process-group-worker' and
             evidence.get('descendants_reaped') is True, 'missing safe CLI worker supervision')
    _require(evidence.get('deadline_seconds') == WALL_SECONDS, 'CLI simulation budget differs')
    wall = evidence.get('wall_seconds')
    _require(type(wall) in (int, float) and math.isfinite(wall) and 0 < wall <= WALL_SECONDS,
             'CLI whole-job wall budget exceeded')
    for name in ('combined_peak_rss_bytes', 'parent_peak_rss_bytes'):
        value = evidence.get(name)
        _require(type(value) is int and value > 0, 'missing CLI supervision RSS: ' + name)
        if step_ps == 10:
            _require(value <= RSS_BYTES, 'nominal CLI RSS exceeds 512 MiB: ' + name)


def run_case(case, *, boundary, output, native_worker=None, python=sys.executable,
             environment=None, validation_seconds=VALIDATION_SECONDS):
    """Create one attempt, preserve raw execute() outcome, then verify separately."""
    _require(boundary in ('worker', 'cli'), 'boundary must be worker or cli')
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    raw = dict(status='failed', attempt_id=os.urandom(16).hex())
    pipe = None
    try:
        meta = _case(case, live=True)
        selected = _snapshot(native_worker)
        _write(output / 'native-snapshot.json', selected)
        result, terminal = output / 'simulation', output / 'terminal.json'
        if boundary == 'worker':
            pipe = os.pipe()
            argv = [str(selected.executable), 'run', '--bundle', meta['bundle'], '--result', str(result),
                    '--record', str(terminal), '--supervisor-fd', str(pipe[0])]
        else:
            arguments = ['simulate', '--project',
                    str(Path(meta['root']) / 'pll.project.json'), '--bridges', meta['config_path'],
                    '--testbench', meta['deck_path'], '--numerical-policy', meta['policy_path'],
                    '--until-tick', str(HORIZON), '--cosim-backend', 'rust-native', '--output-dir', str(result)]
            argv = _cli_command(python, arguments, output / 'parent-memory.json')
        env = dict(environment or {})
        env.update(AMSFORGE_NATIVE_COSIM_WORKER=str(selected.executable), OMP_NUM_THREADS='1')
        raw.update(command=argv, boundary=boundary, timeout_seconds=WALL_SECONDS,
                   timing_boundary=('prepared worker launch through sealed private output and exit'
                                    if boundary == 'worker' else 'Python wrapper launch through CLI publication, final parent HWM write and exit'))
        from scripts.performance.runner import execute
        measured = execute(argv, output, timeout=WALL_SECONDS, interval=.01,
                           pass_fds=(pipe[0],) if pipe else (), env=env)
        raw.update(measured)
        raw['status'] = 'completed'
        raw['container_peak_memory_bytes'] = _cgroup_peak()
        # Normalize dataclasses for both local and externally supplied measurements.
        raw = json.loads(json.dumps(raw, default=_default, allow_nan=False))
        if boundary == 'cli' and measured['exit_code'] == 0 and not measured['timed_out']:
            seal_case_output(output, attempt_id=raw['attempt_id'])
    except (Exception, KeyboardInterrupt) as exc:
        raw.update(status='failed', error=f'{type(exc).__name__}: {exc}')
    finally:
        if pipe:
            for fd in pipe:
                os.close(fd)
        _write(output / 'measurement.json', raw)
    return verify_case(case, boundary=boundary, output=output, native_worker=native_worker,
                       validation_seconds=validation_seconds)



def _result_inventory(result):
    result = Path(result)
    _require(result.is_dir() and not result.is_symlink(), 'sealed result root is unavailable')
    files = {}
    for path in sorted(result.rglob('*')):
        _require(not path.is_symlink(), 'sealed output contains a symlink')
        if path.is_dir():
            continue
        _require(path.is_file(), 'sealed output contains a special file')
        files[path.relative_to(result).as_posix()] = digest(path)
    return files


def seal_case_output(output, *, attempt_id):
    """Capture the public CLI's complete publication immediately after exit.

    External orchestrators must call this before independent verification and
    retain the same fresh attempt identity in measurement.json. The CLI owns a
    separate prepared nonce; this seal preserves that actual published identity.
    """
    output = Path(output)
    result = output / 'simulation'
    _require(type(attempt_id) is str and bool(attempt_id), 'missing attempt identity')
    seal = dict(schema_version='1.0', attempt_id=attempt_id, files=_result_inventory(result),
                cosim_backend=_read(result / 'manifest.json')['cosim_backend'])
    _write(output / 'result-seal.json', seal)
    return seal


def verify_output_seal(output, *, attempt_id, result=None):
    output = Path(output)
    result = Path(result) if result is not None else output / 'simulation'
    seal = _read(output / 'result-seal.json')
    _require(seal.get('schema_version') == '1.0' and seal.get('attempt_id') == attempt_id
             and seal.get('files') == _result_inventory(result)
             and seal.get('cosim_backend') == _read(result / 'manifest.json').get('cosim_backend'),
             'sealed CLI output identity changed')
    return seal


def _check_measurement(raw, *, step_ps, boundary):
    _require(not raw.get('error'), 'execution failed: ' + str(raw.get('error')))
    _require(raw.get('boundary', boundary) == boundary, 'measurement boundary differs')
    _require(raw.get('status', 'completed') == 'completed', 'execution did not complete')
    command = raw.get('command', [])
    _require(not command or Path(command[0]).name not in ('docker', 'podman'),
             'container client measurements are not worker process-tree measurements')
    _require(type(raw.get('exit_code')) is int and raw['exit_code'] == 0, 'process exit failure')
    for key, expected in (('timed_out', False), ('cancelled', False),
                          ('descendant_failure', False), ('cleanup_verified', True)):
        _require(raw.get(key) is expected, 'unsafe process outcome: ' + key)
    wall = raw.get('wall_seconds')
    _require(type(wall) in (int, float) and math.isfinite(wall) and 0 < wall <= WALL_SECONDS,
             'invalid or excessive simulation wall time')
    _require(type(raw.get('resource_samples')) is int and raw['resource_samples'] > 0,
             'missing process resource samples')
    rss = raw.get('metrics', {}).get('sampled_tree_rss_bytes', {})
    value = rss.get('value')
    _require(type(value) is int and value > 0 and rss.get('unit') == 'bytes'
             and rss.get('availability') in ('available', 'partial'), 'missing concurrent tree RSS')
    if step_ps == 10:
        _require(value <= RSS_BYTES, 'nominal concurrent tree RSS exceeds 512 MiB')
    scope = ('native worker and descendants; excludes verifier and container overhead'
             if boundary == 'worker' else 'public CLI Python parent, worker and descendants')
    return dict(wall_seconds=wall, peak_rss_bytes=value, resource_samples=raw['resource_samples'],
                scope=scope, rss_limit_bytes=RSS_BYTES if step_ps == 10 else None,
                container_peak_memory_bytes=raw.get('container_peak_memory_bytes'),
                container_peak_scope='separate container cgroup; may include earlier work')


@contextmanager
def _validation_budget(seconds):
    _require(type(seconds) in (float, int) and math.isfinite(seconds) and seconds > 0,
             'validation budget must be positive')
    _require(threading.current_thread() is threading.main_thread(),
             'bounded validation requires the main thread')
    def expired(signum, frame):
        raise TimeoutError('independent validation budget exceeded')
    previous = signal.getsignal(signal.SIGALRM)
    started = time.monotonic()
    signal.signal(signal.SIGALRM, expired)
    old = signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield started + seconds
        if time.monotonic() >= started + seconds:
            raise TimeoutError('independent validation budget exceeded')
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        if old[0]:
            signal.setitimer(signal.ITIMER_REAL, max(.000001, old[0] - (time.monotonic() - started)), old[1])


def _reference_checks(root):
    # Isolate ROOT without changing globals in the shared acceptance module.
    from tests.integration import cp_pll_closed_loop_checks
    spec = importlib.util.spec_from_file_location('_native_cp_pll_checks', cp_pll_closed_loop_checks.__file__)
    checks = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checks)
    checks.ROOT = Path(root)
    return checks


def _verification_view(result, output):
    """Copy only oracle inputs; never write or add files to sealed results."""
    view = Path(output) / 'verification'
    view.mkdir(exist_ok=False)
    for name in ('origin-map.json', 'assignments.ndjson', 'voltages.ndjson'):
        source = Path(result) / name
        _require(source.is_file() and not source.is_symlink(), 'invalid oracle input: ' + name)
        # Copies isolate originals even if an oracle later rewrites its inputs.
        shutil.copyfile(source, view / name)
    return view


def verify_case(case, *, boundary, output, native_worker=None, result=None, terminal=None,
                measurement=None, validation_seconds=VALIDATION_SECONDS):
    """Verify local or external private output using actual raw process evidence.

    External orchestration creates a NEW run directory, executes the worker with
    --result RUN/simulation --record RUN/terminal.json, and saves measurements to
    RUN/measurement.json before calling this function. Explicit path overrides
    support separately mounted Python-free worker output. The verifier must have
    access to a matching executable for snapshot(); no identity is fabricated.
    """
    _require(boundary in ('worker', 'cli'), 'boundary must be worker or cli')
    output = Path(output).resolve()
    _require(output.is_dir(), 'run directory is missing')
    acceptance = output / 'acceptance.json'
    if acceptance.exists():
        raise FileExistsError(acceptance)
    result = Path(result).resolve() if result else output / 'simulation'
    terminal = Path(terminal).resolve() if terminal else output / 'terminal.json'
    measurement = Path(measurement) if measurement else output / 'measurement.json'
    report = dict(schema_version='1.0', status='failed', boundary=boundary,
                  result=str(result), case=str(Path(case).resolve()), validation_seconds=validation_seconds)
    started = time.monotonic()
    try:
        with _validation_budget(validation_seconds) as deadline:
            meta = _case(case)
            root = Path(meta['root'])
            report.update(root=str(root), step_ps=meta['step_ps'], policy_sha256=meta['policy_sha256'],
                          measurement_sha256=digest(measurement), bundle_sha256=meta['bundle_sha256'])
            raw = _read(measurement)
            attempt_id = raw.get('attempt_id')
            _require(type(attempt_id) is str and bool(attempt_id), 'missing independent attempt identity')
            report['attempt_id'] = attempt_id
            report['resources'] = _check_measurement(raw, step_ps=meta['step_ps'], boundary=boundary)
            if boundary == 'cli':
                report['resources'].update(_check_parent_memory(output / 'parent-memory.json',
                                                               step_ps=meta['step_ps']))
            from amsforge.prepared_mixed.prepare import read_prepared_bundle
            prepared = read_prepared_bundle(Path(meta['bundle']))
            _require(prepared.job.until_tick == HORIZON and meta['event_engine'] == 'rust'
                     and hashlib.sha256(prepared.job.policy_bytes).hexdigest() == meta['policy_sha256']
                     and hashlib.sha256(prepared.job.config_bytes).hexdigest() == meta['config_sha256']
                     and hashlib.sha256(prepared.job.deck_bytes).hexdigest() == meta['deck_sha256'],
                     'prepared job identity mismatch')
            selected = _snapshot(native_worker)
            saved = output / 'native-snapshot.json'
            if saved.exists():
                _require(_read(saved) == json.loads(json.dumps(selected, default=_default)),
                         'native executable changed after execution')
            if boundary == 'worker':
                from amsforge.project_job_supervisor import WorkerOutcome
                from amsforge.project_job_publish import validate_worker_result
                outcome = WorkerOutcome(raw['exit_code'], raw['timed_out'], raw['cleanup_verified'],
                    raw['descendant_failure'], raw['cancelled'], deadline, raw['wall_seconds'],
                    0, report['resources']['peak_rss_bytes'], 0, report['resources']['peak_rss_bytes'], 0., 0., 0.)
                validate_worker_result(replace(prepared.job, event_engine='rust'), outcome, result, terminal, native_identity=selected,
                                       prepared_bundle_sha256=meta['bundle_sha256'])
            manifest = _read(result / 'manifest.json')
            _require(manifest['status'] == 'completed' and manifest['until_tick'] == HORIZON
                     and manifest['numerical_policy_sha256'] == meta['policy_sha256']
                     and manifest['bridges_sha256'] == meta['config_sha256']
                     and manifest['testbench_sha256'] == meta['deck_sha256'], 'result input identity mismatch')
            _require(manifest.get('cosim_backend', {}).get('kind') == 'rust-native'
                     and manifest.get('event_engine', {}).get('implementation') == 'native-worker',
                     'result is not a native worker execution')
            if boundary == 'cli':
                _require(manifest.get('project_path') == str(prepared.job.project.manifest_path)
                         and manifest.get('project_sha256') == prepared.job.project.manifest_sha256
                         and manifest.get('sources') == [dict(path=str(source.path), sha256=source.sha256)
                                                        for source in prepared.job.project.sources],
                         'CLI source input identity mismatch')
                from amsforge.project_job_publish import _validate_native_identity
                sealed = verify_output_seal(output, attempt_id=attempt_id, result=result)
                _validate_native_identity(manifest, result,
                    {'native-build-identity.json': digest(result / 'native-build-identity.json')},
                    selected, sealed['cosim_backend']['prepared_bundle_sha256'])
                _check_cli_supervision(manifest.get('execution_supervision', {}), step_ps=meta['step_ps'])
            report['native_identity'] = dict(engine=selected.engine, build=selected.build,
                runtime_build_sha256=digest(result / 'native-build-identity.json'))
            proof = [Path(case), measurement, result / 'manifest.json', result / 'native-build-identity.json']
            proof += [output / 'result-seal.json', output / 'parent-memory.json'] if boundary == 'cli' else [terminal]
            if (output / 'native-snapshot.json').is_file():
                proof.append(output / 'native-snapshot.json')
            report['evidence_sha256'] = _inventory(proof)
            checks = _reference_checks(root)
            view = _verification_view(result, output)
            report['verification'] = str(view)
            checks.normalize(view)
            report['normalized_sha256'] = {name: digest(view / name) for name in NORMALIZED_FILES}
            scientific = checks.correlate(view / 'edges-normalized.ndjson',
                                           view / 'voltages-normalized.ndjson', _read(root / 'closed_loop_policy.json'))
            _require(scientific['measurements']['locked'] is True, 'independent reference reports unlocked loop')
            report.update(scientific)
            report.update(trace_sha256={name: digest(result / name) for name in TRACE_FILES},
                          canonical_sha256={name: digest(result / name) for name in CANONICAL_FILES},
                          manifest_sha256=digest(result / 'manifest.json'))
        report['status'] = 'accepted'
    except (Exception, KeyboardInterrupt) as exc:
        report.update(status='failed', error=f'{type(exc).__name__}: {exc}')
    report['validation_wall_seconds'] = time.monotonic() - started
    _write(acceptance, report)
    return report


def compare_cases(nominal_1, nominal_2, refinement):
    """Check accepted repeats and canonical artifacts, then independent refinement."""
    paths = [Path(p).resolve() for p in (nominal_1, nominal_2, refinement)]
    _require(len(set(paths)) == 3, 'three independent attempt directories are required')
    reports = [_read(p / 'acceptance.json') for p in paths]
    _require(len({Path(r['result']).resolve() for r in reports}) == 3
             and all(type(r.get('attempt_id')) is str and r['attempt_id'] for r in reports)
             and len({r['attempt_id'] for r in reports}) == 3,
             'three independent execution results and attempt identities are required')
    _require(all(r['status'] == 'accepted' for r in reports), 'all three runs must be accepted')
    _require([r['step_ps'] for r in reports] == [10, 10, 2], 'expected nominal, nominal, refinement')
    first = reports[0]
    _require(first.get('native_identity') is not None and
             all(r.get('native_identity') == first['native_identity'] for r in reports),
             'native execution identity differs between repeats or refinement')
    _require(all(r['boundary'] == first['boundary'] and r['policy_sha256'] == first['policy_sha256']
                 and r['canonical_sha256'] == first['canonical_sha256'] for r in reports),
             'canonical artifacts, policy or boundary differ')
    _require(first['trace_sha256'] == reports[1]['trace_sha256'], 'nominal repeat trace mismatch')
    for report in reports:
        evidence = report.get('evidence_sha256')
        _require(type(evidence) is dict and bool(evidence), 'missing retained execution evidence')
        for name, expected in evidence.items():
            path = Path(name)
            _require(path.is_file() and not path.is_symlink() and digest(path) == expected,
                     'retained execution evidence identity changed: ' + name)
        result = Path(report['result'])
        for key, names in (('trace_sha256', TRACE_FILES), ('canonical_sha256', CANONICAL_FILES)):
            _require(set(report[key]) == set(names) and
                     report[key] == {name: digest(result / name) for name in names},
                     'retained output identity changed')
        view = Path(report['verification'])
        normalized = report.get('normalized_sha256', {})
        _require(set(normalized) == set(NORMALIZED_FILES) and all(
            (view / name).is_file() and not (view / name).is_symlink()
            and digest(view / name) == normalized[name] for name in NORMALIZED_FILES),
            'retained normalized output identity changed')
    root = Path(first['root'])
    _require(digest(root / 'closed_loop_policy.json') == first['policy_sha256'],
             'comparison policy changed after acceptance')
    convergence = _reference_checks(root).compare_runs(Path(first['verification']), Path(reports[2]['verification']),
                                                      _read(root / 'closed_loop_policy.json'))
    return dict(status='accepted', boundary=first['boundary'], convergence=convergence,
                acceptance_sha256={str(Path(p) / 'acceptance.json'): digest(Path(p) / 'acceptance.json')
                                   for p in (nominal_1, nominal_2, refinement)})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='mode', required=True)
    prepare = commands.add_parser('prepare', help='capture inputs and exact prepared bundle; no simulation')
    prepare.add_argument('--step-ps', type=int, choices=(10, 2), required=True)
    prepare.add_argument('--root', type=Path, default=ROOT)
    prepare.add_argument('--artifacts', type=Path, default=ARTIFACTS)
    prepare.add_argument('--output', type=Path, required=True)
    for name in ('run', 'verify'):
        command = commands.add_parser(name)
        command.add_argument('--case', type=Path, required=True)
        command.add_argument('--boundary', choices=('worker', 'cli'), required=True)
        command.add_argument('--output', type=Path, required=True)
        command.add_argument('--native-worker', type=Path)
        command.add_argument('--validation-seconds', type=float, default=VALIDATION_SECONDS)
        if name == 'run':
            command.add_argument('--python', default=sys.executable)
        else:
            for field in ('result', 'terminal', 'measurement'):
                command.add_argument('--' + field, type=Path)
    compare = commands.add_parser('compare')
    compare.add_argument('--nominal-1', type=Path, required=True)
    compare.add_argument('--nominal-2', type=Path, required=True)
    compare.add_argument('--refinement', type=Path, required=True)
    compare.add_argument('--output', type=Path, required=True)
    args = vars(parser.parse_args(argv))
    mode = args.pop('mode')
    if mode == 'prepare':
        print(prepare_case(**args))
        return 0
    if mode == 'compare':
        destination = args.pop('output')
        report = compare_cases(**args)
        _write(destination, report)
    else:
        report = (run_case if mode == 'run' else verify_case)(**args)
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    return 0 if report['status'] == 'accepted' else 1


if __name__ == '__main__':
    raise SystemExit(main())

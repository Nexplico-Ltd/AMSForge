# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Prepared RC inputs and independent worker/CLI process measurements."""
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import sys
import time

from amsforge.performance.model import Scenario
from .native_cosim_config import RC_MATRIX
from .workloads import materialize, prepare_probes, simulation_argv, check_semantics

BACKENDS = {'P': 'python', 'H': 'rust-hybrid', 'N': 'rust-native'}
SCIENTIFIC_FILES = ('model.ir.json', 'state.json', 'events.ndjson', 'assignments.ndjson',
                    'synchronization.ndjson', 'sampled-voltages.ndjson', 'voltages.ndjson')


def file_digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verify_inventory(files):
    for name, digest in files.items():
        path = Path(name)
        if not path.is_file() or path.is_symlink() or file_digest(path) != digest:
            raise ValueError('frozen input or executable identity changed: ' + name)


def prepare_rc_inputs(destination: Path) -> dict:
    """Prepare once outside timing; all three workers consume identical bytes."""
    from amsforge.project import load_project
    from amsforge.project_job_protocol import capture_job
    from amsforge.prepared_mixed.prepare import prepare_mixed, write_prepared_bundle

    destination = Path(destination).resolve()
    destination.mkdir()
    cases = {}
    for horizon, delay, probes in RC_MATRIX:
        name = f'rc-{horizon}-{delay}-{probes}'
        scenario = Scenario(name, 'mixed', horizon, delay, probes)
        inputs = destination / name
        materialize(scenario, inputs)
        recording = prepare_probes(scenario, inputs)
        config, deck = inputs / 'bridges.json', inputs / 'deck.cir'
        job = capture_job(load_project(inputs / 'project.json'), config.read_bytes(), deck.read_bytes(),
                          None, None, horizon, inputs / 'unused-public-result', name,
                          config_path=config, deck_path=deck,
                          probe_plan_bytes=recording[0].read_bytes() if recording else None,
                          recording_policy_bytes=recording[1].read_bytes() if recording else None,
                          probe_plan_path=recording[0] if recording else None,
                          recording_policy_path=recording[1] if recording else None)
        prepared = prepare_mixed(job)
        if prepared.physical_program is None:
            raise ValueError('RC fixture is not eligible for every comparison arm')
        bundle = write_prepared_bundle(inputs / 'prepared', prepared, nonce=job.nonce)
        cases[name] = dict(inputs=str(inputs), bundle=str(bundle), scenario=asdict(scenario))
    files = {str(path): file_digest(path) for path in sorted(destination.rglob('*')) if path.is_file()}
    return dict(cases=cases, files=files)


def run_rc_trial(trial: dict, execution: dict, directory: Path) -> dict:
    """Measure a fresh process, then independently validate outside its timer."""
    from .runner import CleanupError, execute
    from amsforge.runtime.rust_core.loader import RustEngineError

    case = execution['cases'][trial['workload']]
    inputs = Path(case['inputs'])
    scenario = Scenario(**case['scenario'])
    backend = BACKENDS[trial['arm']]
    result, terminal = directory / 'simulation', directory / 'terminal.json'
    row = dict(trial, mode='ordinary', event_engine=backend, scientific_equal=False,
               status='failed', wall_seconds=None, peak_rss_bytes=None)
    pipe = None
    try:
        if trial['boundary'] == 'worker':
            from amsforge.prepared_mixed.prepare import read_prepared_bundle
            # Decode and select validation expectations before the measured process starts.
            prepared = read_prepared_bundle(Path(case['bundle']))
            from amsforge.prepared_mixed.identity import build_identity
            if backend == 'rust-native':
                from amsforge.runtime.rust_core.native_worker import snapshot
                selected = snapshot(Path(execution['native_worker']))
            else:
                selected = build_identity(backend)
            pipe = os.pipe()
            argv = ([execution['native_worker'], 'run'] if backend == 'rust-native' else
                    [execution['python'], '-m', 'amsforge.prepared_mixed.python_worker'])
            argv += ['--bundle', case['bundle'], '--result', str(result), '--record', str(terminal),
                     '--supervisor-fd', str(pipe[0])]
            if backend != 'rust-native':
                argv += ['--backend', backend]
        else:
            argv = [execution['python'], '-m', 'amsforge',
                    *simulation_argv(scenario, inputs, result), '--cosim-backend', backend]
        row['command'] = argv
        timeout = 90 if trial['boundary'] == 'worker' else 120
        row['timeout_seconds'] = timeout
        measured = execute(argv, directory, timeout=timeout, interval=.01,
                           pass_fds=(pipe[0],) if pipe else (), env=execution.get('environment'))
        row.update(exit_code=measured['exit_code'], wall_seconds=measured['wall_seconds'],
                   peak_rss_bytes=measured['metrics']['sampled_tree_rss_bytes'].value,
                   resources={name: asdict(value) for name, value in measured['metrics'].items()},
                   resource_samples=measured['resource_samples'])
        for metric in row['resources'].values():
            metric['scope'] = trial['boundary'] + ' process tree'
        row['process'] = {key: value for key, value in measured.items() if key != 'metrics'}
        if measured['cancelled']:
            row['status'] = 'cancelled'
        elif measured['timed_out']:
            row['status'] = 'timeout'
        elif measured['exit_code'] == 0 and measured['cleanup_verified'] and not measured['descendant_failure']:
            if trial['boundary'] == 'worker':
                from amsforge.project_job_publish import validate_worker_result
                from dataclasses import replace
                outcome = validation_outcome(measured)
                kwargs = dict(prepared_bundle_sha256=file_digest(case['bundle']))
                if backend == 'rust-native':
                    kwargs['native_identity'] = selected
                else:
                    kwargs.update(cosim_backend_kind=backend, prepared_build_identity=selected)
                validate_worker_result(replace(prepared.job, event_engine='python' if backend == 'python' else 'rust'),
                                       outcome, result, terminal, **kwargs)
            row['semantics'] = check_semantics(scenario, result)
            names = list(SCIENTIFIC_FILES)
            if scenario.probes:
                names.append('probe-observations.ndjson.gz')
            row['scientific_files'] = {name: file_digest(result / name) for name in names}
            row.update(status='success', scientific_equal=True)
    except CleanupError as exc:
        row.update(status='supervision_failure', error=str(exc))
    except (OSError, ValueError, RustEngineError) as exc:
        row['error'] = str(exc)
    finally:
        if pipe:
            for fd in pipe:
                os.close(fd)
    with (directory / 'trial.json').open('x') as stream:
        json.dump(row, stream, sort_keys=True, indent=2)
        stream.write('\n')
    return row



def verify_environment(execution):
    """The hashed compiler must be the executable selected by the frozen PATH."""
    import shutil
    selected = shutil.which('openvaf', path=execution['environment']['PATH'])
    if selected is None or str(Path(selected).resolve()) != execution['openvaf']:
        raise ValueError('OpenVAF executable differs from the frozen environment')


def validation_outcome(measured):
    """Give independent validation its own bounded budget after worker timing."""
    from amsforge.project_job_supervisor import WorkerOutcome
    if measured['wall_seconds'] > 90:
        raise ValueError('worker exceeded the frozen execution budget')
    return WorkerOutcome(measured['exit_code'], measured['timed_out'], measured['cleanup_verified'],
                         measured['descendant_failure'], measured['cancelled'],
                         time.monotonic() + 120, measured['wall_seconds'],
                         0, 0, 0, 0, 0., 0., 0.)


def prepare_config(config: Path, destination: Path, *, launcher: str, image_id: str) -> Path:
    """Bind a local RC experiment to code, tools, inputs and launcher identity."""
    import shutil
    from .native_cosim_audit import _load_json
    from .native_cosim_config import validate_config
    from amsforge.backends.ngspice.mixed_simulate import _library_path
    from amsforge.runtime.rust_core.native_worker import resolve_executable, snapshot
    from .loaded_code import identity

    settings = _load_json(Path(config).read_bytes())
    validate_config(settings)
    if launcher not in settings['launchers'] or not image_id.startswith('sha256:') or len(image_id) != 71:
        raise ValueError('record the actual launcher and immutable image ID')
    selected = snapshot(resolve_executable())
    if selected.build['profile'] != 'release':
        raise ValueError('ordinary comparison requires a native release build')
    from amsforge.runtime.rust_core.loader import load_runtime
    extension = load_runtime()
    execution = prepare_rc_inputs(destination)
    compiler = Path(shutil.which('openvaf') or '').resolve(strict=True)
    execution.update(openvaf=str(compiler), python=str(Path(sys.executable).absolute()), native_worker=str(selected.executable),
                     native_build=selected.build, image_id=image_id, launcher=launcher,
                     cache_policy='one excluded warmup; warm caches possible; no cache flush',
                     environment=dict(PATH=os.environ.get('PATH', ''), OMP_NUM_THREADS='1',
                                      AMSFORGE_NATIVE_COSIM_WORKER=str(selected.executable),
                                      AMSFORGE_NGSPICE_SHARED_LIBRARY=str(_library_path().resolve())))
    root = Path(__file__).resolve().parents[2]
    package = Path(identity()['package_path'])
    paths = [Path(execution['python']), selected.executable, _library_path().resolve(),
             compiler, Path(extension.__file__).resolve()]
    paths += [p for folder in (package, root / 'scripts/performance', root / 'benchmarks/performance')
              for p in folder.rglob('*') if p.is_file() and '__pycache__' not in p.parts]
    for path in paths:
        if not path.is_file():
            raise ValueError('required runtime file is unavailable: ' + str(path))
        execution['files'][str(path.resolve())] = file_digest(path)
    settings.update(launchers=[launcher], boundaries=['worker', 'cli'], execution=execution,
                    codec_sha256=file_digest(package / 'prepared_mixed/codec.py'),
                    source_sha256=identity()['sha256'])
    output = Path(destination) / 'comparison-config.json'
    with output.open('x') as stream:
        json.dump(settings, stream, sort_keys=True, indent=2)
        stream.write('\n')
    return output


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    parser.add_argument('--inputs', required=True, type=Path)
    parser.add_argument('--launcher', required=True, choices=('docker', 'podman'))
    parser.add_argument('--image-id', required=True)
    args = parser.parse_args(argv)
    print(prepare_config(args.config, args.inputs, launcher=args.launcher, image_id=args.image_id))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

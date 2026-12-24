# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Sequential reproducible trials with process-tree accounting and private reports."""
import argparse
from contextlib import contextmanager
import hashlib
from dataclasses import asdict
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

from amsforge.backends.ngspice.publish import _publish_new_directory
from amsforge.performance.codec import dumps, encode_trial, loads, parse_config, require
from amsforge.performance.model import BenchmarkConfig, MeasurementRequest, Metric, TrialRecord
from amsforge.performance.resources import ProcessIdentity, ResourceTracker, sample_procfs, process_state
from amsforge.performance.report import render_markdown, simulation_size, summarize
from amsforge.performance.worker import validate_measurement
from .process_log import BoundedLog
from .provenance import collect_provenance
from .workloads import materialize, prepare_probes, check_semantics


class CleanupError(RuntimeError):
    """Owned process cleanup could not be confirmed; keep private diagnostics."""


def _pending_owned(child, tracker):
    child.poll()
    pending = {}
    for identity in tracker.known:
        if identity.pid == child.pid and child.returncode is not None:
            continue  # waitpid independently attests the owned root's exit.
        state = process_state(identity) if identity.start_ticks >= 0 else 'unknown'
        if state != 'gone':
            pending[identity] = state
    return pending


def _stop(child, tracker):
    for sig, grace in ((signal.SIGTERM, .2), (signal.SIGKILL, 2.)):
        rows = sample_procfs()
        if tracker.root.start_ticks == -1 and child.returncode is None:
            root = next((row.identity for row in rows if row.identity.pid == child.pid), None)
            if root is not None:
                tracker.root = root
                tracker.known.add(root)
        tracker.observe(rows)
        for identity, state in _pending_owned(child, tracker).items():
            if state == 'alive':
                try: os.kill(identity.pid, sig)
                except ProcessLookupError: pass
        if child.poll() is None:
            try: os.killpg(child.pid, sig)
            except ProcessLookupError: pass
        deadline = time.monotonic()+grace
        while time.monotonic() < deadline:
            tracker.observe(sample_procfs())
            if child.poll() is not None and not _pending_owned(child, tracker):
                child.wait()
                return
            time.sleep(.01)
    pending = _pending_owned(child, tracker)
    details = ', '.join(f'{identity.pid}/{identity.start_ticks}={state}' for identity, state in pending.items())
    raise CleanupError(f'owned process termination is unconfirmed ({details}); private diagnostics retained')


@contextmanager
def _cancellation_signals():
    state = {'requested': False, 'interruptible': False}
    previous = {}
    if threading.current_thread() is threading.main_thread():
        def cancel(signum, frame):
            state['requested'] = True
            if state['interruptible']:
                raise KeyboardInterrupt()
        for sig in (signal.SIGTERM, signal.SIGINT):
            previous[sig] = signal.signal(sig, cancel)
    try:
        yield state
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def execute(argv, directory: Path, *, timeout: float, interval: float, handshake=False, env: dict | None = None, pass_fds=()):
    start = time.monotonic()
    deadline = start+timeout
    cancelled = timed_out = descendants = False
    try:
        with _cancellation_signals() as cancellation:
            child = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, start_new_session=True, pass_fds=pass_fds,
                                     env=None if env is None else {**os.environ, **env})
            tracker = ResourceTracker(ProcessIdentity(child.pid, -1))
            log = BoundedLog(directory/'process.log', child.stdout)
            released = not handshake
            try:
                cancellation['interruptible'] = True
                if cancellation['requested']:
                    raise KeyboardInterrupt()
                while True:
                    if time.monotonic() >= deadline:
                        timed_out = True
                        cancellation['interruptible'] = False
                        _stop(child, tracker)
                        break
                    rows = sample_procfs()
                    root = next((r.identity for r in rows if r.identity.pid == child.pid), None)
                    if tracker.root.start_ticks == -1 and root is not None:
                        tracker = ResourceTracker(root)
                    tracker.observe(rows)
                    if log.error is not None:
                        raise OSError(f'diagnostic capture failed: {log.error}')
                    ready = directory/'ready.json'
                    # A slow snapshot must not release production work after expiry.
                    if time.monotonic() >= deadline:
                        continue
                    if not released and ready.is_file():
                        data = loads(ready.read_bytes())
                        require(data == asdict(tracker.root), 'root handshake identity')
                        child.stdin.write(b'G'); child.stdin.flush(); child.stdin.close()
                        released = True
                    remaining = deadline-time.monotonic()
                    if remaining <= 0:
                        continue
                    try:
                        child.wait(timeout=min(interval, remaining))
                    except subprocess.TimeoutExpired:
                        continue
                    completed = time.monotonic()
                    timed_out = completed >= deadline
                    break
            except KeyboardInterrupt:
                cancelled = True
                cancellation['interruptible'] = False
                _stop(child, tracker)
            except BaseException:
                cancellation['interruptible'] = False
                _stop(child, tracker)
                raise
            finally:
                cancellation['interruptible'] = False
                if child.stdin and not child.stdin.closed:
                    child.stdin.close()
            child.wait()
            completed = time.monotonic() if timed_out or cancelled else completed
            tracker.observe(sample_procfs())
            if _pending_owned(child, tracker):
                descendants = True
                _stop(child, tracker)
            try:
                log.finish()
            except RuntimeError as exc:
                raise CleanupError(str(exc)) from exc
            cancelled = cancelled or cancellation['requested']
    except CleanupError as exc:
        # Preserve already sampled observations without changing the unsafe outcome.
        exc.measurement = {'exit_code': child.poll(), 'timed_out': timed_out,
            'cancelled': cancelled or cancellation['requested'], 'descendant_failure': True,
            'cleanup_verified': False, 'process_id': child.pid,
            'wall_seconds': time.monotonic()-start, 'metrics': tracker.finish(),
            'resource_samples': tracker.samples, 'log_truncated_bytes': log.discarded_bytes}
        raise
    return {'exit_code': child.returncode, 'timed_out': timed_out, 'cancelled': cancelled,
            'descendant_failure': descendants, 'cleanup_verified': True, 'process_id': child.pid,
            'wall_seconds': completed-start, 'metrics': tracker.finish(), 'resource_samples': tracker.samples,
            'log_truncated_bytes': log.discarded_bytes}


def trial_identifier(scenario_id, mode, repetition, warmup):
    raw = f'{scenario_id}-{mode}-{repetition}'+('-warmup' if warmup else '')
    return raw if len(raw) <= 128 else 'trial-'+hashlib.sha256(raw.encode()).hexdigest()


def _internal_metrics(request, directory):
    paths = validate_measurement(request, directory)
    result = {}
    directories = [('parent', directory)]
    if (directory/'worker').exists():
        validate_measurement(request, directory/'worker')
        directories.append(('worker', directory/'worker'))
    for role, path in directories:
        data = loads((path/'metrics.json').read_bytes())
        for name, timer in data['timers'].items():
            for kind in ('inclusive_ns', 'exclusive_ns'):
                result[f'{role}.{name}.{kind}'] = Metric(timer[kind]/1e9, 'seconds', 'monotonic internal '+kind,
                    role+' process; native and cross-thread durations may overlap', 'available')
        for name, count in data['counters'].items():
            result[f'{role}.{name}.bytes' if name=='rust.transfer_bytes' else f'{role}.{name}.calls'] = Metric(count, 'bytes' if name=='rust.transfer_bytes' else 'calls', 'explicit aggregate at named operation', role+' process', 'available')
    return result


def run_trial(scenario, mode, repetition, warmup, directory, *, inputs=None, config=None, event_engine="python", environment=None):
    config = config or BenchmarkConfig((scenario,))
    directory.mkdir()
    if inputs is None:
        inputs = directory/'inputs'
        materialize(scenario, inputs)
        prepare_probes(scenario, inputs)
    trial_id = trial_identifier(scenario.id, mode, repetition, warmup)
    provenance = collect_provenance(inputs)
    from .engine_policy import scenario_engine,validate_actual_engine
    resolved_engine=scenario_engine(event_engine,scenario.family)
    provenance.update(required_repetitions=config.repetitions, sample_interval_seconds=config.sample_interval_seconds,
                      simulation_horizon_ticks=scenario.horizon, source_delay_ticks=scenario.delay,
                      selected_scalar_probes=scenario.probes, additional_voltage_probes=int(scenario.family == 'mixed' and scenario.probes > 0),
                      timing_boundary='CLI launch to exit; excludes inputs, plan preparation and postchecks')
    descriptor = directory/'descriptor.json'
    descriptor.write_bytes(dumps(dict(schema_version='1.1', scenario=asdict(scenario), inputs=str(inputs.absolute()), mode=mode, trial_id=trial_id,event_engine=resolved_engine)))
    metrics, artifacts, code, status = {}, {}, None, 'measurement_failure'
    try:
        outcome = execute([sys.executable, '-m', 'scripts.performance.trial', str(descriptor.absolute())], directory,
                          timeout=config.timeout_seconds, interval=config.sample_interval_seconds, handshake=True, env=environment)
        code = outcome['exit_code']
        artifacts['log_truncated_bytes'] = outcome['log_truncated_bytes']
        provenance.update(process_id=outcome['process_id'], resource_samples=outcome['resource_samples'])
        metrics = outcome['metrics']
        metrics['wall_seconds'] = Metric(outcome['wall_seconds'], 'seconds', 'monotonic launch-to-exit', 'CLI process tree', 'available')
        if outcome['cancelled']: status = 'cancelled'
        elif outcome['timed_out']: status = 'timeout'
        elif code != 0 or outcome['descendant_failure']: status = 'execution_failure'
        else:
            status = 'semantic_failure'
            semantics = check_semantics(scenario, directory/'simulation')
            artifacts['semantic_checks'] = semantics
            metrics['output_bytes'] = Metric(simulation_size(directory/'simulation'), 'bytes', 'regular file sizes', 'simulation artifacts only', 'available')
            for name in ('events', 'assignments'):
                metrics[name] = Metric(semantics[name], 'records', 'validated saved trace rows', 'simulation', 'available')
            metrics['event_throughput'] = Metric(semantics['events']/outcome['wall_seconds'], 'events/second', 'dispatched trace rows divided by end-to-end wall time', 'CLI process tree', 'available')
            manifest = loads((directory/'simulation/manifest.json').read_bytes())
            actual_engine=validate_actual_engine(manifest,resolved_engine,provenance.get('event_runtime'))
            provenance['event_engine']=dict(requested=event_engine,resolved=resolved_engine,actual=actual_engine)
            provenance['native_run'] = {k: v for k, v in manifest.items() if k.startswith(('ngspice', 'openvaf', 'runtime_profile', 'image_digest', 'base_image'))}
            if mode != 'ordinary':
                status = 'measurement_failure'
                if scenario.family == 'mixed':
                    require((directory/'telemetry/worker').is_dir(), 'mixed worker telemetry missing')
                metrics.update(_internal_metrics(MeasurementRequest(mode, trial_id), directory/'telemetry'))
            else:
                for name in ('callbacks', 'analog_advances', 'logical_synchronization'):
                    metrics[name] = Metric(None, 'calls', 'disabled internal measurement', 'runtime', 'unavailable', 'Available only in separate instrumented/profiled trials.')
            status = 'success'
    except CleanupError:
        raise
    except Exception as exc:
        artifacts['diagnostic'] = str(exc)[-4000:]
    artifacts['simulation'] = 'simulation' if (directory/'simulation').is_dir() else None
    artifacts['log'] = 'process.log'
    trial = TrialRecord(trial_id, scenario.id, mode, repetition, warmup, status, code, metrics, provenance, artifacts)
    (directory/'trial.json').write_bytes(encode_trial(trial))
    return trial


def _loaded_code(arm):
    """Identity of the amsforge package that trials of this arm import, from a fresh process."""
    env = {**os.environ, **({'PYTHONPATH': arm.pythonpath} if arm.pythonpath else {})}
    command = [sys.executable, '-c', 'import json;from scripts.performance.loaded_code import identity;print(json.dumps(identity()))']
    result = subprocess.run(command, capture_output=True, text=True, env=env, check=True,
                            cwd=Path(__file__).resolve().parents[2])
    return json.loads(result.stdout)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--event-engine',choices=('python','rust'),default=None)
    parser.add_argument('--arms', type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        config = parse_config(args.config.read_bytes())
        output = args.output_dir.absolute()
        require(output.parent.is_dir() and not output.exists() and not output.is_symlink(), 'new output directory with existing parent required')
        require(args.arms is None or args.event_engine is None, '--arms cannot be combined with --event-engine')
        from .arms import Arm, interleaved_schedule, parse_arms
        arms = parse_arms(args.arms.read_bytes()) if args.arms is not None else None
    except (ValueError, OSError) as exc:
        print(f'performance: {exc}', file=sys.stderr)
        return 2
    engine = args.event_engine or 'python'
    lanes = list(arms) if arms is not None else [Arm('single', None, engine)]
    stage = Path(tempfile.mkdtemp(prefix=f'.{output.name}.performance-', dir=output.parent))
    trees = [stage/arm.label if arms is not None else stage for arm in lanes]
    cleanup_verified = True
    trials = [[] for _ in lanes]
    try:
        for tree, arm in zip(trees, lanes):
            tree.mkdir(exist_ok=True)
            (tree/'inputs').mkdir(); (tree/'trials').mkdir()
            (tree/'resolved-config.json').write_bytes(dumps({'schema_version':'1.0', **asdict(config)}))
            environment = collect_provenance(tree/'inputs')
            environment['event_engine_policy'] = arm.event_engine
            (tree/'environment.json').write_bytes(dumps(environment))
            if arms is not None:
                (tree/'loaded-code.json').write_bytes(dumps(_loaded_code(arm)))
        if arms is not None:
            schedule = interleaved_schedule(config, arms)
        else:
            schedule = []
            for scenario in config.scenarios:
                schedule += [(scenario, 'ordinary', n, True, 0) for n in range(config.warmups)]
                schedule += [(scenario, 'ordinary', n, False, 0) for n in range(config.repetitions)]
                schedule += [(scenario, 'instrumented', 0, False, 0), (scenario, 'profiled', 0, False, 0)]
        prepared = set()
        for scenario, mode, repetition, warmup, index in schedule:
            if scenario.id not in prepared:
                prepared.add(scenario.id)
                for tree in trees:
                    materialize(scenario, tree/'inputs'/scenario.id); prepare_probes(scenario, tree/'inputs'/scenario.id)
            arm, tree = lanes[index], trees[index]
            name = trial_identifier(scenario.id, mode, repetition, warmup)
            trial = run_trial(scenario, mode, repetition, warmup, tree/'trials'/name, inputs=tree/'inputs'/scenario.id, config=config,
                              event_engine=arm.event_engine, environment={'PYTHONPATH': arm.pythonpath} if arm.pythonpath else None)
            trials[index].append(trial)
            print(f'{arm.label}/{name}: {trial.status}' if arms is not None else f'{name}: {trial.status}', flush=True)
            if trial.status == 'cancelled':
                raise KeyboardInterrupt()
        expected = len(config.scenarios)*(config.warmups+config.repetitions+2)
        statuses = []
        for tree, rows in zip(trees, trials):
            summary = summarize(tuple(rows))
            require(len(rows) == expected, 'incomplete trial schedule')
            (tree/'summary.json').write_bytes(dumps(summary))
            (tree/'report.md').write_text(render_markdown(summary))
            statuses.append(summary['status'])
        _publish_new_directory(stage, output)
        return 0 if all(status == 'success' for status in statuses) else 1
    except CleanupError as exc:
        cleanup_verified = False
        (stage/'failure.txt').write_text(str(exc))
        print(f'performance: {exc}; retained {stage}', file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        (stage/'failure.txt').write_text('cancelled')
        cleanup_verified = False
        print(f'performance: cancelled; retained {stage}', file=sys.stderr)
        return 130
    except Exception as exc:
        cleanup_verified = False
        try: (stage/'failure.txt').write_text(f'{type(exc).__name__}: {exc}')
        except OSError: pass
        print(f'performance: {exc}; retained {stage}', file=sys.stderr)
        return 1
    finally:
        if cleanup_verified and stage.exists():
            shutil.rmtree(stage)


if __name__ == '__main__':
    raise SystemExit(main())

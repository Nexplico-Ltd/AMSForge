# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Whole native worker execution against the prepared Python reference."""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests.backend.test_native_cosim_abi import pinned_native_environment
from tests.backend.test_prepared_mixed_execution import job_fixture, scientific_equal


@pytest.fixture(scope='module')
def native_worker(pinned_native_environment):
    root = Path(__file__).resolve().parents[2]
    build = subprocess.run(['cargo', 'build', '--manifest-path', str(root / 'native/cosim-worker/Cargo.toml'),
                            '--locked', '--offline'], capture_output=True, text=True, timeout=180)
    assert build.returncode == 0, build.stdout + build.stderr
    target = os.environ.get('CARGO_TARGET_DIR') or root / 'native/cosim-worker/target'
    return Path(target).resolve() / 'debug/amsforge-cosim-worker'


def invoke(worker, descriptor, result, record, *, env=None, cancelled=False):
    read, write = os.pipe()
    if cancelled:
        os.close(write)
    try:
        return subprocess.run([str(worker), 'run', '--bundle', str(descriptor), '--result', str(result),
                               '--record', str(record), '--supervisor-fd', str(read)],
                              pass_fds=(read,), capture_output=True, text=True, timeout=120, env=env)
    finally:
        os.close(read)
        if not cancelled:
            os.close(write)


@pytest.mark.parametrize('probes', [0, 16])
def test_native_result_has_required_artifact_inventory(native_worker, tmp_path, probes, monkeypatch):
    from amsforge.prepared_mixed.prepare import prepare_mixed, write_prepared_bundle
    job = replace(job_fixture(tmp_path, probes=probes), until_tick=4)
    # Give the physical capacitor a DC path; the protocol-only fixture is floating.
    job = replace(job, deck_bytes=job.deck_bytes.replace(b'N1 out', b'Rbias out 0 1000\nN1 out'))
    descriptor = write_prepared_bundle(tmp_path / 'prepared', prepare_mixed(job), nonce=job.nonce)
    reference = tmp_path / 'reference'
    read, write = os.pipe()
    try:
        oracle = subprocess.run([sys.executable, '-c',
            'import faulthandler,sys; from pathlib import Path; '
            'from amsforge.prepared_mixed.python_worker import run_prepared_python; '
            'faulthandler.dump_traceback_later(20); '
            'sys.exit(run_prepared_python(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]),int(sys.argv[4]),event_engine="python"))',
            str(descriptor), str(reference), str(tmp_path / 'python-terminal.json'), str(read)],
            pass_fds=(read,), capture_output=True, text=True, timeout=40)
        assert oracle.returncode == 0, oracle.stdout + oracle.stderr
    finally:
        os.close(read)
        os.close(write)
    from amsforge.runtime.rust_core.native_worker import snapshot
    selected = snapshot(native_worker)
    result, record = tmp_path / 'native', tmp_path / 'terminal.json'
    execution = invoke(native_worker, descriptor, result, record)
    assert execution.returncode == 0, execution.stdout + execution.stderr
    scientific_equal(reference, result)
    terminal = json.loads(record.read_bytes())
    assert terminal['status'] == 'success' and terminal['nonce'] == job.nonce
    assert terminal['input_sha256'] == json.loads((tmp_path / 'python-terminal.json').read_bytes())['input_sha256']
    assert set(terminal['result_sha256']) == {p.relative_to(result).as_posix() for p in result.rglob('*') if p.is_file()}
    for name, digest in terminal['result_sha256'].items():
        assert hashlib.sha256((result / name).read_bytes()).hexdigest() == digest
    manifest = json.loads((result / 'manifest.json').read_bytes())
    assert manifest['event_engine']['implementation'] == 'native-worker'
    assert manifest['ngspice_thread_policy']['observed'] == 1
    assert manifest['ngspice_storage_capability']['library_sha256'] == manifest['ngspice_shared_library_sha256']
    build_bytes = (result / 'native-build-identity.json').read_bytes()
    build = json.loads(build_bytes)
    assert hashlib.sha256(build_bytes).hexdigest() == manifest['cosim_backend']['build_identity_sha256']
    assert build['linked_ngspice']['library_sha256'] == manifest['ngspice_shared_library_sha256']
    assert build['linked_zlib']['version'] == __import__('zlib').ZLIB_RUNTIME_VERSION
    assert hashlib.sha256(Path(build['linked_zlib']['library_path']).read_bytes()).hexdigest() == build['linked_zlib']['library_sha256']
    from amsforge.runtime.rust_core.native_worker import snapshot
    from amsforge.project_job_publish import validate_worker_result
    from amsforge.project_job_supervisor import WorkerOutcome
    import time
    outcome = WorkerOutcome(0, False, True, False, False, time.monotonic()+60, .1, 0, 0, 0, 0, 0., 0., 0.)
    import importlib
    original_import = importlib.import_module
    def checked_import(name, *args, **kwargs):
        if name.startswith('amsforge_rust_runtime'):
            raise AssertionError('native parent validation imported PyO3')
        return original_import(name, *args, **kwargs)
    monkeypatch.setattr(importlib, 'import_module', checked_import)
    assert validate_worker_result(replace(job, event_engine='rust'), outcome, result, record,
        native_identity=selected, prepared_bundle_sha256=hashlib.sha256(descriptor.read_bytes()).hexdigest()) == manifest
    if probes == 0:
        baseline_manifest = (result / 'manifest.json').read_bytes()
        baseline_build = (result / 'native-build-identity.json').read_bytes()
        baseline_terminal = record.read_bytes()
        for damage in ('worker', 'core', 'bundle', 'build', 'build-type'):
            changed = json.loads(baseline_manifest)
            modified_build = json.loads(baseline_build)
            if damage in ('worker', 'core'):
                key = 'worker_sha256' if damage == 'worker' else 'core_source_sha256'
                changed['event_engine'][key] = '0'*64
            elif damage == 'bundle':
                changed['cosim_backend']['prepared_bundle_sha256'] = '0'*64
            else:
                if damage == 'build':
                    modified_build['worker_source_sha256'] = '0'*64
                else:
                    modified_build['compiler_pin_matches'] = 1
                content = json.dumps(modified_build).encode()
                (result / 'native-build-identity.json').write_bytes(content)
                changed['cosim_backend']['build_identity_sha256'] = hashlib.sha256(content).hexdigest()
            (result / 'manifest.json').write_text(json.dumps(changed))
            terminal = json.loads(baseline_terminal)
            terminal['result_sha256'] = {p.relative_to(result).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                                         for p in result.rglob('*') if p.is_file()}
            record.write_text(json.dumps(terminal))
            with pytest.raises(ValueError):
                validate_worker_result(replace(job, event_engine='rust'), outcome, result, record,
                    native_identity=selected, prepared_bundle_sha256=hashlib.sha256(descriptor.read_bytes()).hexdigest())
            (result / 'manifest.json').write_bytes(baseline_manifest)
            (result / 'native-build-identity.json').write_bytes(baseline_build)
            record.write_bytes(baseline_terminal)


def test_project_cli_launches_native_worker_without_importing_extension(native_worker,tmp_path,monkeypatch):
    from amsforge.cli import main
    job=job_fixture(tmp_path)
    job=replace(job,until_tick=4,deck_bytes=job.deck_bytes.replace(b'N1 out',b'Rbias out 0 1000\nN1 out'))
    project=job.project.manifest_path
    bridges=tmp_path/'bridges.json';bridges.write_bytes(job.config_bytes)
    deck=tmp_path/'deck.cir';deck.write_bytes(job.deck_bytes)
    monkeypatch.setenv('AMSFORGE_NATIVE_COSIM_WORKER',str(native_worker))
    import importlib
    original=importlib.import_module
    def no_extension(name,*args,**kwargs):
        if name.startswith('amsforge_rust_runtime'):
            raise AssertionError('native CLI path imported the optional Rust extension')
        return original(name,*args,**kwargs)
    monkeypatch.setattr(importlib,'import_module',no_extension)
    output=tmp_path/'cli-native-result'
    assert main(['simulate','--project',str(project),'--bridges',str(bridges),
        '--testbench',str(deck),'--until-tick','4','--cosim-backend','rust-native',
        '--output-dir',str(output)])==0
    manifest=json.loads((output/'manifest.json').read_bytes())
    assert manifest['cosim_backend']['kind']=='rust-native'
    assert manifest['event_engine']['implementation']=='native-worker'


@pytest.mark.parametrize('backend,engine',[('python','python'),('rust-hybrid','rust')])
def test_project_cli_routes_prepared_python_workers(native_worker,tmp_path,backend,engine):
    if engine=='rust':
        pytest.importorskip('amsforge_rust_runtime')
    from amsforge.cli import main
    job=job_fixture(tmp_path)
    job=replace(job,until_tick=4,deck_bytes=job.deck_bytes.replace(b'N1 out',b'Rbias out 0 1000\nN1 out'))
    bridges=tmp_path/'bridges.json';bridges.write_bytes(job.config_bytes)
    deck=tmp_path/'deck.cir';deck.write_bytes(job.deck_bytes)
    argv=['simulate','--project',str(job.project.manifest_path),'--bridges',str(bridges),
        '--testbench',str(deck),'--until-tick','4','--cosim-backend',backend]
    if engine=='rust':
        argv.extend(['--event-engine','rust'])
    output=tmp_path/f'cli-{backend}'
    assert main([*argv,'--output-dir',str(output)])==0
    manifest=json.loads((output/'manifest.json').read_bytes())
    assert manifest['cosim_backend']['kind']==backend
    assert manifest['cosim_backend']['prepared_bundle_sha256']
    identity=(output/'prepared-worker-identity.json').read_bytes()
    assert hashlib.sha256(identity).hexdigest()==manifest['cosim_backend']['build_identity_sha256']


@pytest.mark.parametrize('mode',['instrumented','profiled'])
def test_native_cli_records_supervised_worker_measurement(native_worker,tmp_path,monkeypatch,mode):
    from amsforge.cli import main
    from amsforge.performance.model import MeasurementRequest
    from amsforge.performance.worker import run_measured_worker,validate_measurement
    job=job_fixture(tmp_path)
    deck=tmp_path/'measurement-deck.cir'
    deck.write_bytes(job.deck_bytes.replace(b'N1 out',b'Rbias out 0 1000\nN1 out'))
    bridges=tmp_path/'measurement-bridges.json';bridges.write_bytes(job.config_bytes)
    monkeypatch.setenv('AMSFORGE_NATIVE_COSIM_WORKER',str(native_worker))
    output=tmp_path/'measurement-result'
    argv=['simulate','--project',str(job.project.manifest_path),'--bridges',str(bridges),
        '--testbench',str(deck),'--until-tick','4','--cosim-backend','rust-native',
        '--output-dir',str(output)]
    request=MeasurementRequest(mode,'native-worker')
    measurements=tmp_path/'outer-measurement'
    assert run_measured_worker(request,measurements,lambda:main(argv))==0
    worker_files=validate_measurement(request,measurements/'worker')
    expected={'metrics.json','index.json'}
    if mode=='profiled':
        expected.update({'profile.pstats','profile.txt'})
    assert {path.name for path in worker_files}==expected
    metrics=json.loads((measurements/'worker/metrics.json').read_bytes())
    assert metrics['trial_id']=='native-worker' and metrics['timers']['execution']['calls']==1


def test_openvaf_failure_keeps_logs_without_publishing(native_worker, tmp_path):
    from amsforge.prepared_mixed.prepare import prepare_mixed, write_prepared_bundle
    job = job_fixture(tmp_path)
    descriptor = write_prepared_bundle(tmp_path / 'prepared', prepare_mixed(job), nonce=job.nonce)
    tools = tmp_path / 'tools'
    tools.mkdir()
    compiler = tools / 'openvaf'
    compiler.write_text('#!/bin/sh\necho intentional-compiler-failure >&2\nexit 1\n')
    compiler.chmod(0o755)
    result, record = tmp_path / 'native', tmp_path / 'terminal.json'
    execution = invoke(native_worker, descriptor, result, record, env=dict(os.environ, PATH=str(tools)))
    assert execution.returncode == 1
    assert not record.exists()
    assert (result / 'openvaf.stderr').read_text() == 'intentional-compiler-failure\n'
    assert not (result / 'manifest.json').exists()
    assert not job.output.exists()


def test_dead_supervisor_prevents_execution(native_worker, tmp_path):
    from amsforge.prepared_mixed.prepare import prepare_mixed, write_prepared_bundle
    job = job_fixture(tmp_path)
    descriptor = write_prepared_bundle(tmp_path / 'prepared', prepare_mixed(job), nonce=job.nonce)
    result, record = tmp_path / 'native', tmp_path / 'terminal.json'
    execution = invoke(native_worker, descriptor, result, record, cancelled=True)
    assert execution.returncode != 0
    assert not result.exists() and not record.exists()


def test_supervisor_disconnect_interrupts_compiler(native_worker, tmp_path):
    import signal
    import time
    from amsforge.prepared_mixed.prepare import prepare_mixed, write_prepared_bundle
    job = job_fixture(tmp_path)
    descriptor = write_prepared_bundle(tmp_path / 'prepared', prepare_mixed(job), nonce=job.nonce)
    tools = tmp_path / 'tools'
    tools.mkdir()
    compiler = tools / 'openvaf'
    compiler.write_text('#!/bin/sh\necho started\nexec /bin/sleep 30\n')
    compiler.chmod(0o755)
    result, record = tmp_path / 'native', tmp_path / 'terminal.json'
    read, write = os.pipe()
    process = subprocess.Popen([str(native_worker), 'run', '--bundle', str(descriptor), '--result', str(result),
                                '--record', str(record), '--supervisor-fd', str(read)],
                               env=dict(os.environ, PATH=str(tools)), pass_fds=(read,),
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    os.close(read)
    try:
        deadline = time.monotonic() + 5
        while not (result / 'openvaf.stdout').exists() or (result / 'openvaf.stdout').stat().st_size == 0:
            assert process.poll() is None
            assert time.monotonic() < deadline
            time.sleep(.01)
        os.close(write)
        write = None
        process.communicate(timeout=3)
        assert process.returncode != 0
        assert not record.exists()
        assert not (result / 'manifest.json').exists()
    finally:
        if write is not None:
            os.close(write)
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
        process.communicate()


def test_solver_evidence_comes_from_actual_runtime(native_worker, tmp_path):
    from amsforge.prepared_mixed.prepare import prepare_mixed, write_prepared_bundle
    from amsforge.backends.ngspice.solver_evidence import validate_solver_evidence
    job = replace(job_fixture(tmp_path), until_tick=4,
                  solver_profile_bytes=b'{"schema_version":"1.0","backend":"ngspice","options":{"reltol":1e-9,"abstol":1e-15,"vntol":1e-12}}')
    job = replace(job, deck_bytes=job.deck_bytes.replace(b'N1 out', b'Rbias out 0 1000\nN1 out'))
    descriptor = write_prepared_bundle(tmp_path / 'prepared', prepare_mixed(job), nonce=job.nonce)
    result, record = tmp_path / 'native', tmp_path / 'terminal.json'
    execution = invoke(native_worker, descriptor, result, record)
    assert execution.returncode == 0, execution.stderr
    manifest = json.loads((result / 'manifest.json').read_bytes())
    block = manifest['ngspice_solver']
    artifacts = {name: (result / name).read_bytes() for name in block['artifacts']}
    assert artifacts['inputs/solver-profile.json'] == job.solver_profile_bytes
    assert validate_solver_evidence(block, artifacts=artifacts, original_deck=job.deck_bytes,
                                   max_step_seconds=prepare_mixed(job).backend.max_step_seconds,
                                   save_none=True).reltol == 1e-9


def test_source_cross_result_contains_actual_baseline_and_notifications(native_worker, tmp_path, monkeypatch):
    from amsforge.project import load_project
    from amsforge.project_job_protocol import capture_job
    from amsforge.prepared_mixed.prepare import prepare_mixed, write_prepared_bundle
    from amsforge.backends.ngspice.source_cross import validate_source_cross_evidence
    from tests.cross_helpers import cross_project
    project, config, deck = cross_project(tmp_path)
    job = capture_job(load_project(project), config.read_bytes(), deck.read_bytes(), None, None, 2000,
                      tmp_path / 'public', 'cross-native', config_path=config, deck_path=deck)
    prepared = prepare_mixed(job)
    descriptor = write_prepared_bundle(tmp_path / 'prepared', prepared, nonce=job.nonce)
    result, record = tmp_path / 'native', tmp_path / 'terminal.json'
    from amsforge.runtime.rust_core.native_worker import snapshot
    selected = snapshot(native_worker)
    execution = invoke(native_worker, descriptor, result, record)
    assert execution.returncode == 0, execution.stderr
    manifest = json.loads((result / 'manifest.json').read_bytes())
    from amsforge.backends.ngspice.source_cross import source_cross_evidence
    inventory = source_cross_evidence(prepared.module, prepared.backend.cross,
                                     manifest['source_cross_events']['capability'])['inventory']
    assert json.dumps(manifest['source_cross_events']['inventory'], sort_keys=True) == json.dumps(inventory, sort_keys=True)
    validate_source_cross_evidence(manifest['source_cross_events'], inventory=inventory,
                                   library_sha256=manifest['ngspice_shared_library_sha256'])
    baseline = json.loads((result / 'source-cross-baseline.json').read_bytes())
    assert baseline['time'] == {'numerator': 0, 'denominator': 1}
    assert baseline['monitors'][0]['side'] == -1
    notifications = [json.loads(line) for line in (result / 'source-cross-notifications.ndjson').read_text().splitlines()]
    assert len(notifications) == 2
    assert all(row['direction'] == 1 for row in notifications)
    assert (result / 'inputs/sources/source.vams').read_bytes() == job.project.sources[0].content
    for source in job.project.sources:
        source.path.unlink()
    project.unlink()
    config.unlink()
    deck.unlink()
    import builtins
    original = builtins.__import__
    def checked(name, *args, **kwargs):
        if name.startswith('amsforge_rust_runtime'):
            raise AssertionError('native saved replay imported PyO3')
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', checked)
    from amsforge.verification.source_cross import validate_saved_source_cross
    assert validate_saved_source_cross(result)['status'] == 'verified'
    from amsforge.project_job_publish import validate_worker_result
    from amsforge.project_job_supervisor import WorkerOutcome
    import time
    outcome = WorkerOutcome(0, False, True, False, False, time.monotonic()+60, .1, 0, 0, 0, 0, 0., 0., 0.)
    validate_worker_result(replace(job,event_engine='rust'),outcome,result,record,
                           native_identity=selected,prepared_bundle_sha256=hashlib.sha256(descriptor.read_bytes()).hexdigest())


@pytest.mark.parametrize('damage', [False, True])
def test_cdr_worker_preflights_grid_before_compilation(native_worker, tmp_path, damage):
    from amsforge.project import load_project
    from amsforge.project_job_protocol import capture_job
    from amsforge.prepared_mixed.prepare import prepare_mixed, write_prepared_bundle
    from tests.backend.test_prepared_mixed_execution import rehash_payload
    root = Path(__file__).resolve().parents[2] / 'benchmarks/cdr'
    config, deck = root / 'bridges.json', root / 'testbench.cir'
    job = capture_job(load_project(root / 'project.json'), config.read_bytes(), deck.read_bytes(),
                      None, None, 4096000000, tmp_path / 'public', 'native-cdr', config_path=config, deck_path=deck)
    descriptor = write_prepared_bundle(tmp_path / 'prepared', prepare_mixed(job), nonce=job.nonce)
    if damage:
        rehash_payload(descriptor, 'observations', lambda data: data['observation_times'].update(stop=['0', '1']))
    tools = tmp_path / 'tools'
    tools.mkdir()
    compiler = tools / 'openvaf'
    compiler.write_text('#!/bin/sh\necho intentional-cdr-compile-stop >&2\nexit 1\n')
    compiler.chmod(0o755)
    result, record = tmp_path / 'native', tmp_path / 'terminal.json'
    execution = invoke(native_worker, descriptor, result, record, env=dict(os.environ, PATH=str(tools)))
    assert execution.returncode != 0 and not record.exists()
    if damage:
        assert not result.exists()
    else:
        assert (result / 'openvaf.stderr').read_text() == 'intentional-cdr-compile-stop\n'


@pytest.mark.parametrize('directory', ['terminal-parent', 'result', 'inputs/sources'])
def test_terminal_directory_fsync_failure_leaves_no_success(native_worker, tmp_path, directory):
    shim = tmp_path / 'fail_directory_sync.c'
    condition = 'n>0 && strncmp(strrchr(path,47)+1,"amsforge-native-",16)==0' if directory == 'terminal-parent' else ('n>0 && n>=6 && strcmp(path+n-6,"result")==0' if directory == 'result' else 'n>0 && n>=14 && strcmp(path+n-14,"inputs/sources")==0')
    shim.write_text('''#define _GNU_SOURCE
#include <dlfcn.h>
#include <sys/stat.h>
#include <unistd.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
int fsync(int fd) {
    struct stat st;
    char link[64], path[4096];
    snprintf(link,sizeof(link),"/proc/self/fd/%d",fd);
    ssize_t n=readlink(link,path,sizeof(path)-1);
    if(n>0)path[n]=0;
    if (fstat(fd,&st)==0 && S_ISDIR(st.st_mode) && (CONDITION)) { errno=EIO; return -1; }
    int (*real_fsync)(int) = dlsym(RTLD_NEXT,"fsync");
    return real_fsync(fd);
}
'''.replace('CONDITION', condition))
    library = tmp_path / 'fail_directory_sync.so'
    subprocess.run(['cc', '-shared', '-fPIC', str(shim), '-o', str(library), '-ldl'], check=True,
                   capture_output=True, text=True)
    project = Path(__file__).resolve().parents[2]
    build = subprocess.run(['cargo', 'test', '--manifest-path', str(project / 'native/cosim-worker/Cargo.toml'),
                            '--locked', '--offline', '--test', 'finalize', '--no-run', '--message-format=json'],
                           capture_output=True, text=True, timeout=120)
    assert build.returncode == 0, build.stdout + build.stderr
    executables = [json.loads(line)['executable'] for line in build.stdout.splitlines()
                   if json.loads(line).get('reason') == 'compiler-artifact' and json.loads(line).get('executable')
                   and json.loads(line)['target']['name'] == 'finalize']
    assert len(executables) == 1
    case = 'failed_terminal_directory_sync_leaves_no_success_record' if directory == 'terminal-parent' else 'failed_result_directory_sync_leaves_no_success_record'
    run = subprocess.run([executables[0], case,
                          '--exact', '--ignored'], env=dict(os.environ, LD_PRELOAD=str(library)),
                         capture_output=True, text=True, timeout=30)
    assert 'running 1 test' in run.stdout
    assert run.returncode == 0, run.stdout + run.stderr


@pytest.mark.parametrize('cancel', [False, True])
def test_version_probe_obeys_budget_and_supervisor(native_worker, tmp_path, cancel):
    import shlex
    import shutil
    import signal
    import time
    from amsforge.prepared_mixed.prepare import prepare_mixed, write_prepared_bundle
    job = replace(job_fixture(tmp_path), until_tick=4)
    config = json.loads(job.config_bytes)
    config['backends']['ngspice']['wall_timeout_seconds'] = 60 if cancel else 20
    job = replace(job, config_bytes=json.dumps(config).encode(),
                  deck_bytes=job.deck_bytes.replace(b'N1 out', b'Rbias out 0 1000\nN1 out'))
    descriptor = write_prepared_bundle(tmp_path / 'prepared', prepare_mixed(job), nonce=job.nonce)
    tools = tmp_path / 'tools'
    tools.mkdir()
    (tools / 'openvaf').symlink_to(shutil.which('openvaf'))
    marker = tmp_path / 'version-started'
    tool = tools / 'ngspice'
    tool.write_text('#!/bin/sh\necho started > ' + shlex.quote(str(marker)) + '\necho ngspice-47\nexec /bin/sleep 25\n')
    tool.chmod(0o755)
    result, record = tmp_path / 'native', tmp_path / 'terminal.json'
    read, write = os.pipe()
    process = subprocess.Popen([str(native_worker), 'run', '--bundle', str(descriptor), '--result', str(result),
                                '--record', str(record), '--supervisor-fd', str(read)],
                               env=dict(os.environ, PATH=str(tools) + ':' + os.environ['PATH']), pass_fds=(read,),
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    os.close(read)
    try:
        if cancel:
            limit = time.monotonic() + 20
            while not marker.exists():
                assert process.poll() is None
                assert time.monotonic() < limit
                time.sleep(.01)
            os.close(write)
            write = None
        _, stderr = process.communicate(timeout=3 if cancel else 35)
        assert marker.exists(), stderr.decode()
        assert process.returncode != 0, stderr.decode()
        assert not record.exists()
        if not cancel:
            assert b'deadline' in stderr
    finally:
        if write is not None:
            os.close(write)
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
        process.communicate()

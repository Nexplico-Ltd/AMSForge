# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Internal complete mixed-project worker for a supervising parent process."""

from functools import partial
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys

from amsforge.backends.ngspice.supervised_adapter import SupervisedNgspiceAdapter
from amsforge.bridges.config import parse_bridge_config
from amsforge.project_commands import _run_project_simulation_in_process
from amsforge.project_job_protocol import read_job_bundle


def _hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _artifact_hashes(result: Path) -> dict[str, str]:
    hashes = {}
    for path in sorted(result.rglob('*')):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError(f"worker result has unsupported artifact {path}")
        if path.is_file():
            hashes[path.relative_to(result).as_posix()] = _hash_file(path)
    if 'manifest.json' not in hashes:
        raise ValueError('worker result is missing manifest.json')
    return hashes


def run_job_worker(descriptor: Path, private_result: Path, record: Path,
                   supervisor_fd: int, *, prepared_execution=None, event_engine=None, adapter_factory=None,
                   cosim_backend_kind=None, prepared_bundle_sha256=None) -> int:
    """Execute a captured project and write a terminal record on success only."""
    if type(supervisor_fd) is not int or supervisor_fd < 0:
        raise ValueError('worker requires a supervisor pipe')
    try:
        if not stat.S_ISFIFO(os.fstat(supervisor_fd).st_mode):
            raise ValueError('worker requires a supervisor pipe')
    except OSError as exc:
        raise ValueError('worker requires a supervisor pipe') from exc
    result = Path(private_result)
    record = Path(record)
    if result.exists() or record.exists() or result.is_symlink() or record.is_symlink():
        raise ValueError('worker private output must be new')
    job = read_job_bundle(descriptor) if prepared_execution is None else prepared_execution.job
    if event_engine is not None:
        if event_engine not in ('python','rust'):raise ValueError('unknown prepared event engine')
        job=replace(job,event_engine=event_engine)
    try:
        config = parse_bridge_config(job.config_bytes.decode('utf-8'),
                                     str(job.config_path or '<captured-bridges>'))
        factory = adapter_factory or partial(SupervisedNgspiceAdapter, supervisor_fd=supervisor_fd)
        def execute():
            prepared_options={'prepared_execution':prepared_execution} if prepared_execution is not None else {}
            if cosim_backend_kind is not None:
                prepared_options.update(cosim_backend_kind=cosim_backend_kind,
                                        prepared_bundle_sha256=prepared_bundle_sha256)
            _run_project_simulation_in_process(
                job.project, config, result, until_tick=job.until_tick,
                config_bytes=job.config_bytes, deck_bytes=job.deck_bytes,
                policy_bytes=job.policy_bytes,
                solver_profile_bytes=job.solver_profile_bytes,
                adapter_factory=factory,probe_plan_bytes=job.probe_plan_bytes,
                recording_policy_bytes=job.recording_policy_bytes,
                probe_plan_path=job.probe_plan_path,recording_policy_path=job.recording_policy_path,event_engine=job.event_engine,**prepared_options)
            return 0
        if job.measurement_request is None:
            execute()
        else:
            from amsforge.performance.worker import run_measured_worker
            run_measured_worker(job.measurement_request, record.parent / "measurement", execute)
        hashes = _artifact_hashes(result)
        inputs = {
            'project': job.project.manifest_sha256,
            'config': _hash(job.config_bytes),
            'deck': _hash(job.deck_bytes),
            'policy': _hash(job.policy_bytes) if job.policy_bytes is not None else None,
            'solver': _hash(job.solver_profile_bytes) if job.solver_profile_bytes is not None else None,
            'sources': {str(source.path): source.sha256 for source in job.project.sources},
        }
        if job.probe_plan_bytes is not None:
            inputs.update({'probe-plan':_hash(job.probe_plan_bytes),'recording-policy':_hash(job.recording_policy_bytes)})
        terminal = {'schema_version': '1.0', 'status': 'success', 'nonce': job.nonce,
                    'input_sha256': inputs, 'result_sha256': hashes}
        temporary = record.with_name(record.name + '.tmp')
        temporary.write_text(json.dumps(terminal, sort_keys=True, indent=2) + '\n', encoding='utf-8')
        os.replace(temporary, record)
        return 0
    except BaseException:
        if result.exists():
            shutil.rmtree(result)
        record.unlink(missing_ok=True)
        record.with_name(record.name + '.tmp').unlink(missing_ok=True)
        raise


def main() -> int:
    if len(sys.argv) != 5:
        print('internal project worker requires descriptor, result, record and supervisor fd', file=sys.stderr)
        return 2
    try:
        return run_job_worker(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4]))
    except Exception as exc:
        diagnostic = getattr(exc, 'diagnostic', None)
        span = diagnostic.span if diagnostic is not None else getattr(exc, 'span', None)
        message = str(exc)
        if span is not None:
            message = f'{span.path}:{span.start.line}:{span.start.column}: {message}'
        print(f'amsforge project worker: {message}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

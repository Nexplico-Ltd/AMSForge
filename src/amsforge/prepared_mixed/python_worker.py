# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Reference prepared worker retaining the existing independent terminal contract."""
from functools import partial
import argparse
from pathlib import Path
import sys
from amsforge.backends.ngspice.supervised_adapter import SupervisedNgspiceAdapter
from amsforge.project_job_worker import run_job_worker
from .prepare import read_prepared_bundle


def run_prepared_python(descriptor, result, record, supervisor_fd, *, event_engine, backend_kind=None):
    if backend_kind is None:
        backend_kind='python' if event_engine=='python' else 'rust-hybrid'
    descriptor=Path(descriptor)
    prepared,prepared_digest=read_prepared_bundle(descriptor,with_digest=True)
    return run_job_worker(descriptor,result,record,supervisor_fd,
        prepared_execution=prepared,event_engine=event_engine,
        adapter_factory=partial(SupervisedNgspiceAdapter,supervisor_fd=supervisor_fd),
        cosim_backend_kind=backend_kind,prepared_bundle_sha256=prepared_digest)


def main():
    parser=argparse.ArgumentParser(prog='amsforge-prepared-python-worker')
    parser.add_argument('--bundle',required=True)
    parser.add_argument('--result',required=True)
    parser.add_argument('--record',required=True)
    parser.add_argument('--supervisor-fd',required=True,type=int)
    parser.add_argument('--backend',required=True,choices=('python','rust-hybrid'))
    args=parser.parse_args()
    try:
        return run_prepared_python(args.bundle,args.result,args.record,args.supervisor_fd,
            event_engine='python' if args.backend=='python' else 'rust',backend_kind=args.backend)
    except Exception as exc:
        print(f'amsforge prepared worker: {exc}',file=sys.stderr)
        return 1


if __name__=='__main__':
    raise SystemExit(main())

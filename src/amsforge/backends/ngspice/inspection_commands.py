# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Thin public interface to backend environment inspection."""
import argparse
from dataclasses import asdict
import math
from pathlib import Path
import sys
from .inspection import inspect_ngspice
from .inspection_evidence import canonical


def _positive(value):
    try: number=float(value)
    except ValueError as exc: raise argparse.ArgumentTypeError('expected positive finite seconds') from exc
    if not math.isfinite(number) or number<=0: raise argparse.ArgumentTypeError('expected positive finite seconds')
    return number


def register_backend_commands(commands):
    backend=commands.add_parser('backend',help='inspect installed backend capabilities')
    actions=backend.add_subparsers(dest='backend_command',required=True)
    inspect=actions.add_parser('inspect',help='inspect a selected native installation')
    inspect.add_argument('backend',choices=('ngspice',))
    inspect.add_argument('--library',required=True,type=Path,metavar='PATH')
    inspect.add_argument('--output-dir',required=True,type=Path,metavar='DIR')
    inspect.add_argument('--format',choices=('text','json'),default='text')
    inspect.add_argument('--probe-timeout',type=_positive,default=15.0,metavar='SECONDS')
    inspect.add_argument('--timeout',type=_positive,default=120.0,metavar='SECONDS')


def run_backend_command(args):
    try:
        report=inspect_ngspice(args.library,args.output_dir,probe_timeout=args.probe_timeout,timeout=args.timeout)
    except (OSError,ValueError) as exc:
        print(f'amsforge backend inspect: output or inspection error: {exc}',file=sys.stderr)
        return 2
    if args.format=='json':
        print(canonical(dict(report=asdict(report),output_dir=str(args.output_dir))).decode(),end='')
    else:
        print(f'ngspice inspection: {report.status}')
        for check in report.checks:
            print(f'  {check.id}: {check.status} ({check.code})')
        print('Qualified native source mappings: none')
        print(f'Evidence: {args.output_dir}')
    return 0 if report.status=='pass' else 1

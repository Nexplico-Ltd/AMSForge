# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Headless saved-recording export commands with explicit encoding errors."""
from pathlib import Path
import sys
from .export import export_recording
from .model import RecordingError
from .policy import decimal_time


def register_export_command(subcommands):
    parser = subcommands.add_parser('export', help='export completed recorded observations without simulation')
    parser.add_argument('--run', required=True, metavar='DIR')
    parser.add_argument('--format', required=True, choices=('csv', 'fst'))
    parser.add_argument('--output-dir', required=True, metavar='DIR')
    parser.add_argument('--signal', action='append', metavar='ID')
    parser.add_argument('--tick-period', metavar='SECONDS', help='exact event-only FST tick period')


def run_export_command(args):
    try:
        period = decimal_time(args.tick_period, positive=True) if args.tick_period is not None else None
        result = export_recording(Path(args.run), Path(args.output_dir), format=args.format,
            signal_ids=tuple(args.signal) if args.signal is not None else None, tick_period=period)
        print(f'completed {args.format} export: {result}')
        return 0
    except RecordingError as exc:
        print(f'amsforge probe export: {exc.code}: {exc}', file=sys.stderr)
        return 1 if exc.code in ('FST_EXECUTION', 'FST_UNAVAILABLE') else 2
    except OSError as exc:
        print(f'amsforge probe export: {exc}', file=sys.stderr)
        return 1
    except Exception as exc:
        print(f'amsforge probe export: RECORDING_INTERNAL: {exc}', file=sys.stderr)
        return 1

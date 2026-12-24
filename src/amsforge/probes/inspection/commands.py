# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Headless saved-run inspection command and stable exit classifications."""
from fractions import Fraction
from pathlib import Path
import sqlite3
import json
import os
import sys
from amsforge.probes.recording.policy import decimal_time
from amsforge.probes.recording.model import RecordingError
from .model import InspectionError, InspectionQuery
from .publish import publish_inspection


def register_inspect_command(subcommands):
    parser = subcommands.add_parser('inspect', help='inspect saved observations and assignment/bridge evidence offline')
    parser.add_argument('--run', required=True, metavar='DIR')
    parser.add_argument('--format', choices=('text', 'json'), default='text')
    parser.add_argument('--signal', action='append', metavar='ID_OR_PATH')
    parser.add_argument('--from', dest='start_seconds', metavar='SECONDS')
    parser.add_argument('--to', dest='stop_seconds', metavar='SECONDS')
    parser.add_argument('--from-tick', dest='start_tick', metavar='TICK')
    parser.add_argument('--to-tick', dest='stop_tick', metavar='TICK')
    parser.add_argument('--tick-period', metavar='SECONDS')
    limit = parser.add_mutually_exclusive_group()
    limit.add_argument('--limit', type=int, metavar='N')
    limit.add_argument('--all', action='store_true')
    parser.add_argument('--output', metavar='FILE')


def tick(value):
    if value is None:return None
    if not value or not value.isascii() or not value.isdecimal():
        raise InspectionError('INSPECTION_QUERY', 'Tick bound must be a nonnegative decimal integer.')
    try:return int(value)
    except ValueError as exc:raise InspectionError('INSPECTION_QUERY', str(exc)) from exc


def run_inspect_command(args):
    try:
        query = InspectionQuery(tuple(args.signal or ()),
            decimal_time(args.start_seconds) if args.start_seconds is not None else None,
            decimal_time(args.stop_seconds) if args.stop_seconds is not None else None,
            tick(args.start_tick), tick(args.stop_tick),
            decimal_time(args.tick_period, positive=True) if args.tick_period is not None else None,
            None if args.all else args.limit if args.limit is not None else 200)
        publish_inspection(Path(args.run), query, format=args.format,
                           output=Path(args.output) if args.output is not None else None, stdout=sys.stdout)
        return 0
    except (InspectionError, RecordingError) as exc:
        location = getattr(exc, 'artifact', None)
        index = getattr(exc, 'record_index', None)
        detail = f' {location}' if location else ''
        if index is not None:detail += f':{index+1}'
        print(f'amsforge probe inspect:{detail} {exc.code}: {json.dumps(str(exc), ensure_ascii=True)}', file=sys.stderr)
        return 2
    except (OSError, sqlite3.Error, UnicodeError) as exc:
        if isinstance(exc, BrokenPipeError):
            # Prevent Python shutdown from flushing the failed buffer again (exit 120).
            try:
                descriptor = sys.stdout.fileno()
                null = os.open(os.devnull, os.O_WRONLY)
                try:os.dup2(null, descriptor)
                finally:os.close(null)
            except (OSError, AttributeError, ValueError):pass
        print(f'amsforge probe inspect: {json.dumps(str(exc), ensure_ascii=True)}', file=sys.stderr)
        return 1

# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Validate saved trace shapes and align only explicit observation evidence."""
from fractions import Fraction
import json
import math
from amsforge.probes.recording.codec import rational, time_data
from amsforge.probes.recording.model import RecordingError
from .model import EvidenceMatch, InspectionError

OPERATIONS = {'a2d-commit': 'a2d', 'd2a-apply': 'd2a', 'sampled-real-commit': 'sampled_real'}
STAGES = {'analog-initialize', 'analog-arrival', 'des-drain', 'input-des-drain', 'analog-reevaluate'}


def fail(message, reference=None):
    raise InspectionError('INSPECTION_EVIDENCE', message,
                          artifact=reference.artifact if reference else None,
                          record_index=reference.record_index if reference else None)


def nonnegative(value):
    return type(value) is int and value >= 0


def number(value):
    return type(value) is int or type(value) is float and math.isfinite(value)


def exact_time(value):
    try:return rational(value)
    except (RecordingError, TypeError, ValueError) as exc:
        raise InspectionError('INSPECTION_EVIDENCE', 'Malformed exact trace time.') from exc


def bridge_key(row):
    return json.dumps([row['bridge_id'], row['direction'], time_data(exact_time(row['time'])),
                       row['iteration'], type(row['value']).__name__, row['value']],
                      sort_keys=True, separators=(',', ':'), allow_nan=False)


def index_evidence(inputs, store):
    available = dict(inputs.availability)
    if available['assignments.ndjson'] == 'available':
        for reference, row in inputs.iter_json_rows('assignments.ndjson'):
            required = {'process_id', 'statement_id', 'target', 'value'}
            allowed = required | {'tick', 'time', 'delta', 'bridge_id', 'nominal_time', 'effective_time'}
            if not required <= row.keys() or row.keys()-allowed or ('tick' in row) == ('time' in row):
                fail('Invalid assignment record fields.', reference)
            if any(type(row[k]) is not str or not row[k] for k in ('process_id', 'statement_id', 'target')) or not number(row['value']):
                fail('Invalid assignment identity or value.', reference)
            if 'tick' in row and not nonnegative(row['tick']):fail('Invalid assignment tick.', reference)
            for k in ('time', 'nominal_time', 'effective_time'):
                if k in row:exact_time(row[k])
            if 'delta' in row and not nonnegative(row['delta']):fail('Invalid assignment delta.', reference)
            if 'bridge_id' in row and (type(row['bridge_id']) is not str or not row['bridge_id']):fail('Invalid bridge ID.', reference)
            if 'effective_time' in row and row.get('time') != row['effective_time']:fail('Assignment effective time mismatch.', reference)
            store.add_evidence('assignment', reference, row)
    if available['synchronization.ndjson'] == 'available':
        for reference, row in inputs.iter_json_rows('synchronization.ndjson'):
            base = {'operation', 'time', 'iteration'}
            operation = row.get('operation')
            if type(operation) is not str:fail('Synchronization operation must be a string.', reference)
            expected = base | ({'bridge_id', 'value'} if operation in OPERATIONS else
                               {'monitor_id', 'body_id', 'direction', 'observation_id'} if operation == 'cross-activate' else set())
            if operation not in (*OPERATIONS, *STAGES, 'cross-activate') or set(row) != expected:
                fail('Unsupported synchronization operation or fields.', reference)
            exact_time(row['time'])
            if not nonnegative(row['iteration']):fail('Invalid synchronization iteration.', reference)
            key = None
            if operation in OPERATIONS:
                if type(row['bridge_id']) is not str or not row['bridge_id'] or not number(row['value']):fail('Invalid transfer identity or value.', reference)
                key = bridge_key(dict(row, direction=OPERATIONS[operation]))
            if operation == 'cross-activate':
                if (any(type(row[k]) is not str or not row[k] for k in ('monitor_id', 'body_id'))
                        or type(row['direction']) is not int or row['direction'] not in (-1, 1)
                        or not nonnegative(row['observation_id']) or row['observation_id'] == 0):
                    fail('Invalid source-cross synchronization evidence.', reference)
            store.add_evidence('sync', reference, row, bridge_key=key)


def validate_origins(origin_map, inputs):
    from dataclasses import fields
    import re
    from amsforge.ir.extended import IROrigin
    from amsforge.ir.codec import _span_from_data
    entries = origin_map.get('origins')
    result = {}
    try:
        if type(entries) is not list:raise ValueError('Origin inventory must be an array.')
        for entry in entries:
            if type(entry) is not dict or set(entry) != {f.name for f in fields(IROrigin)}:
                raise ValueError('Invalid origin record fields.')
            if (any(type(entry[k]) is not str or not entry[k] for k in ('id', 'module_name'))
                    or entry['id'] in result
                    or type(entry['instance_path']) is not list or not entry['instance_path']
                    or any(type(p) is not str or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_$]*', p) for p in entry['instance_path'])
                    or entry['original_symbol'] is not None and type(entry['original_symbol']) is not str):
                raise ValueError('Invalid origin identity.')
            declaration = _span_from_data(entry['declaration_span'])
            override = _span_from_data(entry['override_span']) if entry['override_span'] is not None else None
            result[entry['id']] = IROrigin(entry['id'], tuple(entry['instance_path']), entry['module_name'],
                                         entry['original_symbol'], declaration, override)
        return result
    except (ValueError, TypeError, KeyError) as exc:
        raise InspectionError('INSPECTION_EVIDENCE', str(exc), artifact='origin-map.json') from exc


class AlignmentContext:
    def __init__(self, inputs, store):
        self.inputs, self.store = inputs, store
        self.available = dict(inputs.availability)
        self.contracts = dict(inputs.metadata.capture_evidence)
        self.signals = {s.signal_id: s for s in inputs.metadata.signals}
        self.symbols, self.statements, self.bridges, self.origins = {}, {}, {}, {}
        self.cross_activations, self.cross_bodies = {}, set()
        self.has_ir = self.available['model.ir.json'] == 'available'
        self.has_origins = self.available['origin-map.json'] == 'available'
        if self.has_origins:
            origin = inputs.read_json('origin-map.json')
            self.origins = validate_origins(origin, inputs)
            symbols = origin.get('symbols')
            if type(symbols) is not list:fail('Origin map lacks a symbol inventory.')
            for row in symbols:
                if (type(row) is not dict or set(row) != {'qualified', 'symbol'}
                        or any(type(row[k]) is not str or not row[k] for k in row)):
                    fail('Invalid origin symbol.')
                self.symbols.setdefault(row['qualified'], set()).add(row['symbol'])
        if self.has_ir:
            from amsforge.ir.codec import parse_ir_json
            from amsforge.ir.extended_validate import walk_nodes
            try:
                module = parse_ir_json((inputs.root/'model.ir.json').read_text())
            except (ValueError, TypeError, KeyError) as exc:
                fail('Invalid saved IR: '+str(exc))
            if self.has_origins and self.origins != {o.id: o for o in module.origins}:
                raise InspectionError('INSPECTION_EVIDENCE', 'Saved origins disagree with IR.', artifact='origin-map.json')
            for process in module.event_processes:
                for node in walk_nodes(process.statements):
                    target = getattr(node, 'target', None)
                    if target is not None and getattr(target, 'symbol', None) is not None:
                        self.statements[node.id] = (process.id, target.symbol, node.span, node.origin_id)
            self.bridges = {b.id: b for b in module.bridges}
            monitors={c.id:c for c in module.cross_events}
            self.cross_bodies={c.body_id for c in module.cross_events}
            if monitors and self.available['synchronization.ndjson']=='available':
                for reference,row in inputs.iter_json_rows('synchronization.ndjson'):
                    if row.get('operation')!='cross-activate':continue
                    descriptor=monitors.get(row['monitor_id'])
                    if descriptor is None or descriptor.body_id!=row['body_id'] or descriptor.direction not in (0,row['direction']):
                        fail('Cross activation contradicts saved IR.',reference)
                    identity=f"cross:{len(descriptor.id)}:{descriptor.id}:{row['observation_id']}"
                    if identity in self.cross_activations:fail('Duplicate cross activation identity.',reference)
                    self.cross_activations[identity]=(descriptor.body_id,exact_time(row['time']))

    def target_checks(self, observation):
        signal = self.signals[observation.signal_id]
        if not self.has_origins:return (), ('target_identity',)
        targets = set()
        for path in (signal.canonical_path, *signal.aliases):
            targets.update(self.symbols.get('.'.join(path), ()))
        if len(targets) != 1:fail('Saved signal has no unambiguous origin target.')
        return ('target_identity',), ()

    def assignment(self, observation):
        if observation.acquisition != 'event_commit':return EvidenceMatch('not_applicable')
        refs = dict(observation.references)
        nominal = None
        if 'nominal_time' in refs:
            try:
                nominal = Fraction(refs['nominal_time'])
                if nominal < 0:raise ValueError('Negative nominal time.')
            except (ValueError, TypeError, ZeroDivisionError) as exc:
                raise InspectionError('INSPECTION_EVIDENCE', 'Malformed recorded nominal time.',
                    artifact='probe-observations.ndjson.gz', record_index=observation.sequence) from exc
        if self.available['assignments.ndjson'] != 'available':return EvidenceMatch('unavailable')
        contract = self.contracts.get('event_commit_contract')
        if contract is not None and contract != 'passive-commit-v1':fail('Unsupported event commit contract.')
        if observation.source_sequence is None or contract is None:return EvidenceMatch('unresolved')
        found = self.store.evidence_at('assignment', observation.source_sequence)
        if found is None:fail('Recorded commit points outside assignment trace.')
        reference, row = found
        refs = dict(observation.references)
        for field in ('process_id', 'statement_id'):
            if refs.get(field) != row[field]:fail('Assignment '+field+' mismatch.', reference)
        if type(observation.value) is not type(row['value']) or observation.value != row['value']:
            fail('Assignment typed value mismatch.', reference)
        if (observation.tick is not None) != ('tick' in row):
            fail('Assignment time mode differs from recorded observation.', reference)
        if (observation.tick is not None) == (self.inputs.metadata.tick_period is not None):
            fail('Assignment time mode differs from recording metadata.', reference)
        expected = observation.tick if observation.tick is not None else observation.physical_time
        actual = row.get('tick') if 'tick' in row else exact_time(row['time'])
        if expected != actual:fail('Assignment time mismatch.', reference)
        checked = ['process_id', 'statement_id', 'value', 'time']
        unavailable = ['phase', 'insertion_sequence']
        if observation.delta is not None and 'delta' in row:
            if observation.delta != row['delta']:fail('Assignment delta mismatch.', reference)
            checked.append('delta')
        for field in ('bridge_id',):
            if refs.get(field) != row.get(field):fail('Assignment '+field+' mismatch.', reference)
            if field in row:checked.append(field)
        if 'nominal_time' in refs and 'nominal_time' in row:
            if nominal != exact_time(row['nominal_time']):fail('Assignment nominal time mismatch.', reference)
            checked.append('nominal_time')
        target_checked, target_missing = self.target_checks(observation)
        if target_checked:
            signal = self.signals[observation.signal_id]
            targets = set().union(*(self.symbols.get('.'.join(p), set()) for p in (signal.canonical_path, *signal.aliases)))
            if row['target'] not in targets:fail('Assignment target contradicts saved signal.', reference)
        if self.has_ir:
            if 'bridge_id' in row:
                bridge = self.bridges.get(row['bridge_id'])
                if bridge is None or bridge.symbol != row['target']:fail('Assignment bridge target mismatch.', reference)
            else:
                statement = self.statements.get(row['statement_id'])
                process=row['process_id']
                if statement is not None and statement[0] in self.cross_bodies:
                    activation=self.cross_activations.get(process)
                    if activation is None or activation[1]!=actual:fail('Assignment lacks its cross activation.',reference)
                    process=activation[0]
                if statement is None or statement[:2] != (process, row['target']):
                    fail('Assignment statement/target mismatch.', reference)
            checked.append('ir_target')
        else:unavailable.append('ir_target')
        return EvidenceMatch('matched', reference, tuple(checked)+target_checked, tuple(unavailable)+target_missing)

    def bridge(self, observation):
        if observation.acquisition != 'bridge_transfer':return EvidenceMatch('not_applicable')
        if self.available['synchronization.ndjson'] != 'available':return EvidenceMatch('unavailable')
        contract = self.contracts.get('bridge_transfer_contract')
        if contract is None:return EvidenceMatch('unresolved')
        if contract != 'passive-transfer-v1':fail('Unsupported bridge transfer contract.')
        refs = dict(observation.references)
        if (refs.get('direction') not in OPERATIONS.values() or not nonnegative(refs.get('iteration'))
                or type(refs.get('bridge_id')) is not str or not refs['bridge_id'] or observation.physical_time is None):
            fail('Bridge observation lacks explicit transfer references.')
        key = bridge_key({'bridge_id': refs['bridge_id'], 'direction': refs['direction'],
                          'time': time_data(observation.physical_time), 'iteration': refs['iteration'], 'value': observation.value})
        count = self.store.bridge_candidate_count(key)
        if count == 0:fail('Bridge transfer contradicts the saved synchronization trace.')
        fields = ('bridge_id', 'direction', 'time', 'iteration', 'value')
        if count == 1:
            candidate = next(self.store.bridge_candidates(key))
            return EvidenceMatch('matched', candidate[0], fields)
        return EvidenceMatch('ambiguous', checked_fields=fields, candidate_key=key, candidate_count=count)

    def iter_candidates(self, match):
        if match.candidate_key is not None:
            for reference, row in self.store.bridge_candidates(match.candidate_key):yield reference

    def source_details(self, observation):
        statement = self.statements.get(dict(observation.references).get('statement_id'))
        if statement is None:return None
        from dataclasses import asdict
        origin = self.origins.get(statement[3])
        return {'span': asdict(statement[2]), 'origin_id': statement[3],
                'origin': asdict(origin) if origin is not None else None}

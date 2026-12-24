# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Adapter-private capture proofs for existing explicit voltage bindings."""
from dataclasses import dataclass
import re
from amsforge.probes.capability import build_probe_environment
from amsforge.probes.approval import check_probe_plan
from amsforge.probes.operations import standard_operations
from amsforge.probes.recording.model import RecordingError
from amsforge.ir.extended_validate import domain_views, walk_nodes
from amsforge.ir.model import IRContribution, IRAnalogAssignment, IRExpr


@dataclass(frozen=True, slots=True)
class VoltageRecordingBinding:
    key: str
    node: str
    proof: str


def validate_recording_deck(deck_bytes: bytes):
    lines = []
    for raw in deck_bytes.decode('utf-8').splitlines():
        line = re.split(r';|//|(?<!\S)\$', raw, maxsplit=1)[0].strip()
        if not line or line.startswith(('*', '#')):
            continue
        if line.startswith('+') and lines:
            lines[-1] += ' ' + line[1:]
        else:
            lines.append(line)
    for line in lines:
        tokens = line.casefold().split()
        if tokens[0] in {'.include', '.inc', '.lib', '.subckt', '.ends', '.if', '.elseif', '.else', '.endif', '.control', '.endc'}:
            raise RecordingError('RECORDING_CAPABILITY', 'Voltage capture requires a flat self-contained transient deck.')
        if tokens[0] in {'.opt', '.option', '.options'} and re.search(r'\binterp\b', line, re.IGNORECASE):
            raise RecordingError('RECORDING_CAPABILITY', 'Interpolated native output is not accepted-sample capture.')


def resolve_recording_voltages(context, prepared, *, deck_bytes: bytes):
    validate_recording_deck(deck_bytes)
    environment = build_probe_environment(context, deck_bytes=deck_bytes)
    checked = check_probe_plan(context, prepared.plan, registry=standard_operations(), environment=environment)
    if checked.status != 'valid':
        raise RecordingError('RECORDING_CAPABILITY', 'Current deck does not match the approved capture bindings.')
    analog, _ = domain_views(context.module)
    instances = [line.split()[1:-1] for line in deck_bytes.decode().splitlines()
                 if line.split() and line.split()[0].casefold() == 'n1' and line.split()[-1].casefold() == 'af_instance']
    if len(instances) != 1 or len(instances[0]) != len(analog.ports):
        raise RecordingError('RECORDING_CAPABILITY', 'Capture requires one correctly bound model instance.')
    nodes = dict(zip(analog.ports, instances[0]))
    aliases = {(*alias.instance_path, alias.original_symbol): alias.symbol for alias in context.design.aliases}
    signals = {signal.signal_id: signal for signal in prepared.signals}
    requested = bool(prepared.policy.requested_times or prepared.policy.requested_grid is not None)
    dependent_output = any(isinstance(item, IRExpr) and item.kind in ('probe_v', 'probe_i')
                           for statement in walk_nodes(analog.analog_processes)
                           if isinstance(statement, (IRContribution, IRAnalogAssignment))
                           for item in _expressions(statement.value))
    bindings = []
    for sid in prepared.analog_bindings:
        node = nodes.get(aliases[signals[sid].canonical_path])
        evidence = next((b for b in checked.probe_plan.bindings if b.signal_id == sid and b.operation == 'voltage'), None)
        if node is None or evidence is None:
            raise RecordingError('RECORDING_CAPABILITY', 'Selected voltage has no runtime node binding.')
        proof = evidence.key[1]
        if requested and context.bridges is not None and context.bridges.d2a_endpoints:
            if proof == 'model_input' or proof == 'model_output' and dependent_output:
                raise RecordingError('RECORDING_CAPABILITY', 'Post-settle capture of D2A-dependent algebraic voltages is not qualified.')
        bindings.append(VoltageRecordingBinding(sid, node, proof))
    return tuple(bindings)


def _expressions(expr):
    yield expr
    for operand in expr.operands:
        yield from _expressions(operand)

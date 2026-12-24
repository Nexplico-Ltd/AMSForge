# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Fresh plan checks and explicit runtime capture participants."""
from amsforge.probes.approval import check_probe_plan
from amsforge.probes.canonical import semantic_digest
from amsforge.probes.inventory import get_signal_inventory
from amsforge.probes.operations import standard_operations
from .model import (RecordingError, RecordedSignal, PreparedRecording,
                    EventRecordingBinding, BridgeRecordingBinding)
from .policy import validate_policy, iter_requested_times


def prepare_recording(context, plan, policy, *, environment, horizon):
    validate_policy(policy)
    checked = check_probe_plan(context, plan, registry=standard_operations(), environment=environment)
    if checked.status != 'valid':
        message = '; '.join(d.message for d in checked.diagnostics) or 'Material probe changes require explicit approval.'
        raise RecordingError('RECORDING_APPROVAL' if checked.status == 'approval_required' else 'RECORDING_PLAN', message)
    plan = checked.probe_plan
    inventory = {signal.id: signal for signal in get_signal_inventory(context).signals}
    aliases = {(*alias.instance_path, alias.original_symbol): alias.symbol for alias in context.design.aliases}
    declarations = {item.name: item for item in context.module.declarations}
    signals, events, bridges, analog = [], [], [], []
    for probe in plan.probes:
        signal = inventory[probe.signal_id]
        if probe.operation == 'event_value':
            target = aliases[signal.canonical_path]
            value_type = declarations[target].value_type.value
            events.append(EventRecordingBinding(signal.id, target))
        elif probe.operation == 'bridge_value':
            bridge = next(item for item in context.module.bridges if item.id == signal.entity_key[2])
            value_type = 'real' if bridge.direction in ('d2a', 'sampled_real') else declarations[bridge.symbol].value_type.value
            bridges.append(BridgeRecordingBinding(signal.id, bridge.id, bridge.direction))
        elif probe.operation == 'voltage':
            value_type = 'real'
            analog.append(signal.id)
        else:
            raise RecordingError('RECORDING_CAPABILITY', 'Selected operation has no supported recorder.')
        signals.append(RecordedSignal(signal.id, probe.operation, signal.kind, value_type,
                                      signal.canonical_path, signal.aliases, signal.source_locations))
    requested = bool(policy.requested_times or policy.requested_grid is not None)
    if (policy.accepted_analog_samples or requested) and not analog:
        raise RecordingError('RECORDING_CAPABILITY', 'Analog sampling requires a selected supported voltage.')
    if analog and not (policy.accepted_analog_samples or requested):
        raise RecordingError('RECORDING_POLICY', 'Selected voltages require an explicit analog acquisition policy.')
    if requested:
        if horizon is None:
            raise RecordingError('RECORDING_TIME', 'Requested observations require a finite horizon.')
        iter_requested_times(policy, horizon=horizon)
    policy_identity = (policy.accepted_analog_samples,
                       tuple((t.numerator, t.denominator) for t in policy.requested_times),
                       tuple((t.numerator, t.denominator) for t in (policy.requested_grid.start, policy.requested_grid.step, policy.requested_grid.stop))
                       if policy.requested_grid is not None else None)
    return PreparedRecording(plan, policy, tuple(signals), tuple(events), tuple(bridges), tuple(analog),
                             semantic_digest('recording-preparation-v1', (plan.fingerprint, policy_identity)))

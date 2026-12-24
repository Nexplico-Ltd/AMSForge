# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Convert neutral runtime observations using only prepared signal bindings."""
from .model import Observation, RecordingError


class ProbeRecorder:
    def __init__(self, prepared, sink):
        self.prepared, self.sink = prepared, sink
        self._signals = {signal.signal_id: signal for signal in prepared.signals}
        self._events = {binding.target: binding.signal_id for binding in prepared.event_bindings}
        self._bridges = {binding.bridge_id: binding.signal_id for binding in prepared.bridge_bindings}
        self._initial_recorded = False

    @property
    def watched_targets(self):
        """Event targets whose commits this recorder consumes; all others are ignored."""
        return frozenset(self._events)

    def _append(self, signal_id, acquisition, value, *, time, **metadata):
        signal = self._signals[signal_id]
        if value is not None and signal.value_type == 'real' and type(value) is int:
            value = float(value)
        self.sink.append(Observation(self.sink.total_count, signal_id, signal.operation, acquisition,
                                    signal.value_type, value is not None, value,
                                    **({'tick': time} if type(time) is int else {'physical_time': time}), **metadata))

    def record_initial(self, state, *, time):
        if self._initial_recorded:
            raise RecordingError('RECORDING_ORDER', 'Initial observation state was already recorded.')
        for target, sid in sorted(self._events.items(), key=lambda pair: pair[1]):
            self._append(sid, 'initial', state[target], time=time)
        self._initial_recorded = True

    def on_commit(self, commit):
        sid = self._events.get(commit.target)
        if sid is None:
            return
        references = [('process_id', commit.process_id), ('statement_id', commit.statement_id)]
        if commit.bridge_id is not None:
            references.append(('bridge_id', commit.bridge_id))
        if commit.insertion_sequence is not None:
            references.append(('insertion_sequence', commit.insertion_sequence))
        if commit.nominal_time is not None:
            references.append(('nominal_time', str(commit.nominal_time)))
        self._append(sid, 'event_commit', commit.value, time=commit.time, delta=commit.delta,
                     phase=commit.phase, source_sequence=commit.sequence, references=tuple(references))

    def on_bridge_transfer(self, transfer):
        sid = self._bridges.get(transfer.bridge_id)
        if sid is not None:
            self._append(sid, 'bridge_transfer', transfer.value, time=transfer.time,
                         source_sequence=transfer.sequence, references=(('bridge_id', transfer.bridge_id),
                         ('direction', transfer.direction), ('iteration', transfer.iteration)))

    def on_analog(self, observation):
        signal = self._signals.get(observation.key)
        if signal is None or signal.operation != 'voltage':
            raise RecordingError('RECORDING_CAPABILITY', 'Unexpected analog capture binding.')
        if observation.acquisition == 'accepted_analog' and not self.prepared.policy.accepted_analog_samples:
            return
        self.sink.append(Observation(self.sink.total_count, signal.signal_id, 'voltage',
                                    observation.acquisition, 'real', True, observation.value,
                                    native_time_hex=observation.native_time_hex,
                                    requested_time=observation.requested_time, references=observation.evidence))

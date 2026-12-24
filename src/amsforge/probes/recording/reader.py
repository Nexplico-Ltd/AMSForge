# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Bounded saved-recording reads with complete integrity validation."""
from collections import Counter
from fractions import Fraction
import gzip
import hashlib
import math
import os
from pathlib import Path
import stat
from .codec import MAX_RECORD_BYTES, decode_observation, read_recording_metadata
from .model import RecordingError


def file_digest(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def open_regular(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    if not stat.S_ISREG(os.fstat(descriptor).st_mode):
        os.close(descriptor)
        raise RecordingError('RECORDING_ARTIFACT', 'Recording artifacts must be regular files.')
    return os.fdopen(descriptor, 'rb')


class RecordingReader:
    def __init__(self, run: Path, *, require_manifest: bool = True):
        self.run = Path(run)
        self._require_manifest = require_manifest
        try:
            with open_regular(self.run / 'probe-recording.json') as stream:
                content = stream.read(16 * 1024 * 1024 + 1)
            if len(content) > 16 * 1024 * 1024:
                raise RecordingError('RECORDING_ARTIFACT', 'Recording metadata exceeds 16 MiB.')
            self.metadata = read_recording_metadata(content)
            self.metadata_sha256 = hashlib.sha256(content).hexdigest()
            self._validate_engine_identity()
            self.path = self.run / self.metadata.stream_path
        except OSError as exc:
            if isinstance(exc, FileNotFoundError):
                raise RecordingError('RECORDING_MISSING', 'This run has no completed probe recording.') from exc
            raise RecordingError('RECORDING_ARTIFACT', str(exc)) from exc

    def _validate_engine_identity(self):
        from .policy import strict_document
        from amsforge.runtime.rust_core.provenance import validate_engine_block
        try:
            saved=dict(self.metadata.provenance).get('execution_identity')
            identity=strict_document(saved.encode(),format='json',source_path='recording execution identity') if saved is not None else {}
            if type(identity) is not dict:raise ValueError('Invalid recording execution identity.')
            block=validate_engine_block(identity['event_engine']) if 'event_engine' in identity else None
            manifest_path=self.run/'manifest.json'
            if manifest_path.exists() or manifest_path.is_symlink():
                with open_regular(manifest_path) as stream:content=stream.read(16*1024*1024+1)
                if len(content)>16*1024*1024:raise ValueError('Manifest exceeds metadata limit.')
                manifest=strict_document(content,format='json',source_path='manifest.json')
                if type(manifest) is not dict:raise ValueError('Invalid recording manifest.')
                actual=validate_engine_block(manifest['event_engine']) if 'event_engine' in manifest else None
                if actual!=block:raise ValueError('Recording and manifest event_engine evidence differ.')
            elif block is not None and self._require_manifest:raise ValueError('Recording claims an event engine but manifest.json is missing.')
        except (ValueError,UnicodeError) as e:
            raise RecordingError('RECORDING_ARTIFACT','Invalid event_engine provenance: '+str(e)) from e

    def iter_observations(self):
        signals = {signal.signal_id: signal for signal in self.metadata.signals}
        counts = Counter()
        source_sequences, last_times = {}, {}
        initialized = set()
        requested_indexes = {}
        total = 0
        try:
            with open_regular(self.path) as raw:
                digest = hashlib.sha256()
                for chunk in iter(lambda: raw.read(1024 * 1024), b''):
                    digest.update(chunk)
                if digest.hexdigest() != self.metadata.stream_sha256:
                    raise RecordingError('RECORDING_INTEGRITY', 'Recorded stream digest mismatch.')
                raw.seek(0)
                with gzip.GzipFile(fileobj=raw, mode='rb') as stream:
                    while line := stream.readline(MAX_RECORD_BYTES + 1):
                        if len(line) > MAX_RECORD_BYTES or not line.endswith(b'\n'):
                            raise RecordingError('RECORDING_ARTIFACT', 'Oversized or incomplete observation row.')
                        row = decode_observation(line)
                        signal = signals.get(row.signal_id)
                        if signal is None or (signal.operation, signal.value_type) != (row.operation, row.value_type) or row.sequence != total:
                            raise RecordingError('RECORDING_ARTIFACT', 'Observation signal, type or sequence mismatch.')
                        if row.source_sequence is not None:
                            key = row.signal_id, row.acquisition
                            if row.source_sequence <= source_sequences.get(key, -1):
                                raise RecordingError('RECORDING_ORDER', 'Source observation sequence regressed.')
                            source_sequences[key] = row.source_sequence
                        if row.operation == 'event_value':
                            time = row.tick if row.tick is not None else row.physical_time
                            if row.acquisition == 'initial':
                                if row.signal_id in initialized or time != 0:
                                    raise RecordingError('RECORDING_ORDER', 'Initial event state must occur once at time zero.')
                                initialized.add(row.signal_id)
                            elif row.signal_id not in initialized:
                                raise RecordingError('RECORDING_ORDER', 'Event commit precedes its initial state.')
                            if time < last_times.get(row.signal_id, 0):
                                raise RecordingError('RECORDING_ORDER', 'Event observation time regressed.')
                            last_times[row.signal_id] = time
                        if row.operation == 'voltage':
                            references = dict(row.references)
                            contract = 'raw-CKTdump-after-accept-v1'
                            if (dict(self.metadata.capture_evidence).get('native_contract') != contract
                                    or references.get('native_contract') != contract):
                                raise RecordingError('RECORDING_ARTIFACT', 'Voltage capture lacks qualified native evidence.')
                            if row.acquisition == 'accepted_analog' and (type(references.get('native_observation')) is not int
                                                                       or references['native_observation'] < 0):
                                raise RecordingError('RECORDING_ARTIFACT', 'Accepted capture lacks native observation identity.')
                        if row.acquisition == 'requested_analog':
                            index = requested_indexes.get(row.signal_id, 0)
                            policy = self.metadata.policy
                            if policy.requested_grid is not None:
                                expected_time = policy.requested_grid.start + index * policy.requested_grid.step
                                if expected_time > policy.requested_grid.stop:
                                    raise RecordingError('RECORDING_ORDER', 'Unexpected requested observation.')
                            elif index < len(policy.requested_times):
                                expected_time = policy.requested_times[index]
                            else:
                                raise RecordingError('RECORDING_ORDER', 'Unexpected requested observation.')
                            if row.requested_time != expected_time:
                                raise RecordingError('RECORDING_ORDER', 'Requested observation does not match its policy.')
                            if references.get('endpoint_policy') != 'existing-native-roundoff-normalization':
                                raise RecordingError('RECORDING_ARTIFACT', 'Requested capture lacks endpoint normalization evidence.')
                            native = Fraction.from_float(float.fromhex(row.native_time_hex))
                            endpoint = float(row.requested_time)
                            if (not math.isfinite(endpoint)
                                    or abs(native-row.requested_time) > 1024*Fraction.from_float(math.ulp(endpoint))):
                                raise RecordingError('RECORDING_ARTIFACT', 'Requested native timestamp does not match its endpoint.')
                            requested_indexes[row.signal_id] = index + 1
                        counts[row.signal_id, row.acquisition] += 1
                        total += 1
                        yield row
                raw.seek(0)
                after = hashlib.sha256()
                for chunk in iter(lambda: raw.read(1024 * 1024), b''):
                    after.update(chunk)
                if after.hexdigest() != self.metadata.stream_sha256:
                    raise RecordingError('RECORDING_INTEGRITY', 'Recording changed while being read.')
            expected = Counter({(sid, acquisition): count for sid, acquisition, count in self.metadata.counts})
            if counts != expected or total != self.metadata.total_count:
                raise RecordingError('RECORDING_INTEGRITY', 'Recorded stream counts mismatch.')
        except (OSError, EOFError, ValueError, TypeError, OverflowError) as exc:
            if isinstance(exc, RecordingError):
                raise
            raise RecordingError('RECORDING_ARTIFACT', str(exc)) from exc

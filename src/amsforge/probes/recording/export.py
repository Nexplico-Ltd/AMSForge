# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Atomic offline publication of completed observation exports."""
import os
from pathlib import Path
import shutil
import tempfile
import amsforge
from amsforge.backends.ngspice.publish import _publish_new_directory
from amsforge.probes.codec import _encode
from .codec import json_bytes, policy_data, time_data
from .csv_export import write_csv, selected_signals
from .reader import RecordingReader, file_digest
from .model import RecordingError


def export_recording(run: Path, output: Path, *, format: str, signal_ids=None, tick_period=None, writer_path=None):
    run, output = Path(run), Path(output)
    if not run.is_dir():
        raise FileNotFoundError('Saved run directory does not exist.')
    if not output.parent.is_dir():
        raise FileNotFoundError('Export output parent must exist.')
    if output.exists() or output.is_symlink():
        raise FileExistsError('Export destination must be new.')
    if format not in ('csv', 'fst'):
        raise RecordingError('RECORDING_ENCODING', 'Supported export formats are CSV and FST.')
    if format == 'csv' and (tick_period is not None or writer_path is not None):
        raise RecordingError('RECORDING_ENCODING', 'CSV retains original time fields; FST options do not apply.')
    reader = RecordingReader(run)
    selected = selected_signals(reader.metadata, signal_ids)
    if format == 'fst':
        try:
            from .fst_export import prepare_fst, write_fst
        except ImportError as exc:
            raise RecordingError('FST_UNAVAILABLE', 'FST export requires the pinned writer toolchain.') from exc
        layout = prepare_fst(reader, signal_ids=signal_ids, tick_period=tick_period)
    stage = Path(tempfile.mkdtemp(prefix=f'.{output.name}.amsforge-export-', dir=output.parent))
    try:
        if format == 'csv':
            artifact = stage / 'observations.csv'
            with artifact.open('w', encoding='utf-8', newline='') as stream:
                count = write_csv(reader, stream, signal_ids=signal_ids)
                stream.flush()
                os.fsync(stream.fileno())
            writer = {'implementation': 'amsforge.csv', 'version': amsforge.__version__}
            projection = 'all-observations'
        else:
            artifact = stage / 'waveforms.fst'
            writer = write_fst(reader, artifact, layout, writer_path=writer_path)
            count = layout.record_count
            projection = 'final-value-per-physical-time'
            selected = layout.signals
        if file_digest(run / 'probe-recording.json') != reader.metadata_sha256 or file_digest(reader.path) != reader.metadata.stream_sha256:
            raise RecordingError('RECORDING_INTEGRITY', 'Recording changed during export.')
        metadata = {'schema_version': '1.0', 'status': 'completed', 'format': format,
            'input_recording_sha256': reader.metadata_sha256,
            'input_stream_sha256': reader.metadata.stream_sha256,
            'signals': [_encode(signal) for signal in selected], 'recording_policy': policy_data(reader.metadata.policy),
            'provenance': reader.metadata.provenance, 'record_count': count, 'projection': projection,
            'tick_period': time_data(reader.metadata.tick_period) if reader.metadata.tick_period is not None else None,
            'writer': writer, 'artifacts': {artifact.name: file_digest(artifact)}}
        if format == 'fst':
            metadata.update(timescale_exponent=layout.timescale_exponent,
                            tick_period=time_data(layout.tick_period) if layout.tick_period is not None else None)
        (stage / 'export.json').write_bytes(json_bytes(metadata))
        _publish_new_directory(stage, output)
        return output
    finally:
        if stage.exists():
            shutil.rmtree(stage)

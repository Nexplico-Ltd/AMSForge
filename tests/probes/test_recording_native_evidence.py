# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from fractions import Fraction
import os
import pytest


@pytest.mark.parametrize('failure',['stale','missing-references','missing-capture-evidence',None])
def test_requested_capture_requires_native_endpoint_evidence(tmp_path,mixed_context,failure):
    from amsforge.probes import ProbeConfig,ProbeRequest,build_probe_environment,standard_operations,validate_probes
    from amsforge.probes.inventory import get_signal_inventory
    from amsforge.probes.recording import RecordingReader
    from amsforge.probes.recording.model import Observation,RecordingPolicy,RecordingMetadata,RecordingError
    from amsforge.probes.recording.prepare import prepare_recording
    from amsforge.probes.recording.sink import RecordingSink
    from amsforge.probes.recording.codec import render_recording_metadata
    from amsforge.probes.recording.reader import file_digest
    environment=build_probe_environment(mixed_context,deck_bytes=b'N1 out af_instance\n')
    signal=next(s for s in get_signal_inventory(mixed_context).signals if s.kind=='electrical_node')
    plan=validate_probes(mixed_context,ProbeConfig((ProbeRequest('.'.join(signal.canonical_path),'voltage'),)),
        registry=standard_operations(),environment=environment).probe_plan
    policy=RecordingPolicy(False,requested_times=(Fraction(1),))
    prepared=prepare_recording(mixed_context,plan,policy,environment=environment,horizon=Fraction(1))
    sink=RecordingSink(tmp_path)
    references=(('native_contract','raw-CKTdump-after-accept-v1'),('endpoint_policy','existing-native-roundoff-normalization'))
    sink.append(Observation(0,signal.id,'voltage','requested_analog','real',True,1.,native_time_hex=(0. if failure=='stale' else 1.).hex(),
        requested_time=Fraction(1),references=() if failure=='missing-references' else references))
    stream=tmp_path/'probe-observations.ndjson.gz'
    os.replace(sink.finish(),stream)
    metadata=RecordingMetadata(prepared.signals,plan,policy,(),'probe-observations.ndjson.gz',file_digest(stream),1,sink.counts,
        capture_evidence=() if failure=='missing-capture-evidence' else (('native_contract','raw-CKTdump-after-accept-v1'),))
    (tmp_path/'probe-recording.json').write_bytes(render_recording_metadata(metadata))
    if failure is None:assert len(list(RecordingReader(tmp_path).iter_observations()))==1
    else:
        with pytest.raises(RecordingError):list(RecordingReader(tmp_path).iter_observations())

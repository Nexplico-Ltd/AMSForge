# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from amsforge.probes import ProbeConfig, ProbeRequest, build_probe_environment, standard_operations, validate_probes


def test_recorder_preserves_initialization_and_all_equal_value_commits(tmp_path, make_context):
    from amsforge.probes.recording.model import RecordingPolicy
    from amsforge.probes.recording.prepare import prepare_recording
    from amsforge.probes.recording.recorder import ProbeRecorder
    from amsforge.probes.recording.sink import RecordingSink
    from amsforge.probes.recording.codec import decode_observation
    from amsforge.runtime.event_session import EventSession
    import gzip
    context = make_context('module top; integer x; initial begin x=0; x=0; x<=1; end endmodule')
    environment = build_probe_environment(context, deck_bytes=None)
    plan = validate_probes(context, ProbeConfig((ProbeRequest('top.x','event_value'),)),
                           registry=standard_operations(), environment=environment).probe_plan
    prepared = prepare_recording(context, plan, RecordingPolicy(False), environment=environment, horizon=None)
    sink = RecordingSink(tmp_path)
    recorder = ProbeRecorder(prepared, sink)
    session = EventSession(context.module, on_commit=recorder.on_commit)
    recorder.record_initial(session.state, time=0)
    session.run_through(0)
    rows = [decode_observation(line) for line in gzip.decompress(sink.finish().read_bytes()).splitlines(keepends=True)]
    assert [(r.initialized,r.value) for r in rows] == [(False,None),(True,0),(True,0),(True,1)]
    assert rows[-1].phase == 'nonblocking-update'
    assert rows[0].acquisition == 'initial'
    assert [r.sequence for r in rows] == [0,1,2,3]

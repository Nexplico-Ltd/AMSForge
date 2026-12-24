# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
from fractions import Fraction
import pytest


def test_prepare_revalidates_and_binds_selected_state(make_context):
    from amsforge.probes import ProbeConfig, ProbeRequest, build_probe_environment, standard_operations, validate_probes
    from amsforge.probes.recording.model import RecordingPolicy, RecordingError
    from amsforge.probes.recording.prepare import prepare_recording
    context = make_context()
    environment = build_probe_environment(context, deck_bytes=None)
    plan = validate_probes(context, ProbeConfig((ProbeRequest('top.x', 'event_value'),)),
                           registry=standard_operations(), environment=environment).probe_plan
    prepared = prepare_recording(context, plan, RecordingPolicy(False), environment=environment, horizon=None)
    assert prepared.plan.fingerprint == plan.fingerprint
    assert prepared.signals[0].canonical_path == ('top', 'x')
    assert prepared.signals[0].value_type == 'integer'
    assert prepared.event_bindings[0].target == context.module.declarations[0].name
    with pytest.raises(RecordingError):
        prepare_recording(context, replace(plan, fingerprint='0'*64), RecordingPolicy(False), environment=environment, horizon=None)
    with pytest.raises(RecordingError):
        prepare_recording(context, plan, RecordingPolicy(True), environment=environment, horizon=Fraction(1))


def test_static_plan_does_not_imply_capture_support(make_context):
    from amsforge.probes import ProbeConfig, ProbeRequest, build_probe_environment, standard_operations, validate_probes
    from amsforge.probes.recording.model import RecordingPolicy, RecordingError
    from amsforge.probes.recording.prepare import prepare_recording
    context = make_context()
    environment = build_probe_environment(context, deck_bytes=None)
    plan = validate_probes(context, ProbeConfig((ProbeRequest('top.x', 'event_value'),)),
                           registry=standard_operations(), environment=environment).probe_plan
    with pytest.raises(RecordingError):
        prepare_recording(context, None, RecordingPolicy(False), environment=environment, horizon=None)
    from amsforge.probes.operations import OperationRegistry, OperationDescriptor
    from amsforge.runtime.probe_capability import EventProbeCapabilities
    from amsforge.probes.model import BackendBinding, ProbeEnvironment
    registry = OperationRegistry()
    for operation in standard_operations().operations:
        registry.register(operation)
    registry.register(OperationDescriptor('custom_capture', ('event_variable',), ('event',)))
    binding = replace(environment.bindings[0], operation='custom_capture')
    provider = EventProbeCapabilities((binding,))
    custom_environment = ProbeEnvironment((provider,), (binding,), 'custom')
    custom = validate_probes(context, ProbeConfig((ProbeRequest('top.x', 'custom_capture'),)),
                             registry=registry.freeze(), environment=custom_environment)
    assert custom.status == 'valid'
    with pytest.raises(RecordingError):
        prepare_recording(context, custom.probe_plan, RecordingPolicy(False),
                          environment=custom_environment, horizon=None)


def test_material_plan_changes_cannot_be_silently_accepted(make_context):
    from amsforge.probes import ProbeConfig, ProbeRequest, build_probe_environment, standard_operations, validate_probes
    from amsforge.probes.recording.model import RecordingPolicy, RecordingError
    from amsforge.probes.recording.prepare import prepare_recording
    context = make_context('module top; integer x=0; initial x=1; endmodule')
    environment = build_probe_environment(context, deck_bytes=None)
    plan = validate_probes(context, ProbeConfig((ProbeRequest('top.*', 'event_value'),)),
                           registry=standard_operations(), environment=environment).probe_plan
    changed = make_context('module top; integer x=0, y=0; initial begin x=1; y=1; end endmodule')
    changed_environment = build_probe_environment(changed, deck_bytes=None)
    with pytest.raises(RecordingError) as error:
        prepare_recording(changed, plan, RecordingPolicy(False), environment=changed_environment, horizon=None)
    assert error.value.code == 'RECORDING_APPROVAL'

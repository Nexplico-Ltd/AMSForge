# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from amsforge.probes.model import ProbeConfig,ProbeRequest


def validated(context,requests=None):
    from amsforge.probes.validate import validate_probes
    from amsforge.probes.operations import standard_operations
    from amsforge.probes.capability import build_probe_environment
    return validate_probes(context,ProbeConfig(requests or (ProbeRequest('top.x','event_value'),)),registry=standard_operations(),environment=build_probe_environment(context,deck_bytes=None))


def test_valid_plan_and_atomic_validation_failure(make_context):
    result=validated(make_context())
    assert result.status=='valid' and result.probe_plan and result.pending_plan is None
    result=validated(make_context(),(ProbeRequest('top.x','event_value'),ProbeRequest('top.no','event_value')))
    assert result.status=='invalid' and result.probe_plan is None
    assert result.diagnostics[0].code=='PROBE_NOT_FOUND'


def test_aggregate_resolution_and_capability_errors(mixed_context):
    result=validated(mixed_context,(ProbeRequest('top.p','voltage'),ProbeRequest('top.no','event_value')))
    assert result.status=='invalid' and len(result.diagnostics)==2
    assert {d.code for d in result.diagnostics}=={'PROBE_CAPABILITY','PROBE_NOT_FOUND'}

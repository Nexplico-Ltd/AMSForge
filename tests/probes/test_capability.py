# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
from amsforge.probes.model import ProbeConfig,ProbeRequest


def resolved(context,path,operation):
    from amsforge.probes.inventory import get_signal_inventory
    from amsforge.probes.resolve import resolve_probes
    from amsforge.probes.operations import standard_operations
    probes,errors=resolve_probes(get_signal_inventory(context),ProbeConfig((ProbeRequest(path,operation),)),standard_operations())
    assert not errors
    return probes


def test_event_capability_requires_only_event_provider(make_context):
    from amsforge.probes.capability import build_probe_environment,resolve_capabilities
    from amsforge.probes.operations import standard_operations
    context=make_context();env=build_probe_environment(context,deck_bytes=None)
    bindings,capabilities,errors=resolve_capabilities(context,resolved(context,'top.x','event_value'),standard_operations(),env)
    assert not errors and len(bindings)==1
    assert capabilities[0].backend=='event' and capabilities[0].observable
    _,_,missing=resolve_capabilities(context,resolved(context,'top.x','event_value'),standard_operations(),replace(env,providers=()))
    assert missing[0].code=='PROBE_CAPABILITY'


def test_mixed_voltage_and_bridge_capabilities(mixed_context):
    from amsforge.probes.capability import build_probe_environment,resolve_capabilities
    from amsforge.probes.operations import standard_operations
    env=build_probe_environment(mixed_context,deck_bytes=b'N1 out af_instance\n')
    for path,operation,backends in [('top.p','voltage',{'ngspice'}),('top.sample','bridge_value',{'ngspice','event'})]:
        bindings,caps,errors=resolve_capabilities(mixed_context,resolved(mixed_context,path,operation),standard_operations(),env)
        assert not errors
        assert {c.backend for c in caps}==backends and all(c.observable for c in caps)
        assert all('out' not in str(b.key) for b in bindings)


def test_unavailable_voltage_and_bridge_fail(mixed_context,make_context):
    from amsforge.probes.capability import build_probe_environment,resolve_capabilities
    from amsforge.probes.operations import standard_operations
    env=build_probe_environment(mixed_context,deck_bytes=None)
    for path,operation in [('top.p','voltage'),('top.sample','bridge_value')]:
        _,_,errors=resolve_capabilities(mixed_context,resolved(mixed_context,path,operation),standard_operations(),env)
        assert errors
    context=make_context('module top; electrical hidden; integer x; analog begin I(hidden)<+1.0; end initial x=1; endmodule')
    _,_,errors=resolve_capabilities(context,resolved(context,'top.hidden','voltage'),standard_operations(),build_probe_environment(context,deck_bytes=b'N1 af_instance\n'))
    assert errors


def test_capability_discovery_never_constructs_runtime(mixed_context,monkeypatch):
    from amsforge.probes.capability import build_probe_environment
    import amsforge.backends.ngspice.cosim_adapter as analog
    import amsforge.runtime.event_session as event
    def forbidden(*args,**kwargs):raise AssertionError('static discovery started runtime')
    monkeypatch.setattr(analog,'NgspiceAnalogAdapter',forbidden)
    monkeypatch.setattr(event,'EventSession',forbidden)
    assert build_probe_environment(mixed_context,deck_bytes=b'N1 out af_instance\n').bindings

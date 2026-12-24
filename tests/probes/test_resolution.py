# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from amsforge.probes.model import ProbeConfig,ProbeRequest


def test_resolution_deduplicates_aliases_and_keeps_sources(make_context):
    from amsforge.probes.resolve import resolve_probes
    from amsforge.probes.inventory import get_signal_inventory
    from amsforge.probes.operations import standard_operations
    inventory=get_signal_inventory(make_context('''module child(i); input integer i; endmodule
    module top; integer x=0; child u(.i(x)); initial x=1; endmodule'''))
    requests=(ProbeRequest('top.**','event_value'),ProbeRequest('top.x','event_value'))
    probes,diagnostics=resolve_probes(inventory,ProbeConfig(requests),standard_operations())
    assert diagnostics==()
    assert len(probes)==1 and probes[0].selected_aliases==(('top','u','i'),('top','x'))
    assert len(probes[0].selection_sources)==3
    assert resolve_probes(inventory,ProbeConfig(requests[::-1]),standard_operations())[0]==probes


def test_resolution_aggregates_all_independent_errors(make_context):
    from amsforge.probes.resolve import resolve_probes
    from amsforge.probes.inventory import get_signal_inventory
    from amsforge.probes.operations import standard_operations
    requests=(ProbeRequest('top.missing','event_value'),ProbeRequest('top.absent.*','event_value'),
              ProbeRequest('top.x','voltage'),ProbeRequest('top.x','branch_current'),ProbeRequest('top..x','event_value'))
    probes,errors=resolve_probes(get_signal_inventory(make_context()),ProbeConfig(requests),standard_operations())
    assert probes==()
    assert {e.code for e in errors}=={'PROBE_NOT_FOUND','PROBE_NO_MATCH','PROBE_OPERATION_KIND','PROBE_UNKNOWN_OPERATION','PROBE_SELECTOR_SYNTAX'}


def test_distinct_operations_remain_distinct(make_context):
    from amsforge.probes.resolve import resolve_probes
    from amsforge.probes.operations import OperationRegistry,OperationDescriptor
    from amsforge.probes.inventory import get_signal_inventory
    r=OperationRegistry()
    for name in ('one','two'):r.register(OperationDescriptor(name,('event_variable',),('event',)))
    probes,errors=resolve_probes(get_signal_inventory(make_context()),ProbeConfig(tuple(ProbeRequest('top.x',n) for n in ('one','two'))),r.freeze())
    assert not errors and [p.operation for p in probes]==['one','two']

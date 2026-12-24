# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
import pytest


def test_aliases_ports_and_lazy_inventory(make_context):
    from amsforge.probes.inventory import get_signal_inventory
    context = make_context('''module child(i,o); input integer i; output integer o;
    initial o=1; endmodule module top; integer drive,seen;
    child u(.i(drive),.o(seen)); endmodule''')
    inventory = get_signal_inventory(context)
    assert inventory is get_signal_inventory(context)
    assert len(inventory.signals) == 2
    drive = next(s for s in inventory.signals if s.canonical_path == ('top','drive'))
    assert drive.aliases == (('top','u','i'),)
    assert drive.port_refs[0].direction == 'input'
    assert drive.port_refs[0].source_location.start.line == 1
    assert drive.id.startswith('sig_') and len(drive.id) == 68
    assert get_signal_inventory(make_context()) is not inventory


def test_signal_ids_do_not_use_flattened_numbers(make_context):
    from amsforge.probes.inventory import get_signal_inventory
    one = get_signal_inventory(make_context('module top; integer x; initial x=1; endmodule'))
    two = get_signal_inventory(make_context('module top; integer earlier; integer x; initial x=1; endmodule'))
    assert one.signals[0].id == next(s for s in two.signals if s.canonical_path == ('top','x')).id


def test_parameters_and_analog_locals_are_not_event_slots(make_context):
    from amsforge.probes.inventory import get_signal_inventory
    context=make_context('module top; parameter integer p=1; electrical v; real local; analog begin local=V(v); I(v)<+local; end endmodule')
    assert [(s.canonical_path,s.kind) for s in get_signal_inventory(context).signals] == [(('top','v'),'electrical_node')]


def test_missing_identity_metadata_and_hash_collision_fail(make_context,monkeypatch):
    import amsforge.probes.inventory as api
    context=make_context('module top; integer x,y; initial begin x=1;y=2;end endmodule')
    with pytest.raises(ValueError,match='representative'):
        api.get_signal_inventory(replace(context,design=replace(context.design,canonical_symbols=())))
    monkeypatch.setattr(api,'semantic_digest',lambda *args:'0'*64)
    with pytest.raises(ValueError,match='collision'):
        api.get_signal_inventory(context)


def test_bridge_identity_and_public_path_collision(mixed_context):
    from amsforge.probes.inventory import get_signal_inventory
    entries=get_signal_inventory(mixed_context).signals
    bridge=next(s for s in entries if s.kind=='bridge_signal')
    assert bridge.canonical_path==('top','sample')
    assert bridge.id != dict(bridge.metadata)['endpoint_id']
    changed=replace(mixed_context.module.bridges[0],id='clk')
    context=replace(mixed_context,module=replace(mixed_context.module,bridges=(changed,)))
    with pytest.raises(ValueError,match='path collision'):
        get_signal_inventory(context)

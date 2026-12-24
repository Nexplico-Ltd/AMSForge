# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Independent source-cross IR boundaries and domain projection."""
from dataclasses import replace
import json
import pytest
from amsforge.frontend.semantic import Domain, ValueType
from amsforge.frontend.source import SourcePosition, SourceSpan
from amsforge.frontend.syntax import PortDirection
from amsforge.ir import parse_ir_json, render_ir_json, validate_ir, IRValidationError
from amsforge.ir.extended import IROrigin
from amsforge.ir.model import IRModule, IRDeclaration, IRExpr, IRProcess, IRContribution, IREventProcess, IRBlockingAssignment, IRNonblockingAssignment
from amsforge.ir.partition import partition_mixed_ir


def cross_ir():
    from amsforge.ir.cross import IRCrossEvent, IRCrossState
    span = SourceSpan('cross.vams', SourcePosition(0, 1, 1), SourcePosition(10, 1, 11))
    origin = IROrigin('o0', ('top',), 'top', None, span)
    def expr(id, kind, **kw):
        return IRExpr(id, kind, ValueType.REAL, span, origin_id='o0', **kw)
    clk = IRDeclaration('d0', 'clk', 'port', ValueType.REAL, Domain.ANALOG, span, port_direction=PortDirection.INOUT, origin_id='o0')
    count = IRDeclaration('d1', 'count', 'variable', ValueType.INTEGER, Domain.NONE, span, origin_id='o0')
    target = expr('a0', 'probe_v', operands=(expr('a1', 'reference', symbol='clk'),))
    analog = IRProcess('pa', (IRContribution('sa', target, expr('a2', 'literal', literal_value=1.), span, 'o0'),), span, 'o0')
    assignment = IRBlockingAssignment('s0', IRExpr('e0', 'reference', ValueType.INTEGER, span, symbol='count', origin_id='o0'), IRExpr('e1', 'literal', ValueType.INTEGER, span, literal_value=1, origin_id='o0'), span, 'o0')
    body = IREventProcess('pc', 'cross', (assignment,), span, origin_id='o0')
    monitor = IRCrossEvent('c0', expr('c1', 'reference', symbol='clk'), expr('c2', 'literal', literal_value=.9), 1, 'pc', span, 'o0')
    state = IRCrossState('count', 'pc', 0, span, 'o0')
    return IRModule('1.12', 'top', ('clk',), (clk, count), (analog,), span, (body,), origins=(origin,), cross_events=(monitor,), cross_states=(state,))


def test_cross_roundtrip_and_projection_preserve_source_identity():
    module = cross_ir()
    encoded = render_ir_json(module)
    assert render_ir_json(parse_ir_json(encoded)) == encoded
    parts = partition_mixed_ir(module)
    assert not parts.analog.cross_events and not parts.analog.cross_states
    assert [d.name for d in parts.analog.declarations] == ['clk']
    assert parts.event.cross_states[0].initial_value == 0
    assert parts.event.event_processes[0].kind == 'cross'
    assert parts.event.cross_events[0].origin_id == 'o0'
    validate_ir(parts.analog)
    validate_ir(parts.event)


@pytest.mark.parametrize('damage', ['direction', 'body', 'node', 'threshold', 'origin', 'owner', 'initial', 'duplicate', 'nba'])
def test_forged_cross_ir_cannot_bypass_semantics(damage):
    m = cross_ir()
    c, s, p = m.cross_events[0], m.cross_states[0], m.event_processes[0]
    if damage == 'direction': m = replace(m, cross_events=(replace(c, direction=True),))
    elif damage == 'body': m = replace(m, cross_events=(replace(c, body_id='missing'),))
    elif damage == 'node': m = replace(m, cross_events=(replace(c, node=replace(c.node, symbol='count')),))
    elif damage == 'threshold': m = replace(m, cross_events=(replace(c, threshold=replace(c.threshold, literal_value=float('nan'))),))
    elif damage == 'origin': m = replace(m, cross_events=(replace(c, origin_id='missing'),))
    elif damage == 'owner': m = replace(m, cross_states=(replace(s, owner_body_id='missing'),))
    elif damage == 'initial': m = replace(m, cross_states=(replace(s, initial_value=True),))
    elif damage == 'duplicate': m = replace(m, cross_events=(c, c))
    else:
        a = p.statements[0]
        m = replace(m, event_processes=(replace(p, statements=(IRNonblockingAssignment(a.id, a.target, a.value, a.span, a.origin_id),)),))
    with pytest.raises(IRValidationError): validate_ir(m)


@pytest.mark.parametrize('version', ['1.10', '1.11'])
def test_legacy_schema_rejects_even_empty_cross_payload_keys(version):
    m = cross_ir()
    raw = json.loads(render_ir_json(m))
    raw['schema_version'] = version
    raw['cross_events'] = []
    raw['cross_states'] = []
    with pytest.raises(IRValidationError): parse_ir_json(json.dumps(raw))
    with pytest.raises(IRValidationError): validate_ir(replace(m, schema_version=version))


def test_cross_default_initialization_cannot_be_forged_in_ir():
    m=cross_ir()
    with pytest.raises(IRValidationError):
        validate_ir(replace(m,cross_states=(replace(m.cross_states[0],initial_value=7),)))


@pytest.mark.parametrize('projection',[False,True])
@pytest.mark.parametrize('symbol',['count','missing'])
def test_empty_analog_context_does_not_authorize_forged_electrical_reference(projection,symbol):
    m=partition_mixed_ir(cross_ir()).event if projection else cross_ir()
    m=replace(m,ports=(),analog_processes=(),cross_events=(replace(m.cross_events[0],node=replace(m.cross_events[0].node,symbol=symbol)),))
    with pytest.raises(IRValidationError):parse_ir_json(json.dumps(__import__('amsforge.ir.codec',fromlist=['_module_to_data'])._module_to_data(m)))


@pytest.mark.parametrize('aliases',[['top.clk'],(['top.clk'],),('unknown.clk',),('top.clk','top.clk')])
def test_cross_alias_metadata_rejects_malformed_or_unknown_aliases(aliases):
    m=cross_ir()
    c=replace(m.cross_events[0],source_aliases=aliases)
    with pytest.raises(IRValidationError):validate_ir(replace(m,cross_events=(c,)))

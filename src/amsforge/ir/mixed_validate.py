# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Independent validation of mixed IR and bridge ownership."""
from dataclasses import fields, is_dataclass
import math
from amsforge.bridges.model import BridgeSpec
from amsforge.frontend.semantic import Domain, ValueType
from amsforge.ir.model import IRExpr


def validate_mixed_ir(module):
    from amsforge.ir.validate import validate_ir, IRValidationError
    from amsforge.ir.partition import _domain_views
    from amsforge.runtime.cosim_contracts import validate_bindings, A2DBinding, D2ABinding
    from amsforge.runtime.event_values import EventExecutionError

    def fail(message, span=None):
        raise IRValidationError(message, span or module.span)

    if not isinstance(module.bridges, tuple) or not module.bridges:
        fail('mixed IR requires ordered bridge definitions')
    if not module.analog_processes or not module.event_processes:
        fail('mixed IR requires both domains')
    ids = set()
    def walk(node):
        if isinstance(node, tuple):
            for child in node:
                yield from walk(child)
        elif is_dataclass(node):
            yield node
            for field in fields(node):
                if field.name not in ('span', 'trigger', 'bridges'):
                    yield from walk(getattr(node, field.name))
    for node in walk(module):
        if hasattr(node, 'id'):
            if node.id in ids:
                fail('duplicate mixed node ID', node.span)
            ids.add(node.id)
    from amsforge.ir.model import IRDeclaration
    if not isinstance(module.declarations, tuple) or any(not isinstance(d, IRDeclaration) for d in module.declarations):
        fail('invalid mixed declarations')
    if any(d.domain not in (Domain.ANALOG, Domain.NONE) for d in module.declarations):
        fail('invalid mixed declaration domain')
    if len({d.name for d in module.declarations}) != len(module.declarations):
        fail('duplicate mixed declaration name')
    declarations = {d.name: d for d in module.declarations}
    for d in module.declarations:
        if d.kind == 'variable' and d.domain is not Domain.NONE:
            fail('event variable requires no analog domain', d.span)
    for node in walk(module.analog_processes):
        if isinstance(node, IRExpr) and node.kind == 'reference':
            d = declarations.get(node.symbol)
            if d is not None and d.kind == 'variable':
                fail('analog expressions cannot read event variables', node.span)
    analog, event = _domain_views(module)
    validate_ir(analog)
    validate_ir(event)
    a2d, d2a, channels = [], [], set()
    for b in module.bridges:
        if not isinstance(b, BridgeSpec):
            fail('invalid bridge record')
        for text in (b.id, b.direction, b.symbol, b.channel, b.quantity, b.config_path, b.pointer):
            if not isinstance(text, str) or not text:
                fail('invalid bridge string field')
        if b.id in ids:
            fail('bridge ID collides with an IR node ID')
        ids.add(b.id)
        declaration = declarations.get(b.symbol)
        if declaration is None:
            fail('unknown bridge symbol')
        if b.direction == 'a2d':
            if b.channel in channels:
                fail('duplicate A2D channel')
            channels.add(b.channel)
            if b.quantity != 'voltage' or b.edge_direction not in ('rising', 'falling', 'both'):
                fail('unsupported A2D semantics')
            try:
                finite = all(type(v) in (int, float) and math.isfinite(v) for v in (b.threshold, b.hysteresis))
            except OverflowError:
                finite = False
            if not finite or b.hysteresis < 0 or b.value_map:
                fail('invalid A2D thresholds or mapping')
            a2d.append(A2DBinding(b.id, b.symbol, b.channel, declaration.span))
        elif b.direction == 'd2a':
            if b.quantity not in ('voltage', 'current') or b.threshold is not None:
                fail('invalid D2A semantics')
            if not isinstance(b.value_map, tuple) or any(not isinstance(p, tuple) for p in b.value_map):
                fail('D2A mapping must be immutable')
            d2a.append(D2ABinding(b.id, b.symbol, b.channel, b.value_map, declaration.span))
        else:
            fail('unsupported bridge direction')
    try:
        validate_bindings(event, tuple(a2d), tuple(d2a))
    except (EventExecutionError, OverflowError) as exc:
        fail(str(exc), getattr(exc, 'span', None))

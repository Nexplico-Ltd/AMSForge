# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Render inspectable artifacts from validated mixed-domain IR."""
from amsforge.bridges.config import render_bridge_config
from amsforge.bridges.model import BridgeConfiguration
from amsforge.ir.codec import render_ir_json
from amsforge.ir.model import IRModule,IRExpr
from amsforge.ir.extended_validate import walk_nodes
from amsforge.ir.partition import partition_mixed_ir
from amsforge.backends.ngspice.lower import lower_ngspice
from amsforge.backends.ngspice.render import render_netlist, render_veriloga


def render_mixed_backend(module: IRModule, config: BridgeConfiguration) -> dict[str, str]:
    parts = partition_mixed_ir(module)
    if module.name != config.module or module.bridges != config.bridges:
        raise ValueError('configuration does not match mixed IR')
    backend = lower_ngspice(parts.analog)
    return {'model.ir.json': render_ir_json(module), 'model.va': render_veriloga(backend),
            'model.cir': render_netlist(backend), 'bridges.json': render_bridge_config(config)}


def bound_capacitor_state_nodes(module,deck_bytes):
    """Map validated derivative-backed top ports to the bound deck instance."""
    analog=_observation_analog_view(module)
    lines=[line.split() for line in deck_bytes.decode('utf-8').splitlines()]
    instances=[tokens[1:-1] for tokens in lines if tokens and tokens[0].casefold()=='n1' and tokens[-1].casefold()=='af_instance']
    if len(instances)!=1:raise ValueError('project deck requires exactly one N1 model instance')
    if len(instances[0])!=len(analog.ports):raise ValueError('project deck model port count mismatch')
    mapping=dict(zip(analog.ports,instances[0]))
    backed=set()
    for node in walk_nodes(analog.analog_processes):
        if isinstance(node,IRExpr) and node.kind=='ddt':
            backed.update(v.symbol for v in node.operands[0].operands if v.kind=='reference')
    # ngspice has no voltage vector for ground, so a grounded port is not an observable state.
    return tuple(mapping[s] for s in analog.ports if s in backed and mapping[s].casefold() not in ('0','gnd'))


def bound_model_observation_nodes(module, deck_bytes):
    """Return driven voltage ports and ports without model contributions."""
    from amsforge.ir.model import IRContribution
    analog=_observation_analog_view(module)
    instances=[line.split()[1:-1] for line in deck_bytes.decode().splitlines()
               if line.split() and line.split()[0].casefold()=='n1' and line.split()[-1].casefold()=='af_instance']
    if len(instances)!=1 or len(instances[0])!=len(analog.ports):
        raise ValueError('project deck requires one correctly bound N1 instance')
    mapping=dict(zip(analog.ports,instances[0]))
    driven=set(); written=set()
    for node in walk_nodes(analog.analog_processes):
        if isinstance(node,IRContribution):
            targets={v.symbol for v in node.target.operands if v.kind=='reference'}
            written.update(targets)
            if node.target.kind=='probe_v' and len(node.target.operands)==1:
                driven.update(targets)
    # Aliased deck nodes cannot be treated as undriven input ports.
    written_nodes={mapping[s].casefold() for s in written if s in mapping}
    return (tuple(mapping[s] for s in analog.ports if s in driven),
            tuple(mapping[s] for s in analog.ports if mapping[s].casefold() not in written_nodes))


def _observation_analog_view(module):
    """Keep mixed validation, without requiring an empty event projection to execute."""
    if module.event_processes:
        return partition_mixed_ir(module).analog
    from amsforge.ir.validate import validate_ir
    from amsforge.ir.extended_validate import domain_views
    validate_ir(module)
    return domain_views(module)[0]

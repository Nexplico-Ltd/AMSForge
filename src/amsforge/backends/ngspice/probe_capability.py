# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Adapter-owned static observation bindings with native names kept private."""
from dataclasses import dataclass
import math
import re
from amsforge.ir.extended_validate import domain_views
from amsforge.probes.model import BackendBinding,CapabilityResult
from amsforge.probes.canonical import semantic_digest
from .mixed_compile import bound_capacitor_state_nodes,bound_model_observation_nodes


@dataclass(frozen=True, slots=True)
class NgspiceProbeCapabilities:
    bindings: tuple[BackendBinding, ...]
    native_fingerprint: str
    backend: str = 'ngspice'
    binding_error: str = ''

    @property
    def fingerprint(self):
        return semantic_digest('ngspice-probe-capability-v1',(self.bindings,self.native_fingerprint,self.binding_error))

    def check_probe_capability(self,signal,operation,binding):
        available=binding in self.bindings and binding.signal_id==signal.id and binding.operation==operation.name
        return CapabilityResult(signal.id,operation.name,self.backend,available,
                                '' if available else 'UNSUPPORTED_ANALOG_PROBE',
                                '' if available else 'No proven native observation binding supports this operation.',
                                ('static binding only; runtime qualification is separate',))


def build_ngspice_probe_capabilities(context,inventory,deck_bytes):
    if (deck_bytes is None or not context.module.analog_processes or
            context.module.event_processes and context.bridges is None):
        return NgspiceProbeCapabilities((),semantic_digest('unbound-native',()))
    try:
        return _build_bound_capabilities(context,inventory,deck_bytes)
    except ValueError as exc:
        # Invalid analog input is evidence only against analog requests. An
        # unrelated event-only selection must still be independently validated.
        return NgspiceProbeCapabilities((),semantic_digest('invalid-native',deck_bytes.hex()),
                                       binding_error=str(exc))


def _build_bound_capabilities(context,inventory,deck_bytes):
    bindings=[]; native=[]
    module=context.module
    state=bound_capacitor_state_nodes(module,deck_bytes)
    outputs,inputs=bound_model_observation_nodes(module,deck_bytes)
    analog,_=domain_views(module)
    instances=[line.split()[1:-1] for line in deck_bytes.decode('utf-8').splitlines()
               if line.split() and line.split()[0].casefold()=='n1' and line.split()[-1].casefold()=='af_instance']
    nodes=dict(zip(analog.ports,instances[0]))
    by_key={s.entity_key:s for s in inventory.signals}
    representatives=dict(context.design.canonical_symbols)
    for symbol,node in nodes.items():
        entry=by_key.get(('electrical_node',*representatives[symbol]))
        proof='capacitor_state' if node in state else 'model_output' if node in outputs else 'model_input' if node in inputs else None
        if entry is not None and proof is not None:
            identity=semantic_digest('native-voltage-binding',(node.casefold(),proof))
            bindings.append(BackendBinding(entry.id,'voltage','ngspice','analog',(entry.entity_key,proof,identity)))
            native.append((entry.id,node,proof))
    config=context.bridges
    if config is not None:
        endpoints={('a2d',e.channel):e for e in config.a2d_endpoints}
        endpoints.update({('d2a',e.channel):e for e in config.d2a_endpoints})
        endpoints.update({('sampled_real',e.channel):e for e in config.sampled_real_endpoints})
        for signal in inventory.signals:
            if signal.kind!='bridge_signal':continue
            metadata=dict(signal.metadata)
            endpoint=endpoints.get((metadata['direction'],metadata['channel']))
            if endpoint is None:continue
            evidence=_bridge_binding_evidence(endpoint,metadata['direction'],config,deck_bytes,state,outputs,inputs)
            if evidence is None:continue
            identity=semantic_digest('native-bridge-binding',evidence)
            bindings.append(BackendBinding(signal.id,'bridge_value','ngspice','analog',(signal.entity_key,identity)))
            native.append((signal.id,evidence))
    return NgspiceProbeCapabilities(tuple(sorted(bindings,key=lambda b:(b.signal_id,b.operation))),
                                    semantic_digest('native-observation-bindings',(tuple(sorted(native)),deck_bytes.hex())))


_DC_NUMBER=re.compile(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\Z')


def _bridge_binding_evidence(endpoint,direction,config,deck_bytes,state,outputs,inputs):
    """Conservative static topology proof for existing adapter observations."""
    lines=[line.split() for line in deck_bytes.decode('utf-8').splitlines()
           if line.strip() and not line.lstrip().startswith('*')]
    if any(t[0].casefold() in {'.include','.inc','.lib','.subckt','.ends','.if','.elseif','.else','.endif','.control','.endc'} for t in lines):
        return None
    external=[]
    external_nodes=set()
    capacitors={node.casefold() for node in state}
    for tokens in lines:
        kind=tokens[0][0].casefold()
        if kind=='c' and len(tokens)>=4:capacitors.update(n.casefold() for n in tokens[1:3])
        if kind not in ('v','i') or len(tokens)<4 or 'external' not in [t.casefold() for t in tokens[3:]]:continue
        external_nodes.update(n.casefold() for n in tokens[1:3])
        tail=[t.casefold() for t in tokens[3:]]
        if 'dc' not in tail:continue
        index=3+tail.index('dc')+1
        if index>=len(tokens) or not _DC_NUMBER.fullmatch(tokens[index]) or not math.isfinite(float(tokens[index])):continue
        external.append(('voltage' if kind=='v' else 'current',tokens[0].casefold(),tokens[1].casefold(),tokens[2].casefold()))
    def external_source(name,kind):
        named=[t for t in lines if t[0].casefold()==name.casefold()]
        matches=[s for s in external if s[:2]==(kind,name.casefold())]
        return matches[0] if len(named)==len(matches)==1 else None
    if direction=='d2a':
        if not endpoint.source_name:return None
        source=external_source(endpoint.source_name,endpoint.source_kind)
        return ('d2a',source) if source is not None else None
    if not endpoint.node:return None
    node=endpoint.node.casefold()
    mode='capacitor_state' if direction=='sampled_real' else endpoint.observation
    if mode=='capacitor_state':
        if node not in capacitors or node in external_nodes:return None
        return (direction,node,mode)
    if mode=='model_output':
        if node not in {n.casefold() for n in outputs} or node in external_nodes:return None
        for tokens in lines:
            if tokens[0].startswith('.') or node not in [v.casefold() for v in tokens[1:]]:continue
            if tokens[0].casefold()!='n1' and tokens[0][0].casefold() not in {'r','c','i'}:return None
        return (direction,node,mode)
    if mode=='ideal_source':
        drivers=[]
        for tokens in lines:
            if tokens[0].startswith('.') or node not in [v.casefold() for v in tokens[1:]]:continue
            kind=tokens[0][0].casefold()
            if kind=='v' and len(tokens)>=5 and tokens[1].casefold()==node and tokens[2]=='0':
                matches=[e for e in config.d2a_endpoints if e.source_kind=='voltage' and e.source_name.casefold()==tokens[0].casefold()]
                source=external_source(tokens[0],'voltage')
                if len(matches)!=1 or source is None:return None
                drivers.append((matches[0].channel,source))
            elif kind in {'r','c','i'} and node in [v.casefold() for v in tokens[1:3]]:continue
            elif tokens[0].casefold()=='n1' and node in {n.casefold() for n in inputs}:continue
            else:return None
        return (direction,node,mode,drivers[0]) if len(drivers)==1 else None
    return None

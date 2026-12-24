# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Fail explicitly at the native boundary until mappings have semantic evidence."""
from __future__ import annotations

from amsforge.bridges.model import BridgeConfiguration
from amsforge.ir.model import IRModule
from amsforge.ir.validate import validate_ir
from .mixed_compile import render_mixed_backend
from .mixed_simulate import _validate_mixed_deck
from .native_capability import qualified_mappings
from .native_evidence import (
    CapabilityEvidence, NativeArtifacts, NativeDiagnostic, NativeEligibility,
    serialize_capability,
)
from .simulate import SimulationError


class NativeLoweringError(ValueError):
    def __init__(self, diagnostics: tuple[NativeDiagnostic, ...]):
        self.diagnostics = diagnostics
        super().__init__('; '.join(d.message for d in diagnostics))


def check_native_eligibility(module: IRModule, config: BridgeConfiguration,
                             deck_bytes: bytes, evidence: CapabilityEvidence) -> NativeEligibility:
    validate_ir(module)
    serialize_capability(evidence)
    if module.name != config.module or module.bridges != config.bridges:
        raise ValueError('bridge configuration does not match validated mixed IR')
    diagnostics = []
    try:
        rendered = render_mixed_backend(module, config)
        _validate_mixed_deck(deck_bytes, rendered['model.cir'])
    except SimulationError as exc:
        diagnostics.append(NativeDiagnostic('NATIVE_DECK_BINDING', str(exc)))
    # Inspect only active cards. No private derived deck is produced on refusal.
    cards = []
    for line in deck_bytes.decode('utf-8').splitlines()[1:]:
        tokens = line.split()
        if not tokens or tokens[0].startswith('*'):
            continue
        if tokens[0].casefold() == '.end':
            break
        cards.append(tokens)
    for endpoint in config.d2a_endpoints:
        matches = [card for card in cards if card[0].casefold() == endpoint.source_name.casefold()]
        if len(matches) != 1 or len(matches[0]) != 6 or matches[0][3].casefold() != 'dc' or matches[0][-1].casefold() != 'external':
            diagnostics.append(NativeDiagnostic('NATIVE_DECK_BINDING',
                f'{endpoint.source_name}: one explicit DC-initialized EXTERNAL source required'))
        elif matches[0][1] == '0':
            diagnostics.append(NativeDiagnostic('NATIVE_DECK_BINDING',
                f'{endpoint.source_name}: reversed source terminal polarity has no qualified mapping'))
    supported = qualified_mappings(evidence)
    for bridge in config.bridges:
        key = 'a2d_binary' if bridge.direction == 'a2d' else 'd2a_binary'
        if key not in supported:
            diagnostics.append(NativeDiagnostic('NATIVE_MAPPING_UNQUALIFIED',
                f'{bridge.id}: no qualified built-in {bridge.direction.upper()} mapping',
                config_path=bridge.config_path, pointer=bridge.pointer))
    for process in module.event_processes:
        diagnostics.append(NativeDiagnostic('NATIVE_EVENT_UNSUPPORTED',
            'native event lowering is unqualified: initialization, assignment visibility and exact ordering require evidence',
            span=process.span))
    if not diagnostics:
        diagnostics.append(NativeDiagnostic('NATIVE_MAPPING_UNQUALIFIED',
            'no native compiler mappings are implemented in this investigation'))
    return NativeEligibility(False, tuple(diagnostics))


def lower_native(module: IRModule, config: BridgeConfiguration,
                 deck_bytes: bytes, evidence: CapabilityEvidence) -> NativeArtifacts:
    result = check_native_eligibility(module, config, deck_bytes, evidence)
    raise NativeLoweringError(result.diagnostics)

# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Immutable backend-neutral observation records."""
from dataclasses import dataclass
from amsforge.frontend.source import SourceSpan
from .selectors import HierarchicalSelector


@dataclass(frozen=True, slots=True)
class PortRef:
    path: tuple[str, ...]
    direction: str
    source_location: SourceSpan


@dataclass(frozen=True, slots=True)
class SignalEntry:
    id: str
    canonical_path: tuple[str, ...]
    aliases: tuple[tuple[str, ...], ...]
    kind: str
    entity_key: tuple
    port_refs: tuple[PortRef, ...] = ()
    source_locations: tuple[SourceSpan, ...] = ()
    metadata: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class SignalInventory:
    signals: tuple[SignalEntry, ...]
    schema_version: str = '1.0'


@dataclass(frozen=True, slots=True)
class ProbeRequest:
    selector: str | HierarchicalSelector
    operation: str
    source_location: SourceSpan | None = None


@dataclass(frozen=True, slots=True)
class ProbeConfig:
    probes: tuple[ProbeRequest, ...]
    schema_version: str = '1.0'


@dataclass(frozen=True, slots=True)
class ProbeDiagnostic:
    code: str
    message: str
    selector: str = ''
    signal_id: str = ''
    source_location: SourceSpan | None = None
    hint: str = ''
    severity: str = 'error'


@dataclass(frozen=True, slots=True)
class ConfigResult:
    config: ProbeConfig | None
    diagnostics: tuple[ProbeDiagnostic, ...] = ()


@dataclass(frozen=True, slots=True)
class SelectionSource:
    original_selector: str
    canonical_selector: HierarchicalSelector
    selected_path: tuple[str, ...]
    signal_id: str
    operation: str
    source_location: SourceSpan | None = None


@dataclass(frozen=True, slots=True)
class ResolvedProbe:
    signal_id: str
    entity_key: tuple
    operation: str
    selected_aliases: tuple[tuple[str, ...], ...]
    selection_sources: tuple[SelectionSource, ...]


@dataclass(frozen=True, slots=True)
class BackendBinding:
    signal_id: str
    operation: str
    backend: str
    role: str
    key: tuple


@dataclass(frozen=True, slots=True)
class CapabilityResult:
    signal_id: str
    operation: str
    backend: str
    observable: bool
    reason_code: str = ''
    message: str = ''
    constraints: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ProbeEnvironment:
    providers: tuple
    bindings: tuple[BackendBinding, ...]
    fingerprint: str


@dataclass(frozen=True, slots=True)
class ValidatedProbePlan:
    requests: tuple[ProbeRequest, ...]
    probes: tuple[ResolvedProbe, ...]
    bindings: tuple[BackendBinding, ...]
    capabilities: tuple[CapabilityResult, ...]
    elaboration_fingerprint: str
    backend_fingerprint: str
    registry_fingerprint: str
    fingerprint: str
    normalization_version: str = '1'
    schema_version: str = '1.0'


@dataclass(frozen=True, slots=True)
class ChangeClassification:
    change_type: str
    previous_value: tuple
    current_value: tuple
    affected_signals: tuple[str, ...]
    reason_code: str
    approval_required: bool = True


@dataclass(frozen=True, slots=True)
class PendingProbePlan:
    previous: ValidatedProbePlan
    candidate: ValidatedProbePlan
    changes: tuple[ChangeClassification, ...]
    approval_token: str
    schema_version: str = '1.0'


@dataclass(frozen=True, slots=True)
class ApprovalRecord:
    token: str
    changes: tuple[ChangeClassification, ...]
    previous_fingerprint: str
    candidate_fingerprint: str
    elaboration_fingerprint: str
    backend_fingerprint: str
    registry_fingerprint: str
    accepted: bool
    digest: str
    schema_version: str = '1.0'


@dataclass(frozen=True, slots=True)
class ValidationResult:
    status: str
    diagnostics: tuple[ProbeDiagnostic, ...] = ()
    probe_plan: ValidatedProbePlan | None = None
    pending_plan: PendingProbePlan | None = None
    revalidated: bool = False
    schema_version: str = '1.0'

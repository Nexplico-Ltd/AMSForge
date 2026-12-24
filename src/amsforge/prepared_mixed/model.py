# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Immutable prepared descriptor metadata, independent of execution ownership."""
from dataclasses import dataclass
from fractions import Fraction
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from amsforge.frontend.source import SourceSpan
    from amsforge.ir.model import IRModule
    from amsforge.bridges.model import BridgeConfiguration
    from amsforge.runtime.physical_time import CosimConfig
    from amsforge.backends.ngspice.cosim_config import NgspiceCosimConfig
    from amsforge.probes.recording.model import PreparedRecording, RequestedGrid
    from amsforge.project_job_protocol import CapturedProjectJob
    from amsforge.runtime.rust_core.lower import LoweredProgram


@dataclass(frozen=True, slots=True)
class PreparedAsset:
    sha256: str
    size: int
    role: str
    logical_path: str | None
    resolved_path: str | None


@dataclass(frozen=True, slots=True)
class PreparedReferences:
    module_ir: str
    event_ir: str
    physical_program: str
    source_spans: str
    resolved_bridges: str
    backend: str
    runtime: str
    recording: str | None
    manifest_seed: str
    artifacts: str
    observations: str


@dataclass(frozen=True, slots=True)
class PreparedDescriptor:
    nonce: str
    assets: tuple[tuple[str, PreparedAsset], ...]
    prepared: PreparedReferences
    schema_version: str = '1.0'
    kind: str = 'amsforge-prepared-mixed'


@dataclass(frozen=True, slots=True)
class PreparedDiagnostic:
    category: str
    message: str
    span: "SourceSpan"


@dataclass(frozen=True, slots=True)
class ObservationSpec:
    cdr_observations: bool
    cdr_ui_seconds: Fraction | None
    cdr_control_symbol: str | None
    cdr_control_node: str | None
    observation_times: "tuple[Fraction, ...] | RequestedGrid"
    requested_observation_policy: str | None
    source_config_path: str | None
    source_stop_seconds: Fraction | None
    source_inputs: tuple[tuple[str, str], ...]
    cdr_inputs: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class PreparedMixedExecution:
    job: "CapturedProjectJob"
    module: "IRModule"
    event_module: "IRModule"
    resolved: "BridgeConfiguration"
    physical_program: "LoweredProgram | None"
    native_diagnostics: tuple[PreparedDiagnostic, ...]
    source_spans: "tuple[SourceSpan, ...]"
    backend: "NgspiceCosimConfig"
    runtime: "CosimConfig"
    recording: "PreparedRecording | None"
    manifest_seed: bytes
    artifacts: tuple[tuple[str, bytes], ...]
    observations: ObservationSpec

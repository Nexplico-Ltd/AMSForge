# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Owned input snapshots and actionable verification failures."""
from dataclasses import dataclass


class VerificationError(ValueError):
    pass


@dataclass(frozen=True)
class CapturedArtifact:
    name: str
    content: bytes
    sha256: str


@dataclass(frozen=True)
class ReferenceBundle:
    policy: dict
    stimulus: tuple[dict, ...]
    golden: dict
    provenance: dict
    artifacts: tuple[CapturedArtifact, ...]


@dataclass(frozen=True)
class CDRRun:
    manifest: dict
    events: tuple[dict, ...]
    vctrl: tuple[dict, ...]
    artifacts: tuple[CapturedArtifact, ...]

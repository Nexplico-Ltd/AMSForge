# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""All-or-nothing static probe validation."""
from dataclasses import replace
from .inventory import get_signal_inventory
from .resolve import resolve_probes,sorted_diagnostics
from .capability import resolve_capabilities
from .fingerprints import elaboration_fingerprint,normalized_requests,plan_fingerprint
from .model import ValidatedProbePlan,ValidationResult


def validate_probes(context, config, *, registry, environment) -> ValidationResult:
    probes,resolution_errors=resolve_probes(get_signal_inventory(context),config,registry)
    bindings,capabilities,capability_errors=resolve_capabilities(context,probes,registry,environment)
    errors=sorted_diagnostics((*resolution_errors,*capability_errors))
    if errors:return ValidationResult('invalid',errors)
    plan=ValidatedProbePlan(normalized_requests(config.probes),probes,bindings,capabilities,
                            elaboration_fingerprint(context),environment.fingerprint,registry.fingerprint,'')
    plan=replace(plan,fingerprint=plan_fingerprint(plan))
    return ValidationResult('valid',probe_plan=plan)

# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Offline validation of optional supervised native execution evidence."""

import math
import re

from .jsonio import require


def validate_execution_evidence(execution: dict) -> None:
    """Check present blocks; older unsupervised runs have neither block."""
    digest = execution.get('ngspice_shared_library_sha256')
    if 'source_cross_events' in execution:
        require(execution.get('ir_schema_version')=='1.12','source cross: evidence requires schema 1.12')
        from amsforge.backends.ngspice.source_cross import validate_source_cross_evidence
        from amsforge.backends.ngspice.shared import NgspiceLibraryError
        from .model import VerificationError
        block=execution['source_cross_events']
        try:
            validate_source_cross_evidence(block,library_sha256=digest,inventory=block.get('inventory') if type(block) is dict else None)
        except NgspiceLibraryError as exc:raise VerificationError(str(exc)) from exc
    if 'ngspice_crossing_refinement' in execution:
        from amsforge.backends.ngspice.crossing import validate_crossing_refinement
        from amsforge.backends.ngspice.shared import NgspiceLibraryError
        from .model import VerificationError
        try:
            validate_crossing_refinement(execution['ngspice_crossing_refinement'], library_sha256=digest)
        except NgspiceLibraryError as exc:
            raise VerificationError(str(exc)) from exc
    if 'ngspice_thread_policy' in execution:
        policy = execution['ngspice_thread_policy']
        require(type(policy) is dict and set(policy) == {
            'schema_version', 'command', 'requested', 'observed', 'setup_phase',
            'library_sha256', 'omp_num_threads_environment'},
            'thread policy: invalid fields')
        require(policy['schema_version'] == '1.0' and
                policy['command'] == 'set num_threads=1' and
                type(policy['requested']) is int and policy['requested'] == 1 and
                type(policy['observed']) is int and policy['observed'] == 1 and
                policy['setup_phase'] == 'before_osdi_and_circuit_load' and
                policy['library_sha256'] == digest and
                re.fullmatch(r'[0-9a-f]{64}', str(digest)) is not None and
                (policy['omp_num_threads_environment'] is None or
                 type(policy['omp_num_threads_environment']) is str),
                'thread policy: inconsistent native evidence')
        environment = execution.get('openmp_num_threads')
        if environment is not None:
            expected = policy['omp_num_threads_environment'] or 'not configured: runtime default'
            require(environment == expected, 'thread policy: environment mismatch')
    if 'execution_supervision' in execution:
        block = execution['execution_supervision']
        require('ngspice_thread_policy' in execution,
                'execution supervision: missing thread policy')
        require(type(block) is dict and set(block) == {
            'schema_version', 'mode', 'deadline_seconds', 'cleanup_reserve_seconds',
            'wall_seconds', 'parent_peak_rss_bytes', 'worker_peak_rss_bytes',
            'descendants_peak_rss_bytes', 'combined_peak_rss_bytes',
            'parent_peak_cpu_seconds', 'worker_peak_cpu_seconds',
            'combined_peak_cpu_seconds', 'descendants_reaped'},
            'execution supervision: invalid fields')
        require(block['schema_version'] == '1.0' and
                block['mode'] == 'process-group-worker' and
                block['descendants_reaped'] is True,
                'execution supervision: invalid mode or reaping')
        for name in ('deadline_seconds', 'cleanup_reserve_seconds', 'wall_seconds',
                     'parent_peak_cpu_seconds', 'worker_peak_cpu_seconds',
                     'combined_peak_cpu_seconds'):
            value = block[name]
            require(type(value) in (int, float) and math.isfinite(value) and value >= 0,
                    f'execution supervision: invalid {name}')
        for name in ('parent_peak_rss_bytes', 'worker_peak_rss_bytes',
                     'descendants_peak_rss_bytes', 'combined_peak_rss_bytes'):
            require(type(block[name]) is int and block[name] >= 0,
                    f'execution supervision: invalid {name}')
        budget = block['deadline_seconds']
        require(budget > 0 and block['cleanup_reserve_seconds'] == min(5., .1 * budget) and
                block['wall_seconds'] < budget and
                block['combined_peak_rss_bytes'] >= max(block['parent_peak_rss_bytes'],
                                                        block['worker_peak_rss_bytes'],
                                                        block['descendants_peak_rss_bytes']) and
                block['combined_peak_cpu_seconds'] >= max(block['parent_peak_cpu_seconds'],
                                                          block['worker_peak_cpu_seconds']),
                'execution supervision: inconsistent deadline or resources')
        if 'wall_timeout_seconds' in execution:
            require(execution['wall_timeout_seconds'] == budget,
                    'execution supervision: budget mismatch')

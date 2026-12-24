# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Standalone text and Markdown presentation of validated verification results."""
import html
import json

from .compare import FAMILIES
from .jsonio import require
from .result import validate_verification


def render_verification(value: dict, *, format: str) -> str:
    require(format in ('text','markdown'),'unsupported report format')
    value=validate_verification(value);markdown=format=='markdown'
    def display(item):
        text=json.dumps(item,sort_keys=True,ensure_ascii=False) if isinstance(item,(dict,list)) else str(item)
        return html.escape(text).replace('|','\\|').replace('\n',' ') if markdown else text.replace('\n',' ')
    lines=['# CDR verification' if markdown else 'CDR verification','',f"Status: {value['status']}",f"Profile: {value['profile']}",'']
    if markdown:lines+=['| Family | Status | Quantity | DUT | Reference | Difference | Limits | Reason |','| --- | --- | --- | --- | --- | --- | --- | --- |']
    else:lines+=['Family | Status | Quantity | DUT | Reference | Difference | Limits']
    for name in FAMILIES:
        family=value['families'][name];checks=family['checks']
        # Include representative checks on success; retain every failure reason.
        selected=[check for check in checks if check['status']!='passed'] or checks[:2]
        for check in selected:
            cells=[name,check['status'],check['id']+' ('+check['units']+')',check['dut'],check['reference'],check['difference'],check['limits']]
            if markdown:cells.append(check['reason'] or '')
            line=' | '.join(display(cell) for cell in cells)
            lines.append('| '+line+' |' if markdown else line)
            if check['reason'] and not markdown:lines.append('Reason: '+display(check['reason']))
    provenance=value['provenance'];execution=provenance['execution'];verifier=provenance['verifier']
    lines+=['','## Provenance' if markdown else 'Provenance',
            'Execution Revision: '+display(execution['project_revision']),
            'Verifier Revision: '+display(verifier['revision']),
            'OpenVAF: '+display(execution['openvaf']),'ngspice: '+display(execution['ngspice']),
            'Image: '+display(execution['base_image']), 'Image digest: '+display(execution['image_digest']),
            'Native library SHA-256: '+display(execution['ngspice_shared_library_sha256']),
            'Integral strategy: '+display(execution['analog_integral_strategy']),
            'Solver maximum step: '+display(execution['max_step_seconds']),
            'Event-time tolerance: '+display(execution['event_time_tolerance_seconds']),
            'Verifier: '+display(verifier),
            'Scope: frozen noise-free 4096 UI CDR correlation; final MVP acceptance is a separate gate.','',
            'Detailed windows, voltage checks, measurements, and origins are retained in verification.json.']
    solver=execution['ngspice_solver'] if value['schema_version']=='1.1' else {'mode':'unrecorded'}
    capability=execution.get('ngspice_discontinuity_capability')
    lines+=['', 'External-input discontinuity: '+display(capability['capability'] if capability else 'not recorded')]
    if capability:
        lines.append('Discontinuity patch SHA-256: '+display(capability['discontinuity_patch_sha256']))
        lines.append('Discontinuity manifest SHA-256: '+display(capability['manifest_sha256']))
    crossing=execution.get('ngspice_crossing_refinement')
    lines.append('Clock crossing refinement: '+display(crossing['strategy'] if crossing else 'not recorded'))
    if crossing:
        lines.append('Crossing resolution seconds: '+display(crossing['resolution_seconds']))
        lines.append('Crossing patch SHA-256: '+display(crossing['capability']['crossing_patch_sha256']))
    policy=execution.get('ngspice_thread_policy')
    supervision=execution.get('execution_supervision')
    lines.append('Native thread policy: '+display(policy['command'] if policy else 'not recorded'))
    lines.append('Execution supervision: '+display(supervision['mode'] if supervision else 'not recorded'))
    if supervision:
        lines.append('Combined peak RSS bytes: '+display(supervision['combined_peak_rss_bytes']))
    lines+=['', 'Solver precision: '+display(solver['mode'])]
    if solver['mode']=='explicit':
        for key,unit in (('reltol','dimensionless'),('abstol','A'),('vntol','V')):
            lines.append(key+' ('+unit+'): requested '+display(solver['requested_options'][key])+
                         ', observed '+display(solver['observed_options'][key]))
    for section in ('run_artifacts','reference_artifacts'):
        lines+=['',section+':']
        lines += [display(name)+': '+display(digest) for name,digest in sorted(provenance[section].items())]
    return '\n'.join(lines)+'\n'

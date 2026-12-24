# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Public inspection orchestration with atomic successful or failed evidence."""
from dataclasses import asdict
import math
from pathlib import Path
import shutil
import tempfile
import time
from .inspection_evidence import (InspectionCheck, InspectionReport, canonical,
    load_inspection_policy, policy_digest, serialize_inspection_report)
from .inspection_identity import file_digest, inspect_identity_bounded as inspect_identity
from .inspection_process import run_inspection_probe, validate_result
from .inspection_observations import validate_consumed_inputs
from .publish import _publish_new_directory


def inspect_ngspice(library: Path, output_dir: Path, *, probe_timeout: float=15.0, timeout: float=120.0) -> InspectionReport:
    for limit in (probe_timeout,timeout):
        if type(limit) not in (int,float) or not math.isfinite(limit) or limit<=0: raise ValueError('inspection limits must be positive and finite')
    deadline=time.monotonic()+timeout
    output_dir=Path(output_dir)
    if output_dir.exists() or output_dir.is_symlink(): raise FileExistsError('output directory already exists')
    if not output_dir.parent.is_dir(): raise FileNotFoundError('output parent directory does not exist')
    policy=load_inspection_policy()
    stage=Path(tempfile.mkdtemp(prefix=f'.{output_dir.name}.amsforge-',dir=output_dir.parent)).absolute()
    try:
        before=inspect_identity(library,work=stage/'passive-before',deadline=deadline)
        (stage/'identity-before.json').write_bytes(canonical(asdict(before)))
        checks=list(before.checks); results={}
        base=tuple(c.id for c in checks if c.id!='composition-inputs')
        for probe_id in policy['probes']:
            deps=base
            if probe_id!='api': deps+=('probe-api','probe-api-inputs')
            if probe_id=='osdi-composition' and any(c.id=='composition-inputs' for c in checks): deps+=('composition-inputs',)
            known={c.id:c for c in checks}
            if any(known[d].status!='pass' for d in deps):
                checks.append(InspectionCheck('probe-'+probe_id,True,'not-run','prerequisite-failed',deps,()))
                checks.append(InspectionCheck('probe-'+probe_id+'-inputs',True,'not-run','prerequisite-failed',('probe-'+probe_id,),()))
                continue
            work=stage/'probes'/probe_id
            outcome=run_inspection_probe(probe_id,Path(library).absolute(),work,timeout_seconds=probe_timeout,deadline=deadline)
            evidence=tuple((f'probes/{probe_id}/{name}',file_digest(work/name)) for name in outcome.files)
            checks.append(InspectionCheck('probe-'+probe_id,True,outcome.status,outcome.code,deps,evidence))
            if outcome.status=='pass':
                try:
                    value=validate_result((work/'result.json').read_bytes(),probe_id)
                    generated=file_digest(work/'model.osdi') if probe_id=='osdi-composition' else None
                    validate_consumed_inputs(value,before.identity,generated)
                    results[probe_id]=value
                    input_status,input_code='pass','matched-loaded-inputs'
                except (OSError,ValueError):
                    input_status,input_code='fail','loaded-input-identity-mismatch'
                checks.append(InspectionCheck('probe-'+probe_id+'-inputs',True,input_status,input_code,('probe-'+probe_id,),()))
            else:
                checks.append(InspectionCheck('probe-'+probe_id+'-inputs',True,'not-run','prerequisite-failed',('probe-'+probe_id,),()))
            if probe_id=='api':
                observed={row['name']:row['present'] for row in results.get('api',{}).get('apis',[])}
                # A crashed probe cannot be evidence of either presence or absence.
                for api in policy['apis']:
                    present=observed.get(api['name'])
                    status='pass' if present else ('unavailable' if present is False else 'not-run')
                    checks.append(InspectionCheck('api-'+api['name'],api['required'],status,'symbol-presence' if present else 'symbol-unavailable',('probe-api',),()))
        if 'adc' in results and 'adc-repeat' in results:
            keys=('samples','events')
            equal=all(results['adc'][key]==results['adc-repeat'][key] for key in keys)
            checks.append(InspectionCheck('fresh-process-repeat',True,'pass' if equal else 'fail','matching-observations' if equal else 'different-observations',('probe-adc','probe-adc-repeat'),()))
        else:
            checks.append(InspectionCheck('fresh-process-repeat',True,'not-run','prerequisite-failed',('probe-adc','probe-adc-repeat'),()))
        after=inspect_identity(library,work=stage/'passive-after',deadline=deadline)
        (stage/'identity-after.json').write_bytes(canonical(asdict(after)))
        equal=before==after
        evidence=tuple((name,file_digest(stage/name)) for name in ('identity-before.json','identity-after.json'))
        checks.append(InspectionCheck('unchanged-identity',True,'pass' if equal else 'fail','stable-identity' if equal else 'identity-changed',(),evidence))
        identity=before.identity
        if 'osdi-composition' in results:
            identity['composition']=sorted(results['osdi-composition']['inputs'],key=lambda row:row['path'])
        # Native model aliases are execution scaffolding, not published evidence.
        for path in stage.rglob('*'):
            if path.is_symlink(): path.unlink()
        expired=time.monotonic()>deadline
        checks.append(InspectionCheck('inspection-deadline',True,'fail' if expired else 'pass','inspection-deadline' if expired else 'within-deadline',(),()))
        status='pass' if all(c.status=='pass' for c in checks if c.required) else 'fail'
        report=InspectionReport('1.0','1.0',policy_digest(),status,identity,tuple(checks),())
        (stage/'report.json').write_bytes(serialize_inspection_report(report))
        _publish_new_directory(stage,output_dir)
        stage=None
        return report
    finally:
        if stage is not None: shutil.rmtree(stage)

# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Reconstruct complete evidence independently; incomplete cells cannot qualify."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
from statistics import median
from . import contracts as c, storage as s, freeze, commands
from .trial import evidence_inventory, compact_summary


def compare(candidate, reference, *, dense, boundary):
    if not candidate['complete'] or not reference['complete']:
        return dict(passed=False,wall_ratio=None,rss_limit_bytes=None)
    ratio=candidate['median_wall_seconds']/reference['median_wall_seconds']
    wall_limit=.80 if dense and boundary=='worker' else 1.05
    rss_limit=reference['median_rss_bytes']+max(.05*reference['median_rss_bytes'],4194304)
    return dict(passed=ratio<=wall_limit and candidate['median_rss_bytes']<=rss_limit,
                wall_ratio=ratio,wall_limit=wall_limit,rss_limit_bytes=rss_limit)


def _journal(directory, frozen, launcher, issues):
    path=directory/'journal.ndjson'
    if not path.exists(): return {}
    expected=[r for r in frozen['schedule'] if r['launcher']==launcher]
    rows={}; current=None; index=0
    data=path.read_bytes().splitlines(keepends=True)
    for i,line in enumerate(data):
        if not line.endswith(b'\n'):
            issues.append(dict(launcher=launcher,reason='truncated journal tail')); break
        try:
            row=json.loads(line,object_pairs_hook=s._pairs); s._finite(row)
        except (ValueError,TypeError) as exc: raise ValueError('invalid journal JSON') from exc
        kind=row.get('kind'); c.validate(kind,row)
        if kind=='start':
            if current is not None or index>=len(expected) or row['trial_id']!=expected[index]['trial_id'] or row['frozen_sha256']!=frozen['manifest_sha256']:
                raise ValueError('journal start is duplicate, out of order or outside freeze')
            current=row['trial_id']; rows[current]=dict(start=row,finish=None); index+=1
        elif kind=='finish':
            if current is None or row['trial_id']!=current: raise ValueError('journal finish without matching start')
            rows[current]['finish']=row; current=None
        else: raise ValueError('unexpected journal record')
    return rows


def _positive(value):
    return type(value) in (int,float) and math.isfinite(value) and value>0


def _validate_success(row, key, frozen, directory, output):
    case=frozen['capture']['cases'][key['case_index']]
    compact=directory/'compact-evidence.json'
    result=directory/'result'
    if result.exists():
        raise ValueError('successful trial retained raw scientific output under compact policy')
    measured=s.read_json(directory/'measurement.json')
    for name,want in (('exit_code',0),('cancelled',False),('timed_out',False),('descendant_failure',False),('cleanup_verified',True)):
        if type(measured.get(name)) is not type(want) or measured[name]!=want: raise ValueError('unsafe raw process outcome')
    if not c.validate_resources(measured.get('metrics')) or row['resources']!=measured['metrics'] or row['process']!={k:v for k,v in measured.items() if k!='metrics'}:
        raise ValueError('reported resource/process evidence differs from valid raw measurement')
    timeout=case['production_seconds'] if key['boundary']=='worker' else case['cli_seconds']
    wall=measured.get('wall_seconds'); rss=measured.get('metrics',{}).get('sampled_tree_rss_bytes',{})
    if not _positive(wall) or wall>timeout or type(measured.get('resource_samples')) is not int or measured['resource_samples']<=0:
        raise ValueError('invalid raw wall or resource samples')
    value=rss.get('value')
    if type(value) is not int or value<=0 or rss.get('unit')!='bytes' or rss.get('availability') not in ('available','partial'):
        raise ValueError('missing raw concurrent RSS')
    if case['rss_cap_bytes'] is not None and value>case['rss_cap_bytes']: raise ValueError('absolute RSS cap exceeded')
    if row['wall_seconds']!=wall or row['peak_rss_bytes']!=value or row['metric_diagnostics']: raise ValueError('reported metrics differ from raw measurements')
    argv=row['command']; fd=None
    if key['boundary']=='worker':
        try: fd=int(argv[argv.index('--supervisor-fd')+1]) if '--supervisor-fd' in argv else int(argv[-1])
        except (ValueError,IndexError): raise ValueError('missing recorded supervisor descriptor')
    expected,environment=commands.build(key,frozen,directory,supervisor_fd=fd)
    if argv!=expected or row['environment_sha256']!=s.digest(environment): raise ValueError('recorded command/environment differs')
    _validate_compact_success(row,key,frozen,directory,case,compact)
    return row['oracle']


def _validate_compact_success(row,key,frozen,directory,case,compact):
    if row['raw_outputs_retained'] or row['compact_evidence_sha256'] is None:
        raise ValueError('successful trial has no compact retention receipt')
    if not compact.is_file() or s.file_digest(compact)!=row['compact_evidence_sha256']:
        raise ValueError('compact evidence receipt digest differs')
    receipt=s.read_json(compact)
    expected=dict(schema_version='1.0',status='validated-and-discarded',
        frozen_sha256=frozen['manifest_sha256'],trial_id=key['trial_id'],
        result_inventory_sha256=s.digest(row['result_inventory']),result_bytes=row['result_bytes'],
        result_sizes_sha256=s.digest(row['result_sizes']),
        observed_sha256=s.digest(row['observed']),oracle_sha256=s.digest(row['oracle']),
        measurement_sha256=s.file_digest(directory/'measurement.json'),summary=compact_summary(row))
    if receipt!=expected:
        raise ValueError('compact evidence does not bind the retained measurements and validation')
    if (directory/'result').exists() or (directory/'verification').exists():
        raise ValueError('discarded scientific output remains outside the compact evidence')
    if (not row['result_inventory'] or set(row['result_inventory'])!=set(row['result_sizes'])
            or any(type(size) is not int or size<0 for size in row['result_sizes'].values())
            or sum(row['result_sizes'].values())!=row['result_bytes']
            or not set(case['scientific_files'])<=set(row['result_inventory'])
            or row['result_bytes']<=0):
        raise ValueError('compact evidence lacks the sealed scientific output inventory')
    oracle=row['oracle']
    if (oracle.get('case_id')!=case['id'] or oracle.get('status')!='passed'
            or set(oracle.get('scientific_files',{}))!=set(case['scientific_files'])):
        raise ValueError('compact evidence lacks successful independent scientific validation')
    if any(Path(name).suffix!='.json' and row['result_inventory'][name]!=digest
           for name,digest in oracle['scientific_files'].items()):
        raise ValueError('compact scientific digest differs from sealed file inventory')


def audit(frozen: Path, artifacts: Path, output: Path) -> dict:
    value=freeze.load(frozen); root=Path(artifacts).absolute(); output=Path(output).absolute()
    if output.exists(): raise FileExistsError(output)
    if root==output or root in output.parents: raise ValueError('audit output must be outside retained experiment')
    verification=output.parent/(output.name+'.verification')
    if verification.exists(): raise FileExistsError(verification)
    issues=[]; accepted={}; statuses={}
    if (root/'protocol-deviation.json').exists(): issues.append(dict(reason='invalid-protocol',evidence=s.file_digest(root/'protocol-deviation.json')))
    if (root/'experiment.json').exists() and s.read_json(root/'experiment.json')!=dict(frozen_sha256=value['manifest_sha256'],mode=value['mode']):
        raise ValueError('experiment identity differs')
    for launcher in c.LAUNCHERS:
        directory=root/launcher; journal=_journal(directory,value,launcher,issues)
        expected={r['trial_id']:r for r in value['schedule'] if r['launcher']==launcher}
        if directory.exists():
            extra={p.name for p in directory.iterdir() if p.is_dir()}-set(expected)
            if extra: raise ValueError('unexpected trial directory outside frozen schedule')
        for trial_id,key in expected.items():
            entry=journal.get(trial_id)
            if entry is None:
                statuses[trial_id]='missing'; continue
            if entry['finish'] is None:
                statuses[trial_id]='interrupted'; continue
            trial_dir=directory/trial_id
            if s.file_digest(trial_dir/'trial.json')!=entry['finish']['record_sha256']: raise ValueError('journal trial digest differs')
            row=c.validate('trial',s.read_json(trial_dir/'trial.json'))
            if row['key']!=key or row['frozen_sha256']!=value['manifest_sha256']: raise ValueError('trial identity differs')
            try:
                if evidence_inventory(trial_dir)!=row['evidence_inventory']: raise ValueError('retained trial evidence changed')
                if (trial_dir/'result').exists(): s.verify_inventory(trial_dir/'result',row['result_inventory'])
                statuses[trial_id]=row['status']
                if row['status']=='success':
                    oracle=_validate_success(row,key,value,trial_dir,verification/trial_id)
                    accepted[trial_id]=dict(row,oracle=oracle)
            except Exception as exc:
                statuses[trial_id]='validation_failure'
                issues.append(dict(trial_id=trial_id,reason=type(exc).__name__+': '+str(exc)))
    # Compare every required scientific stream with its matching repeat reference.
    keys={(r['launcher'],r['boundary'],r['case_id'],r['arm'],r['repeat']):r['trial_id'] for r in value['schedule']}
    for key in value['schedule']:
        trial_id=key['trial_id']; arm=key['arm']
        reference='shipping-before' if arm.startswith('shipping') else 'P'
        ref_id=keys[key['launcher'],key['boundary'],key['case_id'],reference,key['repeat']]
        if trial_id in accepted and ref_id in accepted and accepted[trial_id]['oracle']['scientific_files']!=accepted[ref_id]['oracle']['scientific_files']:
            statuses[trial_id]='validation_failure'; issues.append(dict(trial_id=trial_id,reason='scientific output mismatch'))
    cells=[]; by_cell={}
    for launcher in c.LAUNCHERS:
        for boundary in ('worker','cli'):
            for case in c.case_definitions():
                for arm in c.ARMS:
                    ids=[keys[launcher,boundary,case['id'],arm,r] for r in range(6)]
                    complete=all(statuses[t]=='success' for t in ids)
                    ordinary=[accepted[t] for t in ids[1:]] if complete else []
                    cell=dict(launcher=launcher,boundary=boundary,case_id=case['id'],arm=arm,complete=complete,
                        counts=dict(Counter(statuses[t] for t in ids)),median_wall_seconds=median(r['wall_seconds'] for r in ordinary) if ordinary else None,
                        median_rss_bytes=median(r['peak_rss_bytes'] for r in ordinary) if ordinary else None,
                        wall_range=[min(r['wall_seconds'] for r in ordinary),max(r['wall_seconds'] for r in ordinary)] if ordinary else None,
                        cpu=[{name:r['resources'][name] for name in ('tree_user_cpu_seconds','tree_system_cpu_seconds')} for r in ordinary],
                        scientific_reports=[r['oracle']['report'] for r in ordinary],
                        resource_evidence=[r['resources'] for r in ordinary],
                        output_bytes=[accepted[t]['result_bytes'] for t in ids[1:]] if complete else [])
                    cells.append(cell); by_cell[launcher,boundary,case['id'],arm]=cell
    comparisons=[]; controls=[]
    for launcher in c.LAUNCHERS:
        for boundary in ('worker','cli'):
            for case in c.case_definitions():
                for arm in ('N','H'):
                    cand=by_cell[launcher,boundary,case['id'],arm]; ref=by_cell[launcher,boundary,case['id'],'P']
                    row=dict(launcher=launcher,boundary=boundary,case_id=case['id'],arm=arm,
                        **compare(cand,ref,dense=case['parameters'].get('delay')==1000,boundary=boundary))
                    row['paired_wall_ratios']=[accepted[keys[launcher,boundary,case['id'],arm,r]]['wall_seconds']/accepted[keys[launcher,boundary,case['id'],'P',r]]['wall_seconds'] for r in range(1,6)] if cand['complete'] and ref['complete'] else []
                    comparisons.append(row)
                before=by_cell[launcher,boundary,case['id'],'shipping-before']; after=by_cell[launcher,boundary,case['id'],'shipping-after']
                controls.append(dict(launcher=launcher,boundary=boundary,case_id=case['id'],complete=before['complete'] and after['complete'],
                    wall_ratio=after['median_wall_seconds']/before['median_wall_seconds'] if before['complete'] and after['complete'] else None))
    passed={r['stage'] for r in value['prerequisites']['stages'] if r.get('status')=='passed'}
    architecture={'implementation','review','tests','release-build'}<=passed
    correctness=set(freeze.STAGES)<=passed
    report=c.record('audit',frozen_sha256=value['manifest_sha256'],mode=value['mode'],counts=dict(Counter(statuses.values())),
        cells=cells,comparisons=comparisons,controls=controls,issues=issues,architecture_complete=architecture,correctness_qualified=correctness,
        retained_data_policy=dict(mode='validated-summary-only',raw_result_replay_available=False,
                                  independent_validation='performed for each trial before result deletion'),
        performance_accepted=value['mode']=='official' and architecture and correctness and not issues
        and all(cell['complete'] for cell in cells) and all(r['passed'] for r in comparisons if r['arm']=='N'))
    s.write_new(output,report)
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('frozen','artifacts','output'): p.add_argument('--'+name,required=True,type=Path)
    a=p.parse_args(argv)
    try:
        report=audit(a.frozen,a.artifacts,a.output)
        if any(i.get('reason')=='invalid-protocol' for i in report['issues']): return 2
        return 0 if not report['issues'] and all(c['complete'] for c in report['cells']) else 1
    except (OSError,ValueError) as exc: print(str(exc)); return 2


if __name__=='__main__': raise SystemExit(main())

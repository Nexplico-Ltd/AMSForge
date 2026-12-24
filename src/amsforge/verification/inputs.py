# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Saved CDR qualification from captured inputs and source-mapped IR."""
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
import re

from amsforge.bridges.config import parse_bridge_config, render_bridge_config
from amsforge.elaboration import elaborate_project
from amsforge.ir import parse_ir_json, render_ir_json
from amsforge.ir.build_project import build_project_ir
from amsforge.ir.extended_validate import walk_nodes
from amsforge.ir.model import IRBlockingAssignment, IRNonblockingAssignment
from amsforge.project import CapturedSource, ProjectInput
from .jsonio import capture, exact_time, records, require, strict_json
from .model import CDRRun, ReferenceBundle
from .reference import SOURCES


def load_cdr_run(root: Path, reference: ReferenceBundle) -> CDRRun:
    artifacts={}
    def take(name):
        if name not in artifacts:
            artifacts[name]=capture(root,name)
        return artifacts[name]
    def read(name):
        value=strict_json(take(name).content,name)
        require(type(value) is dict,f'{name}: expected object')
        return value
    manifest=read('manifest.json')
    require(manifest.get('schema_version')=='1.0' and manifest.get('status')=='completed' and
            manifest.get('ir_schema_version')=='1.11','manifest: unsupported completed CDR schema')
    evidence=manifest.get('cdr_input_evidence')
    require(type(evidence) is dict and evidence.get('schema_version')=='1.0',
            'manifest: missing CDR input evidence; rerun with input snapshot support')
    expected={'inputs/project.json','inputs/bridges.json','inputs/testbench.cir',*('inputs/'+name for name in SOURCES)}
    solver=manifest.get('ngspice_solver')
    if 'ngspice_solver' in manifest:
        expected.add('inputs/solver-profile.json')
    names=evidence.get('artifacts')
    require(type(names) is dict and set(names) in (expected,expected|{'inputs/policy.json'}),'manifest: invalid input evidence inventory')
    for name,digest in names.items():
        require(take(name).sha256==digest,f'{name}: evidence hash mismatch')
    if 'ngspice_solver' in manifest:
        from amsforge.backends.ngspice.solver_evidence import validate_solver_evidence
        extra = {name: take(name).content for name in ('inputs/solver-profile.json','ngspice-runtime.cir','ngspice-solver-options.txt')}
        precision = validate_solver_evidence(solver, artifacts=extra,
            original_deck=take('inputs/testbench.cir').content, max_step_seconds=Fraction(1,10**12), save_none=True)
        require((precision.reltol,precision.abstol,precision.vntol) in ((1e-6,1e-12,1e-9),(5e-7,5e-13,5e-10)),
                'solver evidence: unsupported execution profile')
    frozen={a.name:a for a in reference.artifacts}
    for name in ('project.json',*SOURCES):
        require(take('inputs/'+name).sha256==frozen[name].sha256,f'{name}: frozen execution source hash mismatch')
    for name,field in (('project.json','project_sha256'),('bridges.json','bridges_sha256'),('testbench.cir','testbench_sha256')):
        require(take('inputs/'+name).sha256==manifest.get(field),f'manifest/{field}: input hash mismatch')
        require(take('inputs/'+name).content==frozen[name].content,f'{name}: unsupported execution configuration')
    require(take('testbench.cir').content==take('inputs/testbench.cir').content,'testbench.cir: copied deck mismatch')
    if 'inputs/policy.json' in names:
        require(take('inputs/policy.json').sha256==manifest.get('numerical_policy_sha256')==frozen['policy.json'].sha256,
                'policy: captured execution policy mismatch')
    else:
        require(manifest.get('numerical_policy_sha256') is None,'policy: execution hash has no captured input')
    for name in ('amsforge_version','openvaf','ngspice','runtime_profile','base_image'):
        value=manifest.get(name)
        require(type(value) is str and value and not value.startswith(('unavailable','unresolved','not run')),f'manifest/{name}: missing provenance')
    require(re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}',str(manifest.get('project_revision'))),'manifest: missing execution revision')
    require(re.fullmatch(r'sha256:[0-9a-f]{64}',str(manifest.get('image_digest'))),'manifest: missing image digest')
    require(re.fullmatch(r'[0-9a-f]{64}',str(manifest.get('ngspice_shared_library_sha256'))),'manifest: missing native library digest')
    storage=manifest.get('ngspice_storage_capability',{})
    require(type(storage) is dict and storage.get('capability')=='circuit-scoped-save-none-v2' and storage.get('library_sha256')==manifest['ngspice_shared_library_sha256'],
            'manifest: inconsistent storage capability')
    from .execution_evidence import validate_execution_evidence
    validate_execution_evidence(manifest)
    if 'ngspice_discontinuity_capability' in manifest:
        from amsforge.backends.ngspice.discontinuity import validate_discontinuity_evidence
        from amsforge.backends.ngspice.shared import NgspiceLibraryError
        from .model import VerificationError
        try:
            validate_discontinuity_evidence(manifest['ngspice_discontinuity_capability'],
                                           library_sha256=manifest['ngspice_shared_library_sha256'])
        except NgspiceLibraryError as exc:
            raise VerificationError(str(exc)) from exc
    for name,time in {'until_seconds':Fraction(4096,10**9),'cdr_observation_ui_seconds':Fraction(1,10**9),
        'tick_period_seconds':Fraction(1,10**15),'event_time_tolerance_seconds':Fraction(0),'max_step_seconds':Fraction(1,10**12)}.items():
        require(exact_time(manifest.get(name),name)==time,f'manifest/{name}: unsupported setting')
    require(type(manifest.get('until_tick')) is int and manifest['until_tick']==4096000000,'manifest: wrong horizon ticks')
    source_rows=manifest.get('sources')
    require(type(source_rows) is list and len(source_rows)==6,'manifest: missing six source identities')
    project=read('inputs/project.json')
    original=Path(manifest.get('project_path',''))
    sources=[]
    for logical,row in zip(project['sources'],source_rows):
        require(type(row) is dict,f'manifest: invalid source identity {logical}')
        artifact=take('inputs/'+logical)
        require(row.get('sha256')==artifact.sha256 and Path(row.get('path',''))==original.parent/logical,
                f'manifest: source identity mismatch {logical}')
        sources.append(CapturedSource(Path(row['path']),artifact.content,artifact.sha256))
    captured=ProjectInput(project['top'],tuple(sources),original,manifest['project_sha256'],take('inputs/project.json').content)
    module=parse_ir_json(take('model.ir.json').content.decode())
    locations={bridge.config_path for bridge in module.bridges}
    require(len(locations)==1 and all(isinstance(path,str) and path for path in locations),
            'model.ir.json: inconsistent bridge source locations')
    config=parse_bridge_config(take('inputs/bridges.json').content.decode(),next(iter(locations)))
    if 'ngspice_crossing_refinement' in manifest:
        from amsforge.backends.ngspice.crossing import captured_crossing_endpoints, validate_crossing_refinement
        from amsforge.backends.ngspice.shared import NgspiceLibraryError
        from .model import VerificationError
        try:
            validate_crossing_refinement(manifest['ngspice_crossing_refinement'],
                library_sha256=manifest['ngspice_shared_library_sha256'],
                endpoints=captured_crossing_endpoints(config))
        except NgspiceLibraryError as exc:
            raise VerificationError(str(exc)) from exc
    design=elaborate_project(captured)
    rebuilt=build_project_ir(design,config)
    require(render_ir_json(module)==render_ir_json(rebuilt),'model.ir.json: captured source/IR mismatch')
    require(read('bridges.json')==strict_json(render_bridge_config(replace(config,bridges=module.bridges)).encode(),'resolved bridges'),
            'bridges.json: resolved bridge mismatch')
    origins=read('origin-map.json')
    raw=strict_json(take('model.ir.json').content,'model.ir.json')
    require(origins.get('origins')==raw['origins']==manifest.get('origins'),'origin-map.json: inconsistent origins')
    aliases=[dict(qualified='.'.join((*a.instance_path,a.original_symbol)),symbol=a.symbol) for a in design.aliases]
    require(origins.get('symbols')==aliases,'origin-map.json: corrupt symbol aliases')
    require(manifest.get('analog_integral_strategy')==origins.get('analog_integral_strategy') and
            manifest.get('analog_integral_strategy') in ('zero-origin-integral-modulo-v1','constant-frequency-split-integral-modulo-v2') and
            manifest.get('generated_integrals')==origins.get('generated_integrals') and len(manifest['generated_integrals'])==1,
            'manifest: missing qualified integral strategy')
    if manifest['analog_integral_strategy']=='constant-frequency-split-integral-modulo-v2':
        from amsforge.project_commands import _artifacts, _artifact_integral_provenance
        expected_integrals=_artifact_integral_provenance(
            _artifacts(design,module,replace(config,bridges=module.bridges)))
        require(all(manifest.get(name)==value for name,value in expected_integrals.items()),
                'manifest: conditioned integral evidence differs from captured source lowering')
    known={o['id']:o for o in raw['origins']}
    integral=manifest['generated_integrals'][0]
    require(integral.get('origin_id') in known and known[integral['origin_id']]['instance_path']==['cdr_top','oscillator'],
            'manifest: incorrect integral source origin')
    observed=manifest.get('cdr_observations')
    require(type(observed) is dict and set(observed)=={'cdr-events.ndjson','cdr-vctrl.ndjson'},'manifest: invalid observation inventory')
    for name,digest in observed.items():
        require(take(name).sha256==digest,f'{name}: observation hash mismatch')
    events=records(take('cdr-events.ndjson').content,'cdr-events.ndjson')
    signal_names=dict(input_data='stimulus_bit',sliced_data='sliced_bit',recovered_clock='recovered_clock',
                      recovered_data='recovered_data',up='up',dn='dn')
    symbols={a.original_symbol:a.symbol for a in design.aliases if a.instance_path==('cdr_top',)}
    declarations={d.name:d.origin_id for d in module.declarations}
    allowed={signal:{declarations[symbols[name]]} for signal,name in signal_names.items()}
    for node in walk_nodes(module.event_processes):
        if isinstance(node,(IRBlockingAssignment,IRNonblockingAssignment)):
            for signal,name in signal_names.items():
                if node.target.symbol==symbols[name]:allowed[signal].add(node.origin_id)
    for index,row in enumerate(events):
        origin=known.get(row.get('origin_id'))
        require(origin and row.get('instance_path')==origin['instance_path'] and
                row.get('source_path')==origin['declaration_span']['path'],f'cdr-events.ndjson:{index+1}: unknown source origin')
        require(row.get('origin_id') in allowed.get(row.get('signal'),set()),
                f'cdr-events.ndjson:{index+1}: incorrect signal source origin')
    vctrl=records(take('cdr-vctrl.ndjson').content,'cdr-vctrl.ndjson')
    return CDRRun(manifest,events,vctrl,tuple(artifacts[name] for name in sorted(artifacts)))

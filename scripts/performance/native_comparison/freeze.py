# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Freeze full comparisons; identity-bound physical gates precede official runs."""
import argparse
from copy import deepcopy
import os
from pathlib import Path
import shutil
import sys
from . import contracts as c, storage as s, controls
from .capture import ROOT, validate_case

STAGES=('implementation','review','tests','release-build','installed-mixed','installed-source-cross','installed-cdr','installed-cp-pll')
EXECUTION_FIELDS={'python','native_worker','tools','images','environment','packages','dependencies','build','cache_policy'}


def verify_tools(execution):
    if set(execution)!=EXECUTION_FIELDS: raise ValueError('invalid execution fields')
    if not execution['tools']: raise ValueError('missing tool inventory')
    for tool in execution['tools'].values():
        if set(tool)!={'path','sha256'}: raise ValueError('invalid tool identity')
        path=Path(tool['path'])
        if not path.is_absolute() or path.is_symlink() or not path.is_file() or s.file_digest(path)!=tool['sha256']:
            raise ValueError('tool identity changed')
    if set(execution['images'])!=set(c.LAUNCHERS) or any(not x.startswith('sha256:') or not s.valid_sha(x[7:]) for x in execution['images'].values()):
        raise ValueError('immutable launcher image identities required')
    if type(execution['environment']) is not dict or any(type(k) is not str or type(v) is not str for k,v in execution['environment'].items()):
        raise ValueError('invalid execution environment')
    if execution['environment'].get('OMP_NUM_THREADS')!='1': raise ValueError('thread policy changed')
    if type(execution['cache_policy']) is not str or not execution['cache_policy']: raise ValueError('cache policy required')
    for package in execution['packages']:
        if set(package)!={'root','inventory'}: raise ValueError('invalid package inventory')
        s.verify_inventory(Path(package['root']),package['inventory'])


def verify_execution(execution):
    verify_tools(execution)
    required={'python','native_worker','openvaf','ngspice','zlib','extension'}
    if set(execution['tools'])!=required: raise ValueError('complete tool closure roots required')
    for name in ('python','native_worker'):
        if execution[name]!=execution['tools'][name]['path']: raise ValueError('selected tool path mismatch')
    if str(Path(sys.executable).resolve())!=execution['python']: raise ValueError('freeze/run Python differs from selected executable')
    if controls.dependencies()!=execution['dependencies']: raise ValueError('dependency inventory changed')
    selected=shutil.which('openvaf',path=execution['environment'].get('PATH'))
    if selected is None or str(Path(selected).resolve())!=execution['tools']['openvaf']['path']: raise ValueError('compiler PATH differs from frozen compiler')
    from amsforge.runtime.rust_core.native_worker import snapshot
    from amsforge.prepared_mixed.identity import build_identity
    native=snapshot(Path(execution['native_worker']))
    build=execution['build']
    if set(build)!={'source','release','native_engine','native_build','prepared','hybrid_engine','closure'}:
        raise ValueError('incomplete build/closure evidence')
    if not s.valid_sha(build['source']) or not s.valid_sha(build['release']): raise ValueError('invalid source/release identity')
    if native.engine!=build['native_engine'] or native.build!=build['native_build']: raise ValueError('native build identity changed')
    if build['prepared']!={kind:build_identity(kind) for kind in ('python','rust-hybrid')}: raise ValueError('prepared worker identity changed')
    verify_hybrid(execution)
    verify_python_zlib(execution)
    if not build['closure']: raise ValueError('transitive library/child execution evidence required')
    for evidence in build['closure']:
        if set(evidence)!={'root','inventory'}: raise ValueError('invalid closure evidence')
        s.verify_inventory(Path(evidence['root']),evidence['inventory'])
    import amsforge
    package=Path(amsforge.__file__).resolve().parent
    if not any(Path(p['root']).resolve()==package for p in execution['packages']): raise ValueError('loaded product package is not bound')


def verify_hybrid(execution):
    from amsforge.runtime.rust_core.provenance import runtime_identity
    from amsforge.runtime.rust_core.loader import load_runtime
    actual=runtime_identity(); binary=Path(load_runtime().__file__).resolve()
    tool=execution['tools']['extension']
    if actual!=execution['build']['hybrid_engine'] or actual['extension_sha256']!=tool['sha256'] or str(binary)!=tool['path']:
        raise ValueError('loaded hybrid extension differs from frozen tool')


def verify_python_zlib(execution):
    import zlib
    zlib.compress(b'identity')
    paths={str(Path(line.split()[-1]).resolve()) for line in Path('/proc/self/maps').read_text().splitlines()
           if len(line.split())>=6 and Path(line.split()[-1]).name.startswith('libz.so')}
    expected=execution['tools']['zlib']
    if paths!={expected['path']} or s.file_digest(Path(expected['path']))!=expected['sha256']:
        raise ValueError('loaded Python zlib differs from frozen tool')


def verify_environment(execution):
    # Podman adds this informational marker to the container process; commands
    # receive the complete frozen environment explicitly through runner.execute.
    ambient=dict(os.environ)
    if ambient.get('container')=='podman': ambient.pop('container')
    if {**ambient,**execution['environment']}!=execution['environment']:
        raise ValueError('ambient execution environment changed')
    verify_execution(execution)


def validate_capture(value):
    c.validate('capture',value)
    definitions=c.case_definitions()
    if len(value['cases'])!=16: raise ValueError('complete sixteen-case capture required')
    for definition,case in zip(definitions,value['cases']):
        if any(case.get(k)!=v for k,v in definition.items()): raise ValueError('capture case order changed')
        validate_case(case)
        for name,sha in case['fixture_inventory'].items():
            if s.file_digest(ROOT/name)!=sha: raise ValueError('fixture identity changed')
    if set(value['controls'])!={'shipping-before','shipping-after'}: raise ValueError('shipping controls required')
    for control in value['controls'].values(): controls.verify(control)
    if value['dependencies']!=controls.dependencies(): raise ValueError('capture dependencies changed')


CHECKS={
    'implementation':{'interfaces-complete'},
    'review':{'whole-branch-review'},
    'tests':{'focused','regression'},
    'release-build':{'release-identity','dependency-closure'},
    'installed-mixed':{'worker','cli','recording','cleanup'},
    'installed-source-cross':{'worker','cli','saved-replay','recording','child-execution'},
    'installed-cdr':{'worker','cli','nominal-repeat','refinement','reference-families'},
    'installed-cp-pll':{'worker','cli','nominal-repeat','refinement','reference-correlation'},
}


def validate_prerequisites(prerequisites, execution, *, official, capture=None):
    if set(prerequisites)!={'stages'} or type(prerequisites['stages']) is not list: raise ValueError('invalid prerequisites')
    if not official: return
    stages=prerequisites['stages']
    if len(stages)!=len(STAGES) or {r.get('stage') for r in stages}!=set(STAGES): raise ValueError('missing official prerequisite stages')
    if execution.get('build',{}).get('native_build',{}).get('profile')!='release': raise ValueError('official prerequisite release build missing')
    if capture is None: raise ValueError('official prerequisite capture binding missing')
    capture_hash=s.digest(capture['cases'])
    for stage in stages:
        if (set(stage)!={'stage','status','build','images','evidence'} or stage['status']!='passed'
                or stage['build']!=execution['build'] or stage['images']!=execution['images'] or not stage['evidence']):
            raise ValueError('prerequisite is missing or belongs to different release identities')
        name=stage['stage']; installed=name.startswith('installed-'); observed=set()
        family={'installed-mixed':'rc','installed-source-cross':'source-cross','installed-cdr':'cdr','installed-cp-pll':'cp-pll'}.get(name)
        required_cases=[d['id'] for d in c.case_definitions() if family is None or d['family']==family]
        for item in stage['evidence']:
            if set(item)!={'root','inventory'} or 'qualification.json' not in item['inventory']: raise ValueError('prerequisite qualification receipt missing')
            s.verify_inventory(Path(item['root']),item['inventory'])
            receipt=s.read_json(Path(item['root'])/'qualification.json')
            fields={'format','schema_version','kind','stage','status','mode','launcher','build','image','capture_sha256','case_ids','checks'}
            if (set(receipt)!=fields or receipt['format']!=c.FORMAT or receipt['schema_version']!=c.VERSION
                    or receipt['kind']!='qualification' or receipt['stage']!=name or receipt['status']!='passed'
                    or receipt['mode']!='qualification' or receipt['build']!=execution['build'] or receipt['capture_sha256']!=capture_hash
                    or receipt['case_ids']!=required_cases or type(receipt['checks']) is not dict
                    or set(receipt['checks'])!=CHECKS[name] or any(v!='passed' for v in receipt['checks'].values())):
                raise ValueError('prerequisite qualification receipt failed or mismatched')
            launcher=receipt['launcher']
            if installed:
                if launcher not in c.LAUNCHERS or receipt['image']!=execution['images'][launcher]: raise ValueError('prerequisite observed image mismatch')
            elif launcher is not None or receipt['image'] is not None: raise ValueError('noninstalled prerequisite has an image')
            if launcher in observed: raise ValueError('duplicate prerequisite launcher evidence')
            observed.add(launcher)
        if observed!=(set(c.LAUNCHERS) if installed else {None}): raise ValueError('prerequisite launcher coverage incomplete')


def _validate(value):
    c.validate('frozen',value)
    if value['mode'] not in ('development','official'): raise ValueError('unknown comparison mode')
    if value['manifest_sha256']!=s.digest({k:v for k,v in value.items() if k!='manifest_sha256'}): raise ValueError('frozen digest mismatch')
    if value['policy']!=c.POLICY or value['schedule']!=c.schedule(): raise ValueError('frozen policy or schedule mismatch')
    validate_capture(value['capture'])
    verify_execution(value['execution'])
    for item in value['inventories']: s.verify_inventory(Path(item['root']),item['inventory'])
    verify_code(value)
    validate_prerequisites(value['prerequisites'],value['execution'],official=value['mode']=='official',capture=value['capture'])
    return value


def load(path: Path) -> dict:
    return _validate(s.read_json(path))


def freeze(capture: Path, execution: Path, prerequisites: Path, output: Path, *, mode: str) -> Path:
    captured=s.read_json(capture); environment=s.read_json(execution); gates=s.read_json(prerequisites)
    validate_capture(captured); verify_execution(environment)
    inventories=[]
    for case in captured['cases']:
        item=dict(root=case['inputs'],inventory=case['inventory'])
        if item not in inventories: inventories.append(item)
    # Bind harness and independent oracle sources as well as each scientific fixture.
    code=code_inventory(ROOT)
    # Files-only inventory is explicit, as the repository also contains caches/builds.
    for name,sha in code.items():
        if s.file_digest(ROOT/name)!=sha: raise ValueError('code changed while freezing')
    environment=deepcopy(environment)
    environment['build']=dict(environment['build'])
    code_dir=Path(output).absolute().parent/(Path(output).name+'.code')
    # The source inventory is stored as a dedicated artifact, never copied into the product tree.
    code_dir.mkdir(parents=True)
    s.write_new(code_dir/'sources.json',dict(root=str(ROOT),files=code))
    inventories.append(dict(root=str(code_dir),inventory=s.inventory(code_dir)))
    value=c.record('frozen',mode=mode,capture=captured,policy=deepcopy(c.POLICY),execution=environment,
                   prerequisites=gates,schedule=c.schedule(),inventories=inventories,manifest_sha256='')
    value['manifest_sha256']=s.digest({k:v for k,v in value.items() if k!='manifest_sha256'})
    _validate(value)
    s.write_new(Path(output),value)
    return Path(output)


def code_inventory(root):
    result={}
    for base in (root/'scripts',root/'src',root/'tests'):
        for path in base.rglob('*'):
            if '__pycache__' in path.parts or path.suffix not in ('.py','.json','.lark'): continue
            if path.is_symlink(): raise ValueError('redirected source file')
            if path.is_file(): result[path.relative_to(root).as_posix()]=s.file_digest(path)
    return result


def verify_code(value):
    for item in value['inventories']:
        root=Path(item['root'])
        if (root/'sources.json').is_file():
            code=s.read_json(root/'sources.json')
            if code_inventory(Path(code['root']))!=code['files']: raise ValueError('source inventory changed')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('capture','execution','prerequisites','output'): p.add_argument('--'+name,required=True,type=Path)
    p.add_argument('--mode',required=True,choices=('development','official')); a=p.parse_args(argv)
    try: freeze(a.capture,a.execution,a.prerequisites,a.output,mode=a.mode); return 0
    except (OSError,ValueError) as exc: print(str(exc)); return 2


if __name__=='__main__': raise SystemExit(main())

# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Execute only installed wheel code against a separately verified native runtime."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

artifacts=Path('/artifacts')
wheel=next((artifacts/'wheels').glob('*.whl'))
subprocess.run([sys.executable,'-m','pip','install','--no-deps','--no-index','--target','/tmp/m81-installed',str(wheel)],check=True)
os.environ['PYTHONPATH']='/tmp/m81-installed'
sys.path.insert(0,'/tmp/m81-installed')
import amsforge
from amsforge.backends.ngspice.inspection_evidence import parse_inspection_report

package=Path(amsforge.__file__).resolve()
assert str(package).startswith('/tmp/m81-installed/amsforge/')
root=Path('/opt/amsforge')
verify=subprocess.run([sys.executable,str(root/'toolchain.py'),'verify-record','--root',str(root),'--lock',str(root/'toolchain.lock.json'),'--record',str(root/'toolchain-record.json')],capture_output=True)
(artifacts/'toolchain.stdout').write_bytes(verify.stdout); (artifacts/'toolchain.stderr').write_bytes(verify.stderr)
assert verify.returncode==0,verify.stderr
library=root/'tools/ngspice-storage/lib/libngspice.so'
original=hashlib.sha256(library.read_bytes()).hexdigest()
exit_codes={}

def inspect(name,selected):
    result=subprocess.run([sys.executable,'-m','amsforge','backend','inspect','ngspice','--library',str(selected),'--output-dir',str(artifacts/name),'--format','json'],cwd='/tmp',capture_output=True,timeout=150)
    (artifacts/(name+'.stdout')).write_bytes(result.stdout); (artifacts/(name+'.stderr')).write_bytes(result.stderr)
    exit_codes[name]=result.returncode
    return parse_inspection_report((artifacts/name/'report.json').read_bytes())

first=inspect('first',library); second=inspect('second',library)
assert first.status==second.status=='pass'
assert (artifacts/'first/report.json').read_bytes()==(artifacts/'second/report.json').read_bytes()
private=Path('/tmp/m81-private')
for relative in ('tools/ngspice-storage','tools/openvaf','toolchain'):
    shutil.copytree(root/relative,private/relative,symlinks=True)
for name in ('toolchain-record.json','toolchain.lock.json'): shutil.copyfile(root/name,private/name)
selected=private/'tools/ngspice-storage/lib/libngspice.so'
model=selected.parent/'ngspice/digital.cm'; pristine=model.read_bytes(); model.write_bytes(b'deliberately corrupted model')
corrupt=inspect('corrupt-model',selected)
assert corrupt.status=='fail' and next(c for c in corrupt.checks if c.id=='models').status=='fail'
model.write_bytes(pristine)
sidecar=Path(str(selected.resolve())+'.storage.json'); sidecar.write_text('{}')
corrupt=inspect('corrupt-sidecar',selected)
assert corrupt.status=='fail' and next(c for c in corrupt.checks if c.id=='patch-storage').status=='fail'
assert hashlib.sha256(library.read_bytes()).hexdigest()==original
assert exit_codes==dict(first=0,second=0,**{'corrupt-model':1,'corrupt-sidecar':1})
metadata=dict(schema_version='1.0',status='pass',exit_codes=exit_codes,
    wheel_sha256=hashlib.sha256(wheel.read_bytes()).hexdigest(),
    package=dict(path=str(package),sha256=hashlib.sha256(package.read_bytes()).hexdigest(),
                 policy=(package.parent/'backends/ngspice/inspection_policy.json').is_file(),
                 fixture=(package.parent/'backends/ngspice/inspection_fixtures/gain.vams').is_file()))
(artifacts/'gate.json').write_text(json.dumps(metadata,sort_keys=True)+'\n')
# Retained evidence must also be readable by host-side independent reviewers.
for path in artifacts.rglob('*'):
    if not path.is_symlink(): path.chmod(0o755 if path.is_dir() else 0o644)

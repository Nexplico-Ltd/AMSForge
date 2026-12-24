# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Verifier code identity, independent of caller working directory."""
import hashlib
import os
from pathlib import Path
import platform
import re
import subprocess

from amsforge import __version__
from .jsonio import require


def verifier_identity() -> dict:
    directory=Path(__file__).resolve().parent
    revision=os.environ.get('AMSFORGE_REVISION')
    if 'AMSFORGE_REVISION' not in os.environ:
        result=subprocess.run(['git','-C',str(directory),'rev-parse','--show-toplevel'],capture_output=True,text=True)
        require(result.returncode==0,'verifier revision unavailable; set AMSFORGE_REVISION to installed source revision')
        root=Path(result.stdout.strip())
        require(directory.is_relative_to(root/'src/amsforge'),'verifier revision cannot come from unrelated repository')
        result=subprocess.run(['git','-C',str(root),'rev-parse','HEAD'],capture_output=True,text=True)
        require(result.returncode==0,'verifier revision unavailable')
        revision=result.stdout.strip()
    require(isinstance(revision,str) and re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}',revision), 'invalid verifier revision')
    modules={path.name:hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(directory.glob('*.py'))}
    backend=directory.parent/'backends/ngspice'
    modules.update({'backends/ngspice/'+name:hashlib.sha256((backend/name).read_bytes()).hexdigest()
                    for name in ('solver_profile.py','runtime_deck.py','solver_evidence.py','discontinuity.py','storage.py','crossing.py','source_cross.py','cosim_config.py','integral.py','model.py','render.py','lower.py')})
    for subdirectory in ('frontend','ir','runtime','bridges'):
        for path in sorted((directory.parent/subdirectory).glob('*.py')):
            modules[subdirectory+'/'+path.name]=hashlib.sha256(path.read_bytes()).hexdigest()
    for name in ('project.py','elaboration.py','project_commands.py'):
        modules[name]=hashlib.sha256((directory.parent/name).read_bytes()).hexdigest()
    return dict(algorithm='cdr-correlation-v1',revision=revision,amsforge_version=__version__,python_version=platform.python_version(),
                modules=modules)

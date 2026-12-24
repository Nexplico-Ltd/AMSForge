#!/usr/bin/env python3
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Install exact direct dependencies from the locked authenticated snapshot."""
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from toolchain import load_lock

lock = load_lock(Path(__file__).resolve().parent.parent / 'toolchain.lock.json', architecture='amd64')
group = sys.argv[1]
packages = lock['packages'][group]
subprocess.run(['apt-get', 'install', '--yes', '--no-install-recommends',
                *[f'{name}={version}' for name, version in packages.items()]],
               env={**os.environ, 'DEBIAN_FRONTEND': 'noninteractive'}, check=True)
subprocess.run(['python3', '-c', 'import platform; assert platform.python_version() == "3.12.3"'], check=True)

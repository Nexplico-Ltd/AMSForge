# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Child process fixture for supervisor lifetime tests."""

import os
from pathlib import Path
import signal
import subprocess
import sys
import time


mode, fd, marker = sys.argv[1], int(sys.argv[2]), Path(sys.argv[3])
os.fstat(fd)
marker.write_text(str(os.getpid()))
if mode == 'normal':
    print('finished', flush=True)
    time.sleep(.05)
elif mode == 'accounting':
    while not marker.with_suffix('.release').exists():
        time.sleep(.001)
    print('finished', flush=True)
elif mode == 'sleep':
    while True:
        time.sleep(1)
elif mode in ('descendant', 'resistant-descendant'):
    code = ('import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); '
            'time.sleep(60)' if mode == 'resistant-descendant' else 'import time; time.sleep(60)')
    child = subprocess.Popen([sys.executable, '-c', code], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
    marker.with_suffix('.descendant').write_text(str(child.pid))
    if mode == 'descendant':
        while not marker.with_suffix('.release').exists():
            time.sleep(.001)
    else:
        time.sleep(.05)
    if mode == 'resistant-descendant':
        while True:
            time.sleep(1)
elif mode == 'exit-at-deadline':
    time.sleep(.06)
else:
    raise ValueError(mode)

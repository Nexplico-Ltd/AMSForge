# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""A process fixture whose detached descendant ignores graceful termination."""
from pathlib import Path
import subprocess
import sys
import time

if __name__ == '__main__':
    child = subprocess.Popen([sys.executable, '-c',
        'import signal,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); time.sleep(30)'], start_new_session=True)
    Path(sys.argv[1]).write_text(str(child.pid))
    time.sleep(30)

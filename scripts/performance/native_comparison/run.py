# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Execute an exclusive, nonresumable launcher slice of a frozen schedule."""
import argparse
import fcntl
import os
from pathlib import Path
from . import contracts as c, storage as s, freeze
from .trial import run_trial

STOP_STATUSES={'cancelled','supervision_failure','identity_failure','interrupted'}


def _append(stream,row):
    stream.write(s.canonical(row)+b'\n'); stream.flush(); os.fsync(stream.fileno())


def run(frozen: Path, artifacts: Path, *, launcher: str) -> int:
    value=freeze.load(frozen)
    if launcher not in c.LAUNCHERS: raise ValueError('unsupported launcher')
    root=Path(artifacts).absolute()
    if root.is_symlink(): raise ValueError('redirected experiment root')
    root.mkdir(parents=True,exist_ok=True)
    fd=os.open(root/'launcher.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'a') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc: raise ValueError('another launcher is active') from exc
        identity=dict(frozen_sha256=value['manifest_sha256'],mode=value['mode'])
        if (root/'experiment.json').exists():
            if s.read_json(root/'experiment.json')!=identity: raise ValueError('experiment identity differs')
        else: s.write_new(root/'experiment.json',identity)
        if (root/'protocol-deviation.json').exists(): raise ValueError('invalid protocol')
        if value['mode']=='official' and os.environ.get('AMSFORGE_COMPARISON_IMAGE_ID')!=value['execution']['images'][launcher]:
            raise ValueError('official execution requires the frozen image context')
        output=root/launcher; output.mkdir()
        s.sync_directory(root)
        s.write_new(output/'run.json',dict(**identity,launcher=launcher))
        failures=False
        with (output/'journal.ndjson').open('xb') as journal:
            s.sync_directory(output)
            for key in (r for r in value['schedule'] if r['launcher']==launcher):
                if (root/'protocol-deviation.json').exists():
                    s.write_new(output/'stop.json',c.record('stop',trial_id=key['trial_id'],reason='invalid-protocol')); return 2
                _append(journal,c.record('start',trial_id=key['trial_id'],frozen_sha256=value['manifest_sha256']))
                try:
                    row=run_trial(key,value,output/key['trial_id'])
                    _append(journal,c.record('finish',trial_id=key['trial_id'],record_sha256=s.file_digest(output/key['trial_id']/'trial.json')))
                except (Exception,KeyboardInterrupt) as exc:
                    s.write_new(output/'stop.json',c.record('stop',trial_id=key['trial_id'],reason=type(exc).__name__+': '+str(exc)))
                    return 1
                if row['status']!='success': failures=True
                if row['status'] in STOP_STATUSES:
                    s.write_new(output/'stop.json',c.record('stop',trial_id=key['trial_id'],reason=row['status'])); return 1
        return 1 if failures else 0


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--frozen',required=True,type=Path); p.add_argument('--artifacts',required=True,type=Path)
    p.add_argument('--launcher',required=True,choices=c.LAUNCHERS); a=p.parse_args(argv)
    try: return run(a.frozen,a.artifacts,launcher=a.launcher)
    except (OSError,ValueError) as exc: print(str(exc)); return 2


if __name__=='__main__': raise SystemExit(main())

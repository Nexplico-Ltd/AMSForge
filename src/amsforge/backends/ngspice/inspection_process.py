# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Supervise untrusted native probe lifetimes and bounded evidence streams."""
import math
import os
from pathlib import Path
import selectors
import re
import signal
import subprocess
import sys
import time
from .inspection_evidence import (ProbeOutcome, canonical, digest, fields,
    load_inspection_policy, read_json, relative_file, text_value)


def _command(probe_id, library, work):
    return [sys.executable,'-m','amsforge.backends.ngspice.inspection_worker',
            '--probe',probe_id,'--library',str(library),'--work',str(work)]


def validate_result(raw: bytes, probe_id: str):
    value=read_json(raw)
    fields(value, ('probe_id','status','code','samples','events','apis','inputs'))
    if value['probe_id'] != probe_id or value['status'] not in ('pass','fail','unavailable'):
        raise ValueError('invalid child status')
    text_value(value['code'])
    limits=load_inspection_policy()['limits']
    for key in ('samples','events','apis','inputs'):
        if type(value[key]) is not list or len(value[key]) > limits['observations']:
            raise ValueError('invalid observation count')
    def number(v):
        try:
            if type(v) not in (int,float) or not math.isfinite(v): raise ValueError('nonfinite observation')
        except OverflowError as exc: raise ValueError('observation exceeds binary64') from exc
    for row in value['samples']:
        fields(row,('circuit','time','values')); text_value(row['circuit']); number(row['time'])
        if type(row['values']) is not dict: raise ValueError('invalid sample')
        for name,v in row['values'].items(): text_value(name); number(v)
    for row in value['events']:
        fields(row,('circuit','time','value')); text_value(row['circuit']); number(row['time']); text_value(row['value'])
    for row in value['apis']:
        fields(row,('name','present')); text_value(row['name'])
        if type(row['present']) is not bool: raise ValueError('invalid API availability')
    if len({row['name'] for row in value['apis']}) != len(value['apis']): raise ValueError('duplicate API')
    for row in value['inputs']:
        fields(row,('path','sha256')); text_value(row['path']); digest(row['sha256'])
    from .inspection_observations import validate_observations
    validate_observations(value)
    return value


def run_inspection_probe(probe_id: str, library: Path, work: Path, *, timeout_seconds: float, deadline: float) -> ProbeOutcome:
    if type(timeout_seconds) not in (int,float) or not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise ValueError('invalid probe timeout')
    work=Path(work); work.mkdir(parents=True,exist_ok=False)
    stop=min(deadline,time.monotonic()+timeout_seconds)
    code='probe-completed'
    buffers={'stdout':bytearray(),'stderr':bytearray()}
    limits=load_inspection_policy()['limits']
    result=work/'result.json'
    process=None
    try:
        if time.monotonic() >= stop:
            code='inspection-deadline'
        else:
            env=dict(os.environ, OMP_NUM_THREADS='1', PYTHONDONTWRITEBYTECODE='1')
            process=subprocess.Popen(_command(probe_id,library,work),stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                     env=env,start_new_session=True)
            with selectors.DefaultSelector() as selector:
                for name,pipe in [('stdout',process.stdout),('stderr',process.stderr)]:
                    os.set_blocking(pipe.fileno(),False); selector.register(pipe,selectors.EVENT_READ,name)
                while selector.get_map() or process.poll() is None:
                    if time.monotonic() >= stop: code='probe-timeout'; break
                    if result.exists() and result.stat().st_size > limits['result_bytes']:
                        code='probe-output-limit'; break
                    for key,_ in selector.select(min(.025,max(0,stop-time.monotonic()))):
                        chunk=os.read(key.fileobj.fileno(),65536)
                        if not chunk: selector.unregister(key.fileobj); continue
                        buf=buffers[key.data]; remaining=limits['log_bytes']-len(buf)
                        buf.extend(chunk[:remaining])
                        if len(chunk)>remaining: code='probe-output-limit'; break
                    if code!='probe-completed': break
                if code=='probe-completed' and process.wait() != 0: code='probe-crashed'
    except OSError:
        code='probe-launch-failed'
    finally:
        if process is not None:
            # Kill descendants even when the direct child already exited.
            try: os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError: pass
            process.wait()
            process.stdout.close(); process.stderr.close()
    for name,buf in buffers.items():
        raw=bytes(buf).decode('utf-8',errors='replace').replace(str(work),'<probe>')
        raw=re.sub(r'(Finished building .+ in )[0-9.]+s',r'\1<duration>',raw)
        encoded=raw.encode()
        if len(encoded)>limits['log_bytes']:
            code='probe-output-limit'
            raw=encoded[:limits['log_bytes']].decode('utf-8',errors='ignore')
        (work/(name+'.log')).write_text(raw)
    value=None
    if code=='probe-completed':
        try:
            if result.stat().st_size > limits['result_bytes']: code='probe-output-limit'
            else: value=validate_result(result.read_bytes(),probe_id)
        except (OSError,ValueError,TypeError): code='probe-invalid-result'
    if value is None:
        status='not-run' if code=='inspection-deadline' else 'fail'
        value=dict(probe_id=probe_id,status='fail',code=code,samples=[],events=[],apis=[],inputs=[])
        result.write_bytes(canonical(value))
    else:
        status=value['status']; code=value['code']; result.write_bytes(canonical(value))
    files=[]
    for path in sorted(work.rglob('*')):
        if path.is_symlink() or not path.is_file(): continue
        name=path.relative_to(work).as_posix(); relative_file(name)
        if path.stat().st_size > limits['result_bytes']: continue
        files.append(name)
    return ProbeOutcome(probe_id,status,code,tuple(files))

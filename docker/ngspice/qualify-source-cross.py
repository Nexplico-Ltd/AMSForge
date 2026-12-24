#!/usr/bin/env python3
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Build-only physical qualification; failure prevents capability promotion."""
import ctypes as C
import hashlib
import json
from pathlib import Path
import sys


class Value(C.Structure):
    _fields_=[('name',C.c_char_p),('real',C.c_double),('imag',C.c_double),('scale',C.c_bool),('complex',C.c_bool)]


class Values(C.Structure):
    _fields_=[('count',C.c_int),('index',C.c_int),('values',C.POINTER(C.POINTER(Value)))]


def qualify(library):
    lib=C.CDLL(str(library)); rows=[]; messages=[]
    char=C.CFUNCTYPE(C.c_int,C.c_char_p,C.c_int,C.c_void_p)
    exitfn=C.CFUNCTYPE(C.c_int,C.c_int,C.c_bool,C.c_bool,C.c_int,C.c_void_p)
    data=C.CFUNCTYPE(C.c_int,C.POINTER(Values),C.c_int,C.c_int,C.c_void_p)
    initdata=C.CFUNCTYPE(C.c_int,C.c_void_p,C.c_int,C.c_void_p)
    bg=C.CFUNCTYPE(C.c_int,C.c_bool,C.c_int,C.c_void_p)
    def receive(ptr,count,*args):
        row={ptr.contents.values[i].contents.name.decode():ptr.contents.values[i].contents.real for i in range(count)}
        rows.append(row);return 0
    callbacks=(char(lambda s,*a:messages.append(s.decode()) or 0),char(lambda *a:0),exitfn(lambda *a:0),data(receive),initdata(lambda *a:0),bg(lambda *a:0))
    lib.ngSpice_Init.argtypes=[char,char,exitfn,data,initdata,bg,C.c_void_p]
    assert lib.ngSpice_Init(*callbacks,None)==0
    lib.ngSpice_Command.argtypes=[C.c_char_p];lib.ngSpice_Command.restype=C.c_int
    lib.ngSpice_Circ.argtypes=[C.POINTER(C.c_char_p)];lib.ngSpice_Circ.restype=C.c_int
    for name in ('ngSpice_AddSourceCrossing','ngSpice_AddCrossing'):
        f=getattr(lib,name);f.argtypes=[C.c_char_p,C.c_double,C.c_int,C.c_double];f.restype=C.c_bool
    for name in ('ngSpice_ClearSourceCrossings','ngSpice_ClearCrossings'):
        f=getattr(lib,name);f.argtypes=[];f.restype=C.c_bool
    def command(s):
        assert lib.ngSpice_Command(s.encode())==0,(s,messages[-10:])
    def load(source):
        rows.clear();command('destroy all');command('delete all')
        cards=['Source crossing qualification',source,'Rload clk 0 1k','.tran 1p 900p 0 1p','.end']
        array=(C.c_char_p*(len(cards)+1))(*(s.encode() for s in cards),None)
        assert lib.ngSpice_Circ(array)==0
        command('stop when time = 0');command('run')
        assert rows and rows[-1]['time']==0, messages[-10:]
    load('Vclock clk 0 SIN(0 1 1g 0 0 -90)')
    assert lib.ngSpice_AddSourceCrossing(b'clk',0.,0,1e-16)
    assert lib.ngSpice_ClearCrossings() # Must preserve source history.
    command('delete all');command('stop when v(clk) > 0');command('resume')
    t1=rows[-1]['time'];assert abs(t1-2.5e-10)<=1e-15,(t1,messages[-10:])
    command('delete all');command('stop when v(clk) < 0');command('resume')
    t2=rows[-1]['time'];assert abs(t2-7.5e-10)<=1e-15,t2
    smooth={'roots':[t1,t2],'samples':len(rows)}
    load('Vclock clk 0 PWL(0 0 100p 0 200p 1 300p 0 400p 0 500p 1 600p 0 700p 0 800p -1 900p -1)')
    assert lib.ngSpice_AddSourceCrossing(b'clk',0.,0,1e-16)
    command('delete all');command('stop when time = 7e-10');command('resume')
    assert rows[-1]['time']>=7e-10-1e-20
    command('delete all');command('stop when v(clk) < 0');command('resume')
    t=rows[-1]['time'];assert abs(t-7e-10)<=1e-15,t
    plateau={'departure':t,'last':rows[-1]['clk'],'samples':len(rows)}
    assert lib.ngSpice_ClearSourceCrossings()
    for _ in range(63):assert lib.ngSpice_AddSourceCrossing(b'clk',0.,0,1e-16)
    assert lib.ngSpice_AddCrossing(b'clk',0.,1,1e-16)
    assert not lib.ngSpice_AddSourceCrossing(b'clk',0.,0,1e-16)
    assert lib.ngSpice_ClearCrossings()
    assert lib.ngSpice_AddSourceCrossing(b'clk',0.,0,1e-16)
    assert not lib.ngSpice_AddSourceCrossing(b'clk',0.,0,1e-16)
    assert lib.ngSpice_ClearSourceCrossings()
    for _ in range(64):assert lib.ngSpice_AddSourceCrossing(b'clk',0.,0,1e-16)
    assert not lib.ngSpice_AddSourceCrossing(b'missing',0.,0,1e-16)
    capacity={'joint_limit':64,'separate_clear':True}
    return {k:hashlib.sha256(json.dumps(v,sort_keys=True).encode()).hexdigest() for k,v in [('smooth',smooth),('zero_plateau',plateau),('capacity',capacity)]}


if __name__=='__main__':
    library=Path(sys.argv[1]).resolve(strict=True);lock=json.loads(Path(sys.argv[2]).read_text())
    probes=qualify(library);probes['qualification_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    block={k:lock[k] for k in ('schema_version','upstream_revision','source_archive_sha256','configure_args','source_cross_patch_sha256')}
    block.update(capability='source-cross-events-v1',storage_patch_sha256=lock['patch_sha256'],discontinuity_patch_sha256=lock['discontinuity_patch_sha256'],crossing_patch_sha256=lock['crossing_patch_sha256'],lifecycle='persistent-accepted-strict-side-v1',library_sha256=hashlib.sha256(library.read_bytes()).hexdigest(),physical_probes=probes)
    Path(str(library)+'.source-cross.json').write_text(json.dumps(block,sort_keys=True,indent=2)+'\n')
    print('Qualified source-cross-events-v1: '+block['library_sha256'])

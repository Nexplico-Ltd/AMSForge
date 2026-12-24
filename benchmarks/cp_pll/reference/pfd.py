# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Independent rising-edge/reset priority model; times are integer femtoseconds."""
import heapq


def pfd_reference(edges: tuple[tuple[int,str],...]) -> tuple[tuple[int,str,int],...]:
    queue=[];sequence=0
    def push(tick,priority,kind,value=None):
        nonlocal sequence
        heapq.heappush(queue,(tick,priority,sequence,kind,value));sequence+=1
    for tick,name in edges:
        if type(tick) is not int or tick<0 or name not in ('ref','fb'):
            raise ValueError('invalid PFD edge')
        push(tick,0,name)
    raw={'up':0,'dn':0};pending=False;output=[]
    while queue:
        tick,_,_,kind,value=heapq.heappop(queue)
        if kind in ('up','dn'):
            output.append((tick,kind,value));continue
        before=raw.copy()
        if kind=='reset':raw={'up':0,'dn':0};pending=False
        else:raw['up' if kind=='ref' else 'dn']=1
        for name in ('up','dn'):
            if raw[name]!=before[name]:push(tick+80000,2,name,raw[name])
        if raw['up'] and raw['dn'] and not pending:
            pending=True;push(tick+300000,1,'reset')
    return tuple(output)

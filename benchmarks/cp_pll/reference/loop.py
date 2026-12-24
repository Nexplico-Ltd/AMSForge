# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Independent nodal RK4 and event reference; never imports compiler/runtime code.

Icp + v/rout - (v-w)/R - C2*dv/dt = 0,
(v-w)/R - C1*dw/dt = 0. The retained negative LPF contribution
polarity is intentional. All scheduled times use integer quarter-femtoseconds.
"""
from dataclasses import dataclass
from decimal import Decimal,localcontext,ROUND_CEILING
from fractions import Fraction
import heapq
import math

UNITS=4*10**15


@dataclass(frozen=True,slots=True)
class Edge:
    quarter_fs: int
    signal: str
    value: int


@dataclass(frozen=True,slots=True)
class Voltage:
    quarter_fs: int
    control: float
    auxiliary: float


@dataclass(frozen=True)
class ReferenceRun:
    horizon_seconds: Fraction
    step_seconds: Fraction
    continuous_vco: bool
    edges: tuple[Edge,...]
    voltages: tuple[Voltage,...]


def nodal_derivative(v,w,pump):
    return (pump+v/1e8-(v-w)/25000)/5e-12,(v-w)/25000/250e-12


def frequency(v):
    return 1e10+5e7*(max(0.,min(1.8,v))-.9)


def rk4_step(state,dt,pump,continuous):
    v,w,phase=state
    a,b=nodal_derivative(v,w,pump)
    v2,w2=v+dt*a/2,w+dt*b/2
    c,d=nodal_derivative(v2,w2,pump)
    v3,w3=v+dt*c/2,w+dt*d/2
    e,f=nodal_derivative(v3,w3,pump)
    v4,w4=v+dt*e,w+dt*f
    g,h=nodal_derivative(v4,w4,pump)
    if continuous:
        phase+=dt/6*(frequency(v)+2*frequency(v2)+2*frequency(v3)+frequency(v4))
    result=(v+dt/6*(a+2*c+2*e+g),w+dt/6*(b+2*d+2*f+h),phase)
    if not all(math.isfinite(x) for x in result):raise ValueError('nonfinite reference state')
    return result


def _units(seconds):
    value=seconds*UNITS
    if value.denominator!=1 or value<=0:raise ValueError('positive quarter-femtosecond aligned time required')
    return value.numerator


def simulate_reference(*,horizon_seconds: Fraction,step_seconds: Fraction,continuous_vco: bool) -> ReferenceRun:
    horizon,step=_units(horizon_seconds),_units(step_seconds)
    if type(continuous_vco) is not bool:raise ValueError('continuous_vco must be boolean')
    queue=[];serial=0;edges=[];voltages=[]
    def schedule(t,priority,kind,value=None):
        nonlocal serial
        if t<=horizon:heapq.heappush(queue,(t,priority,serial,kind,value));serial+=1
    # Each observer is an exact integration boundary, shared by all refinements.
    for t in range(0,horizon+1,4_000_000):schedule(t,3,'observe')
    if horizon%4_000_000:schedule(horizon,3,'observe')
    schedule(40_000_000,0,'ref')
    state=(0.,0.,0.);now=0;ref=0;vco=0;div=0;count=0;pending=False
    raw={'up':0,'dn':0};drive={'up':0,'dn':0}
    def half_period(v):
        with localcontext() as ctx:
            ctx.prec=80
            control=max(Decimal(0),min(Decimal('1.8'),Decimal(str(v))))
            f=Decimal('1e10')+Decimal('5e7')*(control-Decimal('.9'))
            return 4*int((Decimal('.5')/f/Decimal('1e-15')).to_integral_value(rounding=ROUND_CEILING))
    if not continuous_vco:schedule(half_period(0.),0,'vco')
    while queue:
        target=queue[0][0]
        while now<target:
            advance=min(step,target-now);pump=(drive['up']-drive['dn'])*1e-4
            candidate=rk4_step(state,advance/UNITS,pump,continuous_vco)
            if continuous_vco and candidate[2]>=.5:
                low,high=0,advance
                while high-low>1:
                    middle=(low+high)//2
                    if rk4_step(state,middle/UNITS,pump,True)[2]>=.5:high=middle
                    else:low=middle
                state=rk4_step(state,high/UNITS,pump,True)
                state=(state[0],state[1],state[2]-.5)
                now+=high;schedule(now,0,'vco');break
            state=candidate;now+=advance
        tick,priority,_,kind,value=heapq.heappop(queue)
        assert tick==now
        if kind=='observe':voltages.append(Voltage(tick,state[0],state[1]));continue
        before=raw.copy()
        if kind=='ref':
            ref=1-ref;edges.append(Edge(tick,'ref',ref));schedule(tick+40_000_000,0,'ref')
            if ref:raw['up']=1
        elif kind=='vco':
            vco=1-vco;edges.append(Edge(tick,'vco',vco))
            if not continuous_vco:schedule(tick+half_period(state[0]),0,'vco')
            if vco:
                count+=1
                if count==100:
                    count=0;div=1-div;schedule(tick+200_000,0,'div',div)
        elif kind=='div':
            edges.append(Edge(tick,'div',value))
            if value:raw['dn']=1
        elif kind=='reset':raw={'up':0,'dn':0};pending=False
        else:
            drive[kind]=value;edges.append(Edge(tick,kind,value));continue
        for name in ('up','dn'):
            if before[name]!=raw[name]:schedule(tick+320_000,2,name,raw[name])
        if raw['up'] and raw['dn'] and not pending:
            pending=True;schedule(tick+1_200_000,1,'reset')
    return ReferenceRun(horizon_seconds,step_seconds,continuous_vco,tuple(edges),tuple(voltages))

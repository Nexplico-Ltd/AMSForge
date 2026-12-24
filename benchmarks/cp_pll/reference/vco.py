# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Independent Decimal VCO sampling and quantized half-cycle scheduling."""
from decimal import Decimal, localcontext, ROUND_CEILING
import math


def vco_reference(samples: tuple[tuple[int,float],...], until_tick: int) -> tuple[int,...]:
    if not samples or samples[0][0]!=0 or type(until_tick) is not int or until_tick<0:
        raise ValueError('initial sample and nonnegative horizon required')
    if any(type(t) is not int or t<0 or not math.isfinite(v) for t,v in samples) or any(b[0]<=a[0] for a,b in zip(samples,samples[1:])):
        raise ValueError('finite samples must increase strictly')
    tick=0;index=0;result=[]
    with localcontext() as context:
        context.prec=80
        while True:
            while index+1<len(samples) and samples[index+1][0]<=tick:index+=1
            voltage=max(Decimal(0),min(Decimal('1.8'),Decimal(str(samples[index][1]))))
            frequency=Decimal('1e10')+Decimal('5e7')*(voltage-Decimal('.9'))
            tick+=int((Decimal('.5')/frequency/Decimal('1e-15')).to_integral_value(rounding=ROUND_CEILING))
            if tick>until_tick:return tuple(result)
            result.append(tick)

# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Independent equations and explicit-column reading for derivative probes."""
import math
from pathlib import Path

VOLTAGE_ATOL=1e-6
VOLTAGE_RTOL=1e-4
CURRENT_ATOL=1e-10
CURRENT_RTOL=1e-3
CORNER_WINDOW=2e-9


def lpf_expected(t_seconds: float) -> tuple[float,float]:
    if not math.isfinite(t_seconds) or t_seconds<0:
        raise ValueError('measurement time must be finite and nonnegative')
    elapsed=t_seconds-1e-6
    if elapsed<=0:
        return 0.0,0.0
    tau=6.25e-6
    duration=1e-6
    ramp=min(elapsed,duration)
    voltage=1e6*(ramp+tau*math.expm1(-ramp/tau))
    if elapsed>duration:
        voltage=1+(voltage-1)*math.exp(-(elapsed-duration)/tau)
    vin=min(elapsed*1e6,1.0)
    slope=1e6 if elapsed<duration else 0.0
    current=(voltage-vin)/25000-5e-12*slope
    return voltage,current


def within_tolerance(actual: float, expected: float, *, atol: float, rtol: float) -> bool:
    return (all(math.isfinite(x) for x in (actual,expected,atol,rtol)) and atol>=0 and rtol>=0
            and abs(actual-expected)<=atol+rtol*abs(expected))


def read_trace(path: Path, columns: tuple[str,...]) -> tuple[dict[str,float],...]:
    if not columns or len(set(columns))!=len(columns) or any(not c for c in columns):
        raise ValueError('trace columns must be nonempty and unique')
    rows=[]
    for line_number,line in enumerate(path.read_text(encoding='utf-8').splitlines(),1):
        if not line.strip():
            continue
        try:
            values=tuple(float(s) for s in line.split())
        except ValueError as error:
            raise ValueError(f'invalid numeric trace line {line_number}') from error
        if len(values)!=len(columns) or not all(math.isfinite(v) for v in values):
            raise ValueError(f'invalid trace width or value at line {line_number}')
        row=dict(zip(columns,values))
        if 'time' in row and (row['time']<0 or rows and row['time']<rows[-1]['time']):
            raise ValueError(f'nonmonotonic trace time at line {line_number}')
        rows.append(row)
    if not rows:
        raise ValueError('empty trace')
    return tuple(rows)

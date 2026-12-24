# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Independent edge-count divider with a captured 50 ps output delay."""


def divider_reference(rising_ticks: tuple[int,...], n: int) -> tuple[tuple[int,int],...]:
    if type(n) is not int or n<=0 or n%2:
        raise ValueError('divider ratio must be positive and even')
    if any(type(t) is not int or t<0 for t in rising_ticks) or any(b<=a for a,b in zip(rising_ticks,rising_ticks[1:])):
        raise ValueError('rising ticks must increase strictly')
    half=n//2
    return tuple((rising_ticks[index-1]+50000,(index//half)%2)
                 for index in range(half,len(rising_ticks)+1,half))

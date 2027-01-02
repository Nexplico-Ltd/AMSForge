# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Pure transient control preparation shared by execution and saved-run checks."""
from fractions import Fraction
import re
import math
from .solver_profile import NgspiceSolverPrecision


def validate_solver_deck(deck_bytes: bytes, precision: NgspiceSolverPrecision | None) -> None:
    if precision is None:
        return
    logical = []
    for raw in deck_bytes.decode('utf-8').splitlines():
        # Strip native end-of-line comments before joining continuation cards.
        line = re.split(r';|//|(?<!\S)\$|(?<=,)\$', raw, maxsplit=1)[0].strip()
        if not line or line.startswith(('*', '#')):
            continue
        if line.startswith('+'):
            if not logical:
                raise ValueError('solver profile: orphan deck continuation')
            logical[-1] += ' '+line[1:].strip()
        else:
            logical.append(line)
    for line in logical:
        match = re.match(r'(?i)^\.(?:opt|option|options)\b(.*)$', line)
        if not match:
            continue
        remaining = match[1].strip()
        while remaining:
            option = re.match(r'([a-zA-Z][a-zA-Z0-9_]*)\s*(?:=\s*([^\s]+))?(?:\s+|$)', remaining)
            if not option:
                raise ValueError('solver profile: unsupported deck option syntax')
            name = option[1].casefold()
            if any(key.startswith(name) for key in precision.options()):
                raise ValueError(f'solver profile: managed deck option conflicts: {name}')
            remaining = remaining[option.end():]



def source_cross_stop_seconds(token: str) -> Fraction:
    """Admit finite decimal transient stops with explicit engineering units."""
    match=re.fullmatch(r'([+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)(meg|[tgkmunpf])?(s)?',token,re.IGNORECASE)
    if match is None:raise ValueError('source cross requires a numeric transient stop with an explicit supported suffix')
    powers={'t':12,'g':9,'meg':6,'k':3,'m':-3,'u':-6,'n':-9,'p':-12,'f':-15,'':0}
    power=powers[(match[2] or '').casefold()]
    value=Fraction(match[1])*Fraction(10)**power
    try:native=float(value)
    except OverflowError as exc:raise ValueError('source cross transient stop is outside native range') from exc
    if value<=0 or not math.isfinite(native) or native<=0:raise ValueError('source cross transient stop must be positive and representable')
    return value

def _external_card(line: str) -> str:
    """Zero the dc of an EXTERNAL source: ngspice adds it to the callback value.

    The callback already returns the whole value, starting from the original dc.
    """
    parts = re.split(r'(\s+)', line)
    tokens = [token.casefold() for token in parts[::2]]
    if tokens[0][0] not in 'vi' or 'external' not in tokens[3:]:
        return line
    for index in range(3, len(tokens)-1):
        if tokens[index] == 'dc':
            try:
                zero = float(tokens[index+1]) == 0
            except ValueError:
                continue  # Adapter validation rejects a nonnumeric initial value.
            if not zero:
                parts[2*(index+1)] = '0'
    return ''.join(parts)


def prepare_runtime_deck(deck_bytes: bytes, *, max_step_seconds: Fraction,
                         save_none: bool, precision: NgspiceSolverPrecision | None, source_cross: bool = False) -> bytes:
    validate_solver_deck(deck_bytes, precision)
    lines = [line.strip() for line in deck_bytes.decode('utf-8').splitlines()
             if line.strip() and not line.lstrip().startswith('*') and
             not re.match(r'(?i)^\s*pre_osdi\b', line)]
    transients = [line for line in lines if line.casefold().startswith('.tran ')]
    if len(transients) != 1 or not any(line.casefold() == '.end' for line in lines):
        raise ValueError('ngspice deck requires one .tran and an .end card')
    tran = transients[0]
    args = tran.split()[1:]
    if args[-1].casefold() == 'uic' or len(args) not in (2,3,4):
        raise ValueError('ngspice transient requires 2, 3, or 4 arguments without UIC')
    if len(args) == 2:
        args.append('0')
    step = format(float(max_step_seconds), '.17g')
    args = [step, *args[1:3], step]
    if source_cross:
        stop=float(source_cross_stop_seconds(args[1]))
        guard=stop+max(float(max_step_seconds),256*math.ulp(stop))
        if not math.isfinite(guard) or guard<=stop:raise ValueError('source cross native finalization guard is not representable')
        args[1]=format(guard,'.17g')
    result = []
    for line in lines:
        if line == tran or save_none and line.casefold().startswith('.save '):
            continue
        if line.casefold() == '.end':
            if precision is not None:
                result.append('.options '+' '.join(f'{key}={value:.17g}' for key,value in precision.options().items()))
            if save_none:
                result.append('.save none')
            result.extend(('.control', 'stop when time = 0', 'tran '+' '.join(args), '.endc'))
        result.append(_external_card(line))
    return ('\n'.join(result)+'\n').encode('utf-8')

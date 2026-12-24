# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Materialize fixed supported inputs and check independent workload invariants."""
from dataclasses import asdict
from decimal import Decimal
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
from string import Template

from amsforge.performance.codec import dumps, parse_config, require
from amsforge.performance.model import Scenario

TEMPLATES = Path(__file__).resolve().parents[2] / 'benchmarks/performance'


def materialize(scenario: Scenario, destination: Path) -> dict[str, str]:
    if scenario.id.startswith('event-compat-'):
        from .compat_workloads import materialize_compat
        return materialize_compat(scenario,destination)
    parse_config(dumps({'schema_version': '1.0', 'scenarios': [asdict(scenario)]}))
    destination.mkdir()
    declarations = '\n'.join(f'integer x{i}=0;' for i in range(32))
    assignments = '\n'.join([*(f'  x{i}=x{i}+1;' for i in range(32)),
                             *(f'  x{i}<=x{i};' for i in range(32))])
    template = 'event.vams.in' if scenario.family == 'event' else 'feedback.vams.in'
    source = Template((TEMPLATES/template).read_text()).substitute(
        declarations=declarations, assignments=assignments, delay=scenario.delay)
    (destination/'source.vams').write_text(source)
    (destination/'project.json').write_bytes(dumps({'schema_version': '1.0', 'top': 'top', 'sources': ['source.vams']}))
    if scenario.family == 'mixed':
        (destination/'bridges.json').write_bytes((TEMPLATES/'feedback.bridges.json').read_bytes())
        # Extend the native stop beyond the hard logical horizon for safe resume.
        stop = str(Decimal(scenario.horizon) / Decimal(10**9) + Decimal('.00001'))
        (destination/'deck.cir').write_text(Template((TEMPLATES/'feedback.cir.in').read_text()).substitute(stop=stop))
    metadata = {**asdict(scenario), 'density_basis': 'recurring source activations per tick',
                'tick_period_seconds': '0.000000001', 'scalar_candidates': 32,
                'additional_voltage_probes': int(scenario.family == 'mixed' and scenario.probes > 0),
                'requested_sampling': False}
    (destination/'scenario.json').write_bytes(dumps(metadata))
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(destination.iterdir())}


def common_argv(scenario: Scenario, inputs: Path) -> list[str]:
    args = ['--project', str(inputs/'project.json')]
    if scenario.family == 'mixed':
        args += ['--bridges', str(inputs/'bridges.json'), '--testbench', str(inputs/'deck.cir')]
    return args


def prepare_probes(scenario: Scenario, inputs: Path) -> tuple[Path, Path] | None:
    if not scenario.probes:
        return None
    from amsforge.cli import main
    probes = [{'select': f'top.x{i}', 'operation': 'event_value'} for i in range(scenario.probes)]
    if scenario.family == 'mixed':
        probes.append({'select': 'top.out', 'operation': 'voltage'})
    request, plan, policy = (inputs/name for name in ('probes.json', 'plan.json', 'policy.json'))
    request.write_bytes(dumps({'schema_version': '1.0', 'probes': probes}))
    policy.write_bytes(dumps({'schema_version': '1.0', 'accepted_analog_samples': scenario.family == 'mixed'}))
    code = main(['probe', 'validate', *common_argv(scenario, inputs), '--config', str(request), '--output', str(plan)])
    require(code == 0, 'probe preparation failed')
    return plan, policy


def simulation_argv(scenario: Scenario, inputs: Path, output: Path) -> list[str]:
    args = ['simulate', *common_argv(scenario, inputs), '--until-tick', str(scenario.horizon), '--output-dir', str(output)]
    if scenario.probes:
        args += ['--probe-plan', str(inputs/'plan.json'), '--recording-policy', str(inputs/'policy.json')]
    return args


def records(path):
    with path.open() as stream:
        for line in stream:
            yield json.loads(line)


def check_feedback(rows):
    a2d, d2a = set(), set()
    for row in rows:
        if row['operation'] == 'a2d-commit': a2d.add(row['value'])
        if row['operation'] == 'd2a-apply': d2a.add(row['value'])
    require(a2d == {0, 1} and d2a == {0., -1.8}, 'feedback did not exercise both directions')
    return {'a2d_values': sorted(a2d), 'd2a_values': sorted(d2a)}


def check_rc_waveform(samples, synchronization, *, horizon=None):
    """Compare accepted voltages to the independent piecewise linear RC solution."""
    updates = (row for row in synchronization if row['operation'] == 'd2a-apply')
    change = next(updates, None)
    anchor, voltage, drive = Fraction(0), 0., 0.
    previous = Fraction(0)
    count = 0
    first_time = None
    maximum_error = 0.
    rise = Fraction(1, 10**6)
    tau = .0005

    def propagate(value, start, stop, drive):
        require(start <= stop, 'RC time ordering')
        if start < rise < stop:
            value = propagate(value, start, rise, drive)
            start = rise
        dt = float(stop-start)
        slope = 1e6 if start < rise else 0.
        equilibrium = drive/2 + (float(start)*1e6 if start < rise else 1.)
        decay_minus_one = math.expm1(-dt/tau)
        return value*(1+decay_minus_one) - equilibrium*decay_minus_one + slope*(dt+tau*decay_minus_one)

    for row in samples:
        time = Fraction(row['time']['numerator'], row['time']['denominator'])
        if first_time is None: first_time = time
        require(time >= previous, 'RC sample time ordering')
        previous = time
        while change is not None:
            changed = Fraction(change['time']['numerator'], change['time']['denominator'])
            if changed > time:
                break
            if horizon is not None:
                require(changed == time, 'RC coverage missing a feedback coordinate')
            voltage = propagate(voltage, anchor, changed, drive)
            anchor, drive = changed, change['value']
            change = next(updates, None)
        require('v(out)' in row['voltages'], 'RC output voltage missing')
        actual = row['voltages']['v(out)']
        expected = propagate(voltage, anchor, time, drive)
        require(type(actual) in (int, float) and math.isfinite(actual), 'RC voltage nonfinite')
        error = abs(actual-expected)
        require(error <= 1e-6+1e-4*abs(expected),
                f'RC waveform outside existing analytic policy at {time}: actual={actual:.17g}, expected={expected:.17g}')
        count += 1
        maximum_error = max(maximum_error, error)
    require(count > 0, 'RC waveform missing')
    if horizon is not None:
        require(first_time == 0 and previous == horizon and change is None,
                'RC waveform coverage must span zero through the exact saved horizon')
    return {'checked_samples': count, 'maximum_absolute_error': maximum_error, 'atol': 1e-6, 'rtol': 1e-4}


def check_semantics(scenario: Scenario, run: Path) -> dict[str, object]:
    if scenario.id.startswith('event-compat-'):
        from .compat_workloads import check_compat_semantics
        return check_compat_semantics(scenario,run)
    manifest = json.loads((run/'manifest.json').read_text())
    require(manifest['status'] == 'completed', 'incomplete simulation')
    assignments = events = 0
    occurrences = {f'x{i}': 0 for i in range(32)}
    origins = json.loads((run/'origin-map.json').read_text())
    mapping = {r['symbol']: r['qualified'].split('.')[-1] for r in origins['symbols']}
    previous_time = Fraction(0)
    scalar_index = 0
    for row in records(run/'assignments.ndjson'):
        assignments += 1
        # Project symbols include canonical aliases; saved origin records map them.
        target = row['target']
        if target not in occurrences:
            target = mapping.get(target, target)
        if target in occurrences:
            require(target == f'x{scalar_index % 32}', 'assignment source ordering')
            expected_tick = scalar_index//64*scenario.delay
            actual_time = Fraction(row['tick']) if scenario.family == 'event' else Fraction(row['time']['numerator'], row['time']['denominator'])
            expected_time = Fraction(expected_tick) if scenario.family == 'event' else Fraction(expected_tick, 10**9)
            require(actual_time == expected_time and row['delta'] == 0, 'assignment exact time/delta')
            scalar_index += 1
            occurrences[target] += 1
            require(row['value'] == (occurrences[target]+1)//2, 'assignment value')
        if scenario.family == 'event':
            require(row['tick'] >= previous_time, 'assignment ordering')
            previous_time = Fraction(row['tick'])
    for row in records(run/'events.ndjson'):
        cycle, offset = divmod(events, 34)
        expected_tick = cycle*scenario.delay
        coordinate = Fraction(row['tick']) if scenario.family == 'event' else Fraction(row['effective_time']['numerator'], row['effective_time']['denominator'])
        expected_coordinate = Fraction(expected_tick) if scenario.family == 'event' else Fraction(expected_tick, 10**9)
        require(coordinate == expected_coordinate and row['delta'] == int(offset == 33)
                and row['phase'] == ('nonblocking-update' if 1 <= offset <= 32 else 'active'), 'event scheduling semantics')
        events += 1
    recurrences = scenario.horizon//scenario.delay + 1
    require(all(n == 2*recurrences for n in occurrences.values()), 'assignment count')
    require(events == 34*recurrences, 'event dispatch count')
    state = json.loads((run/'state.json').read_text())
    saved = {mapping.get(row['name'], row['name']): row for row in state['declarations']}
    require(all(name in saved and saved[name]['initialized'] is True and saved[name]['value'] == recurrences
                for name in occurrences), 'final scalar state')
    if scenario.family == 'mixed':
        check_feedback(records(run/'synchronization.ndjson'))
        physical = check_rc_waveform(records(run/'voltages.ndjson'), records(run/'synchronization.ndjson'),
                                     horizon=Fraction(scenario.horizon,10**9))
    if scenario.probes:
        from amsforge.probes.recording import RecordingReader
        reader = RecordingReader(run)
        observed = sum(1 for _ in reader.iter_observations())
        require(observed > 0, 'recording missing')
    result = {'recurrences': recurrences, 'assignments': assignments, 'events': events, 'status': 'passed'}
    if scenario.family == 'mixed': result['rc_waveform'] = physical
    return result

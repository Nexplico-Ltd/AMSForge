# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Run isolated XSPICE probes against the exact locked production shared library."""
from __future__ import annotations

import argparse
import ctypes
from dataclasses import replace
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile

from .crossing import verify_crossing_capability
from .discontinuity import verify_discontinuity_capability
from .native_evidence import CapabilityEvidence, NativeIdentity, ProbeResult, serialize_capability
from .publish import _publish_new_directory
from .shared import NgspiceLibraryError, NgspiceSharedLibrary, SharedCallbacks
from .storage import verify_storage_capability


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def capture_identity(library_path: Path) -> NativeIdentity:
    try:
        library = Path(library_path).resolve(strict=True)
        storage = verify_storage_capability(library)
        verify_discontinuity_capability(library)
        verify_crossing_capability(library)
        models = tuple((str(path.resolve()), _digest(path))
                       for path in sorted((library.parent / 'ngspice').glob('*.cm')))
        return NativeIdentity(str(library), storage['library_sha256'], models,
                              storage['upstream_revision'], tuple(storage['configure_args']))
    except (OSError, NgspiceLibraryError) as exc:
        raise ValueError(f'cannot verify native identity: {exc}') from exc


def validate_capability(evidence: CapabilityEvidence, library_path: Path) -> None:
    if evidence.identity != capture_identity(library_path):
        raise ValueError('native capability identity does not match installed files')


_ROW = re.compile(r'^\s*(?:stdout\s+)?([0-9.eE+-]+)\s+([01U])s\s*$', re.MULTILINE)


def digital_rows(log: str) -> tuple[tuple[float, str], ...]:
    """Read one-node eprint rows, preserving actual printed precision and U."""
    rows = tuple((float(time), state) for time, state in _ROW.findall(log))
    if any(not math.isfinite(time) or time < 0 for time, _ in rows):
        raise ValueError('invalid printed event time')
    return rows


def classify_probe(name: str, returncode: int, log: str,
                   artifact_hashes: tuple[tuple[str, str], ...]) -> ProbeResult:
    if re.search(r'unknown model|could not find a valid model|unable to find definition', log, re.I):
        return ProbeResult(name, 'unavailable', (), artifact_hashes, ('built-in model unavailable',))
    if returncode or re.search(r'\berror\b|fatal|failed|aborted|timestep too small|unknown parameter|unrecognized', log, re.I):
        return ProbeResult(name, 'fail', (), artifact_hashes, ('native execution or parameter failure',))
    if not digital_rows(log):
        return ProbeResult(name, 'unavailable', (), artifact_hashes, ('digital event observations missing',))
    return ProbeResult(name, 'pass', ('model-loaded',), artifact_hashes, ())


def probe_decks() -> dict[str, str]:
    header = 'AMSForge isolated XSPICE capability probe\n'
    adc = ('Vinput input 0 dc 0.9\nAadc [input] [bit] model\n'
           '.model model adc_bridge(in_low=0.9 in_high=0.9 rise_delay=0 fall_delay=0)\n')
    dac = ('Vinput input 0 dc 0\nAadc [input] [bit] adc\n'
           '.model adc adc_bridge(in_low=0.9 in_high=0.9 rise_delay=0 fall_delay=0)\n'
           'Adac [bit] [out] model\n'
           '.model model dac_bridge(out_low=0 out_high=-1.8 t_rise=0 t_fall=0)\n'
           'Rout out 0 1meg\n')
    dff = ('Vinput input 0 pulse(0 1.8 0.5n 1p 1p 0.5n 1n)\n'
           'Aadc [input] [clock] adc\n'
           '.model adc adc_bridge(in_low=0.9 in_high=0.9 rise_delay=0 fall_delay=0)\n'
           'Aff clock clock NULL NULL bit NULL model\n'
           '.model model d_dff(clk_delay=0 set_delay=0 reset_delay=0 rise_delay=0 fall_delay=0 ic=0)\n')
    bodies = dict(adc_available=adc, dac_available=dac, dff_available=dff)
    for name, voltage in (('adc_below', '0.899'), ('adc_equal', '0.9'), ('adc_above', '0.901')):
        bodies[name] = adc.replace('dc 0.9', f'dc {voltage}')
    bodies['adc_band_initial'] = adc.replace('in_low=0.9 in_high=0.9', 'in_low=0.92 in_high=0.88')
    bodies['adc_high_history'] = bodies['adc_band_initial'].replace('dc 0.9', 'PWL(0 1.8 1n 0.9 4n 0.9)')
    bodies['adc_low_history'] = bodies['adc_band_initial'].replace('dc 0.9', 'PWL(0 0 1n 0.9 4n 0.9)')
    bodies['adc_unknown_window'] = adc.replace('in_low=0.9 in_high=0.9', 'in_low=0.88 in_high=0.92')
    bodies['adc_delay_default'] = adc.replace('dc 0.9', 'PWL(0 0 1n 0 1.01n 1.8 4n 1.8)').replace(' rise_delay=0 fall_delay=0', '')
    bodies['adc_delay_zero'] = bodies['adc_delay_default'].replace('in_high=0.9)', 'in_high=0.9 rise_delay=0 fall_delay=0)')
    bodies['dac_negative'] = dac.replace('dc 0', 'dc 1.8')
    bodies['dac_current'] = bodies['dac_negative'].replace('[out] model', '%i[out] model')
    bodies['dff_unknown_initial'] = dff.replace('ic=0', 'ic=2')
    return {name: header + body + '.tran 10p 4n\n.end\n' for name, body in bodies.items()}


def characterize_probe(probe: ProbeResult, log: str, samples: tuple[dict, ...]) -> ProbeResult:
    """Test narrow obligations without promoting model availability to equivalence."""
    if probe.status != 'pass':
        return probe
    rows = digital_rows(log)
    expected = {'adc_below': '0', 'adc_equal': '1', 'adc_above': '1',
                'adc_band_initial': '1', 'adc_high_history': '1', 'adc_low_history': '0'}
    if probe.name in expected:
        values = tuple(value for _, value in rows)
        obligation = ('hysteresis-retention' if 'history' in probe.name else
                      'initial-threshold-equality' if probe.name == 'adc_equal' else 'initial-state')
        if any(value != expected[probe.name] for value in values):
            return replace(probe, status='fail', reasons=(f'{obligation}: expected only {expected[probe.name]}, observed {values}',))
        return replace(probe, obligations=probe.obligations + (obligation,))
    if probe.name == 'adc_unknown_window' and any(value == 'U' for _, value in rows):
        return replace(probe, status='fail', reasons=('binary-encoding: native UNKNOWN has no binary bridge equivalent',))
    if probe.name == 'adc_delay_default':
        rising = [time for time, value in rows if value == '1']
        if rising and rising[0] > 1.1e-9:
            return replace(probe, status='fail', reasons=(f'propagation-delay: observed first high at {rising[0]:.17g} seconds',))
    if probe.name == 'dff_unknown_initial':
        return replace(probe, status='fail', reasons=('initialization: binary/U states do not encode an uninitialized integer',))
    if probe.name == 'dac_negative':
        output = [sample['values'].get('out') for sample in samples]
        if not output or any(value != -1.8 for value in output):
            return replace(probe, status='fail', reasons=('negative-voltage-map: expected exact -1.8 V samples',))
        return replace(probe, obligations=probe.obligations + ('negative-voltage-map',))
    return probe


def qualified_mappings(evidence: CapabilityEvidence) -> frozenset[str]:
    """No mapping is certified by the currently available state-change probes.

    eprint exposes rounded event times and state changes, not source assignments,
    active/NBA/delta identities or nullable initialization. Passing model probes
    cannot authorize a native compiler mapping. Adding any mapping requires its
    own deterministic implementation and complete semantic evidence.
    """
    return frozenset()


class _EvtData(ctypes.Structure):
    # Locked 44.2 sharedspice.h: evt_data, copied while the library is alive.
    _fields_ = [('dcop', ctypes.c_int), ('step', ctypes.c_double), ('node_value', ctypes.c_char_p)]


class _EvtHistory(ctypes.Structure):
    _fields_ = [('evt_dect', ctypes.POINTER(ctypes.POINTER(_EvtData))), ('num_steps', ctypes.c_int)]


def _event_history(handle) -> tuple[dict, ...] | None:
    function = getattr(handle, 'ngGet_Evt_NodeInfo', None)
    if function is None:
        return None
    function.argtypes = [ctypes.c_char_p]
    function.restype = ctypes.POINTER(_EvtHistory)
    pointer = function(b'bit')
    if not pointer:
        return None
    history = pointer.contents
    if history.num_steps < 0 or history.num_steps > 100000:
        raise ValueError('invalid native event history length')
    rows = []
    for index in range(history.num_steps):
        row = history.evt_dect[index].contents
        if not math.isfinite(row.step) or row.step < 0 or not row.node_value:
            raise ValueError('invalid native event history row')
        rows.append({'dcop': row.dcop, 'time': row.step, 'value': row.node_value.decode('utf-8')})
    return tuple(rows)


def _worker(library_path: Path, deck: Path, result: Path) -> int:
    messages, samples = [], []
    event_api_symbols = {}
    native_event_history = None
    status = 0
    try:
        # ngSpice_nospinit() before Init crashes in the locked 44.2 library.
        # Isolate initialization through explicit files in this child instead.
        (deck.parent / 'spinit').write_text('* AMSForge isolated initialization\nset num_threads=1\n')
        (deck.parent / '.spiceinit').write_text('* AMSForge isolated user initialization\n')
        os.environ['SPICE_SCRIPTS'] = str(deck.parent)
        os.environ['SPICE_USERINIT_DIR'] = str(deck.parent)
        os.chdir(deck.parent)
        callbacks = SharedCallbacks(on_message=messages.append,
            on_data=lambda time, values: samples.append({'time': time, 'values': dict(values)}))
        with NgspiceSharedLibrary.load(library_path, callbacks=callbacks) as library:
            # Presence is ABI characterization only, not callback qualification.
            event_api_symbols = {name: getattr(library._library, name, None) is not None for name in (
                'ngSpice_Init_Evt', 'ngSpice_Raw_Evt', 'ngSpice_Decode_Evt',
                'ngGet_Evt_NodeInfo', 'ngSpice_AllEvtNodes')}
            for model in ('analog.cm', 'digital.cm'):
                # Isolated probes stage safe, whitespace-free model links.
                library.command(f'codemodel {deck.parent / model}')
            library.command('set num_threads=1')
            library.load_deck(deck)
            library.command('stop when time=3n')
            library.command('run')
            library.command('eprint bit')
            native_event_history = _event_history(library._library)
    except (OSError, AttributeError, ValueError, NgspiceLibraryError) as exc:
        status = 1
        messages.append(f'error: {exc}')
    result.write_text(json.dumps({'status': status, 'messages': messages, 'samples': samples,
                                'event_api_symbols': event_api_symbols,
                                'native_event_history': native_event_history},
                                allow_nan=False, sort_keys=True) + '\n')
    return status


def _run_child(command: list[str], timeout: float, *, env: dict[str, str] | None = None) -> tuple[int, bytes, bytes]:
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               start_new_session=True, env=env)
    try:
        stdout, stderr = process.communicate(timeout=timeout)
        return process.returncode, stdout, stderr
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        stdout, stderr = process.communicate()
        return 1, stdout, stderr + b'\nerror: probe timeout\n'


def probe_capabilities(library_path: Path, output_dir: Path, *, timeout_seconds: float) -> CapabilityEvidence:
    if type(timeout_seconds) not in (int, float) or not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise ValueError('probe timeout must be positive and finite')
    identity = capture_identity(library_path)
    output_dir = Path(output_dir)
    if output_dir.exists() or output_dir.is_symlink():
        raise FileExistsError(output_dir)
    probes = []
    # No destination publication until every probe has a terminal observation.
    with tempfile.TemporaryDirectory(prefix='amsforge-native-probe-') as safe:
        work = Path(safe)
        for name in ('analog.cm', 'digital.cm'):
            source = Path(identity.library_path).parent / 'ngspice' / name
            if source.is_file():
                (work / name).symlink_to(source)
        for name, deck_text in probe_decks().items():
            deck = work / f'{name}.cir'
            deck.write_text(deck_text)
            result = work / f'{name}.json'
            rc, stdout, stderr = _run_child([sys.executable, '-m',
                'amsforge.backends.ngspice.native_capability', '--worker',
                identity.library_path, str(deck), str(result)], float(timeout_seconds))
            payload = json.loads(result.read_bytes()) if result.is_file() else {'status': 1, 'messages': [], 'samples': []}
            log = '\n'.join(payload['messages']) + '\n' + stdout.decode(errors='replace') + stderr.decode(errors='replace')
            log_path = work / f'{name}.log'
            log_path.write_text(log)
            if not result.is_file():
                result.write_text(json.dumps(payload, sort_keys=True) + '\n')
            hashes = tuple((path.name, _digest(path)) for path in (deck, log_path, result))
            probe = classify_probe(name, rc or payload['status'], log, hashes)
            probes.append(characterize_probe(probe, log, tuple(payload['samples'])))
        fields = ['printed-event-time', 'binary-or-U-value']
        if all(json.loads((work / f'{probe.name}.json').read_bytes()).get('native_event_history')
               is not None for probe in probes if probe.status == 'pass') and any(p.status == 'pass' for p in probes):
            fields.append('native-double-node-history')
        evidence = CapabilityEvidence(identity, tuple(probes), tuple(fields))
        header = Path(identity.library_path).parent.parent / 'include/ngspice/sharedspice.h'
        if header.is_file():
            (work / 'sharedspice.h').write_bytes(header.read_bytes())
        (work / 'capability.json').write_bytes(serialize_capability(evidence))
        validate_capability(evidence, library_path)
        with tempfile.TemporaryDirectory(prefix=f'.{output_dir.name}.stage-', dir=output_dir.parent) as stage:
            staging = Path(stage) / 'payload'
            staging.mkdir()
            for path in work.iterdir():
                if not path.is_symlink():
                    (staging / path.name).write_bytes(path.read_bytes())
            _publish_new_directory(staging, output_dir)
    return evidence


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if arguments and arguments[0] == '--worker':
        return _worker(*(Path(value) for value in arguments[1:]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    parser.add_argument('--timeout', type=float, default=30.0)
    args = parser.parse_args(arguments)
    try:
        evidence = probe_capabilities(args.library, args.output_dir, timeout_seconds=args.timeout)
    except (ValueError, OSError) as exc:
        parser.exit(1, f'error: {exc}\n')
    print(serialize_capability(evidence).decode(), end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

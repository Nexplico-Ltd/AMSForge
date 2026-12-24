# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Direct native notification lifecycle probe; no adapter capability bypass."""
import argparse
import ctypes
import json
import os
from pathlib import Path

from amsforge.backends.ngspice.shared import NgspiceSharedLibrary, SharedCallbacks


def baseline(output, library):
    samples = []
    deck = output.parent/'baseline.cir'
    deck.write_text('No-notification baseline\nV1 in 0 1\nR1 in out 1k\nC1 out 0 1n\n'
                    '.control\nstop when time = 0\ntran 1n 10n\n.endc\n.end\n')
    wrapper = NgspiceSharedLibrary.load(library, callbacks=SharedCallbacks(
        on_data=lambda t, values: samples.append((t, dict(values)))))
    try:
        wrapper.load_deck(deck)
        wrapper.command('delete all')
        wrapper.command('resume')
    finally:
        wrapper.close()
    output.write_text(json.dumps(samples, indent=2)+'\n')


def coincident_breakpoint(output, library):
    """Compare the first accepted step with an existing breakpoint unchanged."""
    trials = {}
    for changed in (False, True):
        samples = []
        deck = output.parent / f'coincident-{changed}.cir'
        deck.write_text('Coincident native breakpoint\nV1 in 0 1\nR1 in out 1k\nC1 out 0 1n\n'
                        '.control\nstop when time = 0\ntran 1n 10n\n.endc\n.end\n')
        wrapper = NgspiceSharedLibrary.load(library, callbacks=SharedCallbacks(
            on_data=lambda t, values: samples.append((t, dict(values)))))
        try:
            wrapper.load_deck(deck)
            wrapper.command('delete all')
            wrapper.set_breakpoint(4e-9)
            wrapper.command('stop when time = 4e-9')
            wrapper.command('resume')
            assert samples[-1][0] == 4e-9, samples[-1]
            if changed:
                wrapper.notify_external_discontinuity()
            before = len(samples)
            wrapper.command('delete all')
            wrapper.command('resume')
            following = next(t for t, _ in samples[before:] if t > 4e-9)
            trials['notified' if changed else 'baseline'] = following
        finally:
            wrapper.close()
    return trials


def run(output, library, *, observer=False, invalid_step=False, background=False):
    samples = []
    solving = []
    wrapper = None
    notify = None
    messages = []
    background_flags = []

    def on_sync(*arguments):
        background_flags.append(bool(wrapper._library.ngSpice_running()))
        solving.append(bool(notify()))
        return None

    def resume():
        if not background:
            wrapper.command('resume')
            return
        wrapper.command('bg_resume')
        wrapper.wait_until_stopped(5.)

    wrapper = NgspiceSharedLibrary.load(library, callbacks=SharedCallbacks(
        on_data=lambda t, values: samples.append((t, dict(values))), on_sync=on_sync))
    notify = getattr(wrapper._library, 'ngSpice_NotifyExternalDiscontinuity', None)
    assert notify is not None, 'native discontinuity symbol unavailable'
    notify.argtypes = []
    notify.restype = ctypes.c_bool
    class Checks(dict):
        def __setitem__(self, key, value):
            super().__setitem__(key, value)
            output.write_text(json.dumps(dict(checks=self, samples=samples), indent=2)+'\n')
    checks = Checks()
    try:
        checks['unloaded_rejected'] = not notify()
        deck = output.parent/'native.cir'
        deck.write_text('Native notification lifecycle\nV1 in 0 1\nR1 in out 1k\n'
            'C1 out 0 1n\n.options reltol=1e-6 abstol=1e-12 vntol=1e-9\n'
            '.control\nstop when time = 0\ntran 1n 10n\n.endc\n.end\n')
        wrapper.load_deck(deck)
        checks['zero_rejected'] = not notify()
        wrapper.command('delete all')
        # A frontend condition pauses at an accepted point without declaring
        # a native breakpoint, mirroring the A2D discontinuity path.
        wrapper.command('stop when time > 2e-9')
        resume()
        before = samples[-1]
        checks['paused_accepted'] = bool(notify())
        checks['repeated_accepted'] = bool(notify())
        checks['callback_state_unchanged'] = samples[-1] == before
        if invalid_step:
            os.environ['AMSFORGE_TEST_INVALID_DELTA'] = '1'
        wrapper.command('delete all')
        wrapper.set_breakpoint(4e-9)
        wrapper.command('stop when time = 4e-9')
        resume()
        if invalid_step:
            checks['invalid_step_does_not_advance'] = samples[-1] == before
            checks['invalid_step_not_paused'] = not notify()
            assert checks['invalid_step_does_not_advance'] and checks['invalid_step_not_paused']
            return
        checks['resumed_forward'] = samples[-1][0] > before[0]
        checks['solving_rejected'] = bool(solving) and not any(solving)
        if background:
            checks['background_running_rejected'] = any(background_flags) and not any(solving)
        checks['coincident_breakpoint_accepted'] = bool(notify())
        wrapper.command('delete all')
        resume()
        checks['completed_rejected'] = not notify()
        wrapper.command('reset')
        checks['restart_rejected'] = not notify()
        wrapper.command('delete all')
        wrapper.command('stop when time > 2e-9')
        wrapper.command('tran 1n 10n')
        checks['pending_before_close_accepted'] = bool(notify())
        # The existing native lifecycle contract closes each prior circuit.
        messages.extend(wrapper.messages)
        wrapper.close()
        wrapper = NgspiceSharedLibrary.load(library, callbacks=SharedCallbacks(
            on_data=lambda t, values: samples.append((t, dict(values))), on_sync=on_sync))
        notify = wrapper._library.ngSpice_NotifyExternalDiscontinuity
        notify.argtypes = []
        notify.restype = ctypes.c_bool
        wrapper.load_deck(deck)
        checks['replacement_zero_rejected'] = not notify()
        wrapper.command('op')
        checks['op_rejected'] = not notify()
    finally:
        messages.extend(wrapper.messages)
        wrapper.close()
        output.write_text(json.dumps(dict(checks=checks, samples=samples, messages=messages), indent=2)+'\n')
    assert all(checks.values()), checks
    if observer:
        records = [m for m in messages if 'AMSFORGE_DISCONTINUITY_OBSERVER' in m]
        assert any('notify ' in r for r in records), 'missing native notification snapshots'
        assert any('consume ' in r for r in records), 'missing native consumption snapshots'
        assert all('unchanged=1' in r for r in records), records
        retries = [m for m in messages if 'AMSFORGE_DISCONTINUITY_RETRY' in m]
        assert len(retries) == 2 and all('order=1' in r for r in retries), retries
        assert ['boundary=1' in retries[0], 'boundary=2' in retries[1]] == [True, True], retries
        consumptions = [m for m in messages if 'AMSFORGE_DISCONTINUITY_CONSUMPTION' in m]
        assert len(consumptions) == 2, consumptions
    if not observer:
        coincident = coincident_breakpoint(output, library)
        checks['coincident_next_step_unchanged'] = coincident['baseline'] == coincident['notified']
        assert checks['coincident_next_step_unchanged'], coincident
        output.write_text(json.dumps(dict(checks=checks, samples=samples, messages=messages,
                                         coincident_next_step=coincident), indent=2)+'\n')
    print(json.dumps(checks))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    parser.add_argument('--library', type=Path, required=True)
    parser.add_argument('--observer', action='store_true')
    parser.add_argument('--invalid-step', action='store_true')
    parser.add_argument('--baseline', action='store_true')
    parser.add_argument('--background', action='store_true')
    args = parser.parse_args()
    if args.baseline:
        baseline(args.output, args.library)
    else:
        run(args.output, args.library, observer=args.observer, invalid_step=args.invalid_step, background=args.background)

# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.

import ctypes
from pathlib import Path

import pytest

from amsforge.backends.ngspice import shared
from amsforge.backends.ngspice.shared import (
    CVecValues,
    CVecValuesAll,
    ExternalSourceBinding,
    NgspiceLibraryError,
    NgspiceSharedLibrary,
    SharedCallbacks,
)


class FakeFunction:
    def __init__(self, function):
        self.function = function
        self.argtypes = None
        self.restype = None

    def __call__(self, *args):
        return self.function(*args)


class FakeLibrary:
    def __init__(self):
        self.commands = []
        self.callbacks = {}
        self.running = False
        self.command_result = 0
        self.ngSpice_Init = FakeFunction(self._init)
        self.ngSpice_Init_Sync = FakeFunction(self._init_sync)
        self.ngSpice_Command = FakeFunction(self._command)
        self.ngSpice_Circ = FakeFunction(self._circ)
        self.ngSpice_running = FakeFunction(lambda: self.running)

    def _init(self, *callbacks):
        (self.callbacks["send_char"], self.callbacks["send_status"],
         self.callbacks["controlled_exit"], self.callbacks["send_data"],
         self.callbacks["send_init_data"], self.callbacks["thread_running"],
         self.callbacks["user_data"]) = callbacks
        return 0

    def _init_sync(self, *callbacks):
        (self.callbacks["get_vsrc"], self.callbacks["get_isrc"],
         self.callbacks["get_sync"], self.callbacks["ident"],
         self.callbacks["sync_user_data"]) = callbacks
        return 0

    def _command(self, command):
        text = command.decode("utf-8")
        self.commands.append(text)
        if text == "bg_run":
            self.running = True
            self.callbacks["thread_running"](False, 0, None)
        elif text == "bg_halt":
            self.running = False
            self.callbacks["thread_running"](True, 0, None)
        elif text == "quit":
            self.callbacks["controlled_exit"](0, False, True, 0, None)
        return self.command_result

    def _circ(self, lines):
        self.circuit = []
        for index in range(1000):
            line = lines[index]
            if line is None:
                break
            self.circuit.append(line.decode("utf-8"))
        return 0


def _load(monkeypatch, fake=None, callbacks=None):
    fake = fake or FakeLibrary()
    monkeypatch.setattr(shared.ctypes, "CDLL", lambda path: fake)
    adapter = NgspiceSharedLibrary.load(
        Path("/fake/libngspice.so"), callbacks=callbacks or SharedCallbacks(),
    )
    return adapter, fake


def test_load_declares_required_symbols_and_signatures(monkeypatch):
    wrapper, fake = _load(monkeypatch)

    assert wrapper.library_path == Path("/fake/libngspice.so")
    assert len(fake.ngSpice_Init.argtypes) == 7
    assert fake.ngSpice_Init.argtypes[0]._restype_ is ctypes.c_int
    assert len(fake.ngSpice_Init_Sync.argtypes) == 5
    assert fake.ngSpice_Command.argtypes == [ctypes.c_char_p]
    assert fake.ngSpice_Circ.argtypes == [ctypes.POINTER(ctypes.c_char_p)]
    assert fake.ngSpice_running.restype is ctypes.c_bool


def test_callback_records_copy_values_before_return(monkeypatch):
    records = []
    wrapper, fake = _load(
        monkeypatch,
        callbacks=SharedCallbacks(on_data=lambda time, vectors: records.append((time, vectors))),
    )
    time_value = CVecValues(b"time", 0.125, 0.0, True, False)
    voltage_value = CVecValues(b"v(out)", 1.75, 0.0, False, False)
    vector_pointers = (ctypes.POINTER(CVecValues) * 2)(
        ctypes.pointer(time_value), ctypes.pointer(voltage_value),
    )
    record = CVecValuesAll(2, 4, vector_pointers)

    fake.callbacks["send_data"](ctypes.byref(record), 2, 0, None)
    time_value.creal = 99.0
    voltage_value.creal = 88.0

    fake.callbacks["send_data"](ctypes.byref(record), 2, 0, None)
    assert records == [(0.125, {"v(out)": 1.75}), (99.0, {"v(out)": 88.0})]
    wrapper.close()


def test_external_source_sync_callback_returns_current_value(monkeypatch):
    wrapper, fake = _load(monkeypatch)
    wrapper.register_external_sources((
        ExternalSourceBinding("Vdrive", "voltage", lambda time: 0.25 + time),
    ))
    output = ctypes.c_double()

    result = fake.callbacks["get_vsrc"](
        ctypes.byref(output), 0.5, b"Vdrive", 0, None,
    )

    assert result == 0
    assert output.value == 0.75
    wrapper.close()


def test_sync_callback_can_limit_the_next_transient_step(monkeypatch):
    seen = []
    wrapper, fake = _load(
        monkeypatch,
        callbacks=SharedCallbacks(
            on_sync=lambda actual, delta, old, redostep, ident, location:
                seen.append((actual, delta, old, redostep, ident, location)) or 2e-15,
        ),
    )
    delta = ctypes.c_double(8e-15)

    result = fake.callbacks["get_sync"](
        3e-6, ctypes.byref(delta), 7e-15, 0, 0, 0, None,
    )

    assert result == 0
    assert delta.value == 2e-15
    assert seen == [(3e-6, 8e-15, 7e-15, 0, 0, 0)]
    wrapper.close()


def test_command_and_controlled_exit_errors_are_captured(monkeypatch):
    messages = []
    wrapper, fake = _load(
        monkeypatch, callbacks=SharedCallbacks(on_message=messages.append),
    )
    fake.callbacks["send_char"](b"syntax error near bad command", 0, None)
    fake.command_result = 1

    with pytest.raises(NgspiceLibraryError, match="syntax error near bad command"):
        wrapper.command("bad command")
    assert messages == ["syntax error near bad command"]

    fake.command_result = 0
    wrapper.command("bg_run")
    fake.callbacks["controlled_exit"](7, False, False, 0, None)
    fake.callbacks["thread_running"](True, 0, None)

    with pytest.raises(NgspiceLibraryError, match="status 7"):
        wrapper.wait_until_stopped(0.1)


def test_halt_waits_for_callback_shutdown(monkeypatch):
    wrapper, fake = _load(monkeypatch)
    wrapper.command("bg_run")

    wrapper.close()

    assert fake.commands[-2:] == ["bg_halt", "quit"]
    assert fake.running is False
    wrapper.close()
    assert fake.commands.count("quit") == 1


def test_close_accepts_controlled_quit_status(monkeypatch):
    wrapper, fake = _load(monkeypatch)
    fake.command_result = 1

    wrapper.close()

    assert fake.commands[-1] == "quit"


@pytest.mark.parametrize("failure", ["load", "symbol"])
def test_shared_library_missing_or_incompatible(monkeypatch, failure):
    if failure == "load":
        def load_error(path):
            raise OSError("library not found")
        monkeypatch.setattr(shared.ctypes, "CDLL", load_error)
    else:
        fake = FakeLibrary()
        del fake.ngSpice_Init_Sync
        monkeypatch.setattr(shared.ctypes, "CDLL", lambda path: fake)

    with pytest.raises(NgspiceLibraryError):
        NgspiceSharedLibrary.load(Path("/missing/libngspice.so"), callbacks=SharedCallbacks())


def test_streamed_messages_keep_bounded_diagnostic_history(monkeypatch):
    seen=[]
    library,fake=_load(monkeypatch,callbacks=SharedCallbacks(on_message=seen.append))
    library.limit_messages(5)
    for i in range(100):fake.callbacks['send_char'](str(i).encode(),0,None)
    assert library.messages==tuple(str(i) for i in range(95,100))
    assert seen==[str(i) for i in range(100)]


def test_forced_breakpoint_has_typed_abi_and_rejects_invalid_time(monkeypatch):
    fake=FakeLibrary()
    points=[]
    fake.ngSpice_SetBkpt=FakeFunction(lambda time: points.append(time) or True)
    library,_=_load(monkeypatch,fake=fake)
    library.set_breakpoint(49.777e-12)
    assert points==[49.777e-12]
    assert fake.ngSpice_SetBkpt.argtypes==[ctypes.c_double]
    for value in (0.,-1.,float('nan')):
        with pytest.raises(NgspiceLibraryError):library.set_breakpoint(value)


def test_missing_forced_breakpoint_capability_fails_explicitly(monkeypatch):
    library,_=_load(monkeypatch)
    with pytest.raises(NgspiceLibraryError,match='breakpoint'):library.set_breakpoint(1e-9)


@pytest.mark.parametrize('selected,invalid', ((True, 'unused'), (True, 'out'), (True, 'time'), (False, 'unused')))
def test_observation_selection_preserves_required_finite_checks(monkeypatch, selected, invalid):
    from dataclasses import replace
    from amsforge.backends.ngspice.shared import NgspiceLibraryError
    records = []
    callbacks = SharedCallbacks(on_data=lambda time, values: records.append((time, values)))
    if selected:
        callbacks = replace(callbacks, observation_names=frozenset({'v(out)'}))
    wrapper, fake = _load(monkeypatch, callbacks=callbacks)
    values = [CVecValues(name.encode(), float('nan') if name == invalid else 1., 0., name=='time', False)
              for name in ('time', 'out', 'unused')]
    pointers = (ctypes.POINTER(CVecValues) * 3)(*[ctypes.pointer(value) for value in values])
    payload = CVecValuesAll(3, 0, pointers)
    fake.callbacks['send_data'](ctypes.byref(payload), 3, 0, None)
    if selected and invalid == 'unused':
        wrapper._raise_callback_error()
        assert records == [(1., {'out': 1.})]
    else:
        with pytest.raises(NgspiceLibraryError, match='non-finite'):
            wrapper._raise_callback_error()
    wrapper.close()


def test_clear_command_history_uses_public_null_command(monkeypatch):
    wrapper, fake = _load(monkeypatch)
    calls = []
    fake.ngSpice_Command = FakeFunction(lambda argument: calls.append(argument) or 0)
    wrapper.clear_command_history()
    assert calls == [None]


def test_clear_command_history_rejects_running_or_closed_library(monkeypatch):
    wrapper, fake = _load(monkeypatch)
    fake.running = True
    with pytest.raises(NgspiceLibraryError, match="running"):
        wrapper.clear_command_history()
    fake.running = False
    wrapper.close()
    with pytest.raises(NgspiceLibraryError, match="closed"):
        wrapper.clear_command_history()


def test_clear_command_history_propagates_native_failure(monkeypatch):
    wrapper, fake = _load(monkeypatch)
    fake.ngSpice_Command = FakeFunction(lambda argument: 2)
    with pytest.raises(NgspiceLibraryError, match="status 2"):
        wrapper.clear_command_history()


def test_repeated_observations_reuse_names_without_caching_values(monkeypatch):
    decoded = []
    original = shared._decode
    monkeypatch.setattr(shared, '_decode', lambda value: decoded.append(value) or original(value))
    records = []
    wrapper, fake = _load(monkeypatch, callbacks=SharedCallbacks(
        observation_names=frozenset({'v(cached_probe)'}),
        on_data=lambda time, values: records.append((time, values)),
    ))
    scale = CVecValues(b'time', 0., 0., True, False)
    voltage = CVecValues(b'cached_probe', 1., 0., False, False)
    pointers = (ctypes.POINTER(CVecValues) * 2)(ctypes.pointer(scale), ctypes.pointer(voltage))
    payload = CVecValuesAll(2, 0, pointers)
    for index in range(5):
        scale.creal = index * .125
        voltage.creal = index + 1.
        fake.callbacks['send_data'](ctypes.byref(payload), 2, 0, None)
    assert records == [(index * .125, {'cached_probe': index + 1.}) for index in range(5)]
    assert len(decoded) <= 2
    # Changed payload order and names must select the actual current vector.
    voltage.name = b'ignored_cached_probe'
    voltage.creal = float('nan')
    pointers[0], pointers[1] = ctypes.pointer(voltage), ctypes.pointer(scale)
    fake.callbacks['send_data'](ctypes.byref(payload), 2, 0, None)
    assert records[-1] == (.5, {})
    wrapper._raise_callback_error()


def test_repeated_external_source_names_keep_current_provider_values(monkeypatch):
    decoded = []
    original = shared._decode
    monkeypatch.setattr(shared, '_decode', lambda value: decoded.append(value) or original(value))
    wrapper, fake = _load(monkeypatch)
    state = {'level': 0.}
    wrapper.register_external_sources((ExternalSourceBinding(
        'CachedDrive', 'voltage', lambda time: state['level'] + time,
    ),))
    output = ctypes.c_double()
    for index in range(5):
        state['level'] = float(index)
        fake.callbacks['get_vsrc'](ctypes.byref(output), .125, b'CachedDrive', 0, None)
        assert output.value == index + .125
    assert len(decoded) <= 1
    wrapper.register_external_sources((ExternalSourceBinding(
        'CachedDrive', 'voltage', lambda time: 8.,
    ),))
    fake.callbacks['get_vsrc'](ctypes.byref(output), .125, b'CachedDrive', 0, None)
    assert output.value == 8.


def test_command_capture_survives_bounded_tail(monkeypatch):
    received=[]
    library, fake = _load(monkeypatch, callbacks=SharedCallbacks(on_message=received.append))
    library.limit_messages(3)
    def execute(command):
        for i in range(1100):
            library._on_message(f'stdout line {i}'.encode(), 0, None)
            library._on_status(b'progress', i, None)
        return 0
    fake.ngSpice_Command.function=execute
    assert library.command_messages('option') == tuple(f'stdout line {i}' for i in range(1100))
    assert received == [f'stdout line {i}' for i in range(1100)]
    assert len(library.messages)==3


def test_command_capture_cleans_up_after_exception(monkeypatch):
    library, fake = _load(monkeypatch)
    fake.command_result=2
    with pytest.raises(NgspiceLibraryError): library.command_messages('option')
    fake.command_result=0
    assert library.command_messages('option') == ()
    fake.running=True
    with pytest.raises(NgspiceLibraryError,match='running'): library.command_messages('option')
    fake.running=False
    library.close()
    with pytest.raises(NgspiceLibraryError,match='closed'): library.command_messages('option')


def test_background_wait_includes_delayed_start_callback(monkeypatch):
    import threading
    wrapper, fake = _load(monkeypatch)
    fake.ngSpice_Command.function = lambda command: 0
    wrapper.command('bg_resume')
    finished = threading.Event()
    errors = []
    def wait():
        try:
            wrapper.wait_until_stopped(1.)
        except Exception as error:
            errors.append(error)
        finally:
            finished.set()
    thread = threading.Thread(target=wait)
    thread.start()
    try:
        assert not finished.wait(.05), 'wait returned before the start callback'
        fake.callbacks['thread_running'](False, 0, None)
        assert not finished.wait(.05), 'wait returned during native execution'
        fake.callbacks['thread_running'](True, 0, None)
        assert finished.wait(1.)
        assert not errors
    finally:
        fake.callbacks['thread_running'](True, 0, None)
        thread.join(1.)


def test_failed_background_launch_does_not_leave_a_pending_wait(monkeypatch):
    wrapper, fake = _load(monkeypatch)
    fake.ngSpice_Command.function = lambda command: 1
    with pytest.raises(NgspiceLibraryError):
        wrapper.command('bg_resume')
    wrapper.wait_until_stopped(.1)


def test_pending_background_launch_rejects_paused_only_operations(monkeypatch):
    wrapper, fake = _load(monkeypatch)
    fake.ngSpice_Command.function = lambda command: 0
    wrapper.command('bg_resume')
    with pytest.raises(NgspiceLibraryError, match='paused'):
        wrapper.notify_external_discontinuity()
    with pytest.raises(NgspiceLibraryError, match='already active'):
        wrapper.command('bg_resume')
    fake.callbacks['thread_running'](True, 0, None)


def test_close_waits_for_pending_start_before_halting(monkeypatch):
    import threading
    wrapper, fake = _load(monkeypatch)
    normal_command = fake.ngSpice_Command.function
    def command(value):
        if value == b'bg_resume':
            fake.commands.append('bg_resume')
            return 0
        return normal_command(value)
    fake.ngSpice_Command.function = command
    wrapper.command('bg_resume')
    finished = threading.Event()
    errors = []
    def close():
        try:
            wrapper.close()
        except Exception as error:
            errors.append(error)
        finally:
            finished.set()
    thread = threading.Thread(target=close)
    thread.start()
    try:
        assert not finished.wait(.05)
        assert fake.commands == ['bg_resume']
        fake.running = True
        fake.callbacks['thread_running'](False, 0, None)
        assert finished.wait(1.)
        assert not errors
        assert fake.commands == ['bg_resume', 'bg_halt', 'quit']
    finally:
        fake.callbacks['thread_running'](True, 0, None)
        thread.join(1.)

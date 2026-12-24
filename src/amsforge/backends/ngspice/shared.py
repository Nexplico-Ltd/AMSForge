# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Small ctypes boundary around the ngspice shared-library API."""

from __future__ import annotations
from amsforge.performance.collect import measured, current_collector

import ctypes
from dataclasses import dataclass
from functools import lru_cache
import math
from pathlib import Path
import threading
from typing import Callable, Mapping


class NgspiceLibraryError(RuntimeError):
    """A shared-library, callback, command, or solver control failure."""


class CVecValues(ctypes.Structure):
    _fields_ = [
        ("name", ctypes.c_char_p),
        ("creal", ctypes.c_double),
        ("cimag", ctypes.c_double),
        ("is_scale", ctypes.c_bool),
        ("is_complex", ctypes.c_bool),
    ]


class CVecValuesAll(ctypes.Structure):
    _fields_ = [
        ("veccount", ctypes.c_int),
        ("vecindex", ctypes.c_int),
        ("vecsa", ctypes.POINTER(ctypes.POINTER(CVecValues))),
    ]


class CVecInfo(ctypes.Structure):
    _fields_ = [
        ("number", ctypes.c_int),
        ("vecname", ctypes.c_char_p),
        ("is_real", ctypes.c_bool),
        ("pdvec", ctypes.c_void_p),
        ("pdvecscale", ctypes.c_void_p),
    ]


class CVecInfoAll(ctypes.Structure):
    _fields_ = [
        ("name", ctypes.c_char_p),
        ("title", ctypes.c_char_p),
        ("date", ctypes.c_char_p),
        ("type", ctypes.c_char_p),
        ("veccount", ctypes.c_int),
        ("vecs", ctypes.POINTER(ctypes.POINTER(CVecInfo))),
    ]


SendChar = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p)
SendStat = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p)
ControlledExit = ctypes.CFUNCTYPE(
    ctypes.c_int, ctypes.c_int, ctypes.c_bool, ctypes.c_bool, ctypes.c_int, ctypes.c_void_p,
)
SendData = ctypes.CFUNCTYPE(
    ctypes.c_int, ctypes.POINTER(CVecValuesAll), ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
)
SendInitData = ctypes.CFUNCTYPE(
    ctypes.c_int, ctypes.POINTER(CVecInfoAll), ctypes.c_int, ctypes.c_void_p,
)
BGThreadRunning = ctypes.CFUNCTYPE(
    ctypes.c_int, ctypes.c_bool, ctypes.c_int, ctypes.c_void_p,
)
GetVSRCData = ctypes.CFUNCTYPE(
    ctypes.c_int, ctypes.POINTER(ctypes.c_double), ctypes.c_double,
    ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p,
)
GetISRCData = GetVSRCData
GetSyncData = ctypes.CFUNCTYPE(
    ctypes.c_int, ctypes.c_double, ctypes.POINTER(ctypes.c_double), ctypes.c_double,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
)


def _decode(value: bytes | None) -> str:
    if value is None:
        return ""
    return value.decode("utf-8", errors="replace")


@lru_cache(maxsize=256)
def _vector_metadata(raw_name: bytes | None) -> tuple[str, str, bool]:
    """Cache copied names only; never retain native pointers or numeric values."""
    name = _decode(raw_name)
    normalized = name.casefold()
    is_time = normalized == "time"
    if not normalized.startswith(("v(", "i(")):
        normalized = f"v({normalized})"
    return name, normalized, is_time


@lru_cache(maxsize=256)
def _source_metadata(raw_name: bytes | None) -> tuple[str, str]:
    name = _decode(raw_name)
    return name, name.casefold()


@dataclass(frozen=True, slots=True)
class SharedCallbacks:
    """Python-side sinks invoked after callback payloads have been copied."""

    on_message: Callable[[str], None] = lambda text: None
    on_status: Callable[[str, int], None] = lambda text, percent: None
    on_init_data: Callable[[tuple[str, ...]], None] = lambda names: None
    on_data: Callable[[float, Mapping[str, float]], None] = lambda time_value, vectors: None
    on_sync: Callable[[float, float, float, int, int, int], float | None] = (
        lambda actual, delta, old_delta, redostep, ident, location: None
    )
    observation_names: frozenset[str] | None = None


@dataclass(frozen=True, slots=True)
class ExternalSourceBinding:
    """Value provider for one ngspice EXTERNAL voltage or current source."""

    source_name: str
    source_kind: str
    value_at: Callable[[float], int | float]

    def __post_init__(self) -> None:
        if not isinstance(self.source_name, str) or not self.source_name:
            raise ValueError("external source name must be a nonempty string")
        if self.source_kind not in ("voltage", "current"):
            raise ValueError("external source kind must be voltage or current")
        if not callable(self.value_at):
            raise TypeError("external source value_at must be callable")


@dataclass(frozen=True, slots=True)
class StopReason:
    """Status captured when ngspice leaves its background run."""

    exit_status: int | None
    messages: tuple[str, ...]


class NgspiceSharedLibrary:
    """Own one ngspice library instance and its C callback lifetimes."""

    def __init__(self, library_path: Path, library: ctypes.CDLL, callbacks: SharedCallbacks) -> None:
        self._performance_collector = current_collector()
        self.library_path = library_path
        self._library = library
        self._callbacks = callbacks
        self._condition = threading.Condition()
        self._running = False
        self._launch_pending = False
        self._closed = False
        self._exit_status: int | None = None
        self._exit_notified = False
        self._messages: list[str] = []
        self._message_limit=None
        self._command_messages: list[str] | None = None
        self._callback_errors: list[BaseException] = []
        self._sources: dict[tuple[str, str], ExternalSourceBinding] = {}
        self._sync_ident = ctypes.c_int(0)
        self._c_callbacks = ()
        self._install_abi()

    @classmethod
    def load(cls, path: Path, *, callbacks: SharedCallbacks) -> NgspiceSharedLibrary:
        if not isinstance(path, (Path, str)) or not str(path):
            raise NgspiceLibraryError("ngspice shared-library path is empty or invalid")
        library_path = Path(path)
        try:
            library = ctypes.CDLL(str(library_path))
        except OSError as exc:
            raise NgspiceLibraryError(
                f"cannot load ngspice shared library {library_path}: {exc}"
            ) from exc
        try:
            return cls(library_path, library, callbacks)
        except (AttributeError, OSError, TypeError) as exc:
            raise NgspiceLibraryError(
                f"incompatible ngspice shared library {library_path}: {exc}"
            ) from exc

    def _install_abi(self) -> None:
        required = (
            "ngSpice_Init", "ngSpice_Init_Sync", "ngSpice_Command",
            "ngSpice_Circ", "ngSpice_running",
        )
        for name in required:
            function = getattr(self._library, name)
            if not callable(function):
                raise TypeError(f"required symbol {name} is not callable")

        self._breakpoint_function=getattr(self._library,"ngSpice_SetBkpt",None)
        if self._breakpoint_function is not None:
            if not callable(self._breakpoint_function):raise TypeError("ngSpice_SetBkpt must be callable")
            self._breakpoint_function.argtypes=[ctypes.c_double]
            self._breakpoint_function.restype=ctypes.c_bool

        self._discontinuity_function = getattr(self._library, "ngSpice_NotifyExternalDiscontinuity", None)
        if self._discontinuity_function is not None:
            if not callable(self._discontinuity_function):
                raise TypeError("ngSpice_NotifyExternalDiscontinuity must be callable")
            self._discontinuity_function.argtypes = []
            self._discontinuity_function.restype = ctypes.c_bool

        self._clear_crossings = getattr(self._library, "ngSpice_ClearCrossings", None)
        self._add_crossing = getattr(self._library, "ngSpice_AddCrossing", None)
        for function, arguments in ((self._clear_crossings, []),
                (self._add_crossing, [ctypes.c_char_p, ctypes.c_double, ctypes.c_int, ctypes.c_double])):
            if function is not None:
                if not callable(function):
                    raise TypeError("native crossing function must be callable")
                function.argtypes = arguments
                function.restype = ctypes.c_bool

        self._clear_source_crossings = getattr(self._library, "ngSpice_ClearSourceCrossings", None)
        self._add_source_crossing = getattr(self._library, "ngSpice_AddSourceCrossing", None)
        for function, arguments in ((self._clear_source_crossings, []),
                (self._add_source_crossing, [ctypes.c_char_p, ctypes.c_double, ctypes.c_int, ctypes.c_double])):
            if function is not None:
                if not callable(function):raise TypeError("native source crossing function must be callable")
                function.argtypes=arguments
                function.restype=ctypes.c_bool

        init = self._library.ngSpice_Init
        init.argtypes = [SendChar, SendStat, ControlledExit, SendData, SendInitData,
                         BGThreadRunning, ctypes.c_void_p]
        init.restype = ctypes.c_int
        init_sync = self._library.ngSpice_Init_Sync
        init_sync.argtypes = [GetVSRCData, GetISRCData, GetSyncData,
                              ctypes.POINTER(ctypes.c_int), ctypes.c_void_p]
        init_sync.restype = ctypes.c_int
        command = self._library.ngSpice_Command
        command.argtypes = [ctypes.c_char_p]
        command.restype = ctypes.c_int
        circuit = self._library.ngSpice_Circ
        circuit.argtypes = [ctypes.POINTER(ctypes.c_char_p)]
        circuit.restype = ctypes.c_int
        running = self._library.ngSpice_running
        running.argtypes = []
        running.restype = ctypes.c_bool

        callbacks = (
            SendChar(self._on_message),
            SendStat(self._on_status),
            ControlledExit(self._on_exit),
            SendData(self._on_data),
            SendInitData(self._on_init_data),
            BGThreadRunning(self._on_thread_running),
            GetVSRCData(self._on_vsrc),
            GetISRCData(self._on_isrc),
            GetSyncData(self._on_sync),
        )
        self._c_callbacks = callbacks
        result = init(*callbacks[:6], None)
        if result != 0:
            raise NgspiceLibraryError(f"ngSpice_Init failed with status {result}")
        result = init_sync(callbacks[6], callbacks[7], callbacks[8],
                           ctypes.byref(self._sync_ident), None)
        if result != 0:
            raise NgspiceLibraryError(f"ngSpice_Init_Sync failed with status {result}")

    def _capture_error(self, error: BaseException) -> None:
        with self._condition:
            self._callback_errors.append(error)
            self._condition.notify_all()

    def _invoke(self, callback: Callable, *args) -> None:
        try:
            callback(*args)
        except BaseException as exc:
            self._capture_error(exc)

    @measured('callback.message', owner=True)
    def _on_message(self, message: bytes | None, ident: int, user_data) -> int:
        text = _decode(message)
        with self._condition:
            self._messages.append(text)
            if self._command_messages is not None:
                self._command_messages.append(text)
            if self._message_limit is not None:
                del self._messages[:-self._message_limit]
        self._invoke(self._callbacks.on_message, text)
        return 0

    @measured('callback.status', owner=True)
    def _on_status(self, status: bytes | None, percent: int, user_data) -> int:
        self._invoke(self._callbacks.on_status, _decode(status), int(percent))
        return 0

    @measured('callback.exit', owner=True)
    def _on_exit(self, status: int, immediate: bool, exit_on_quit: bool,
                 ident: int, user_data) -> int:
        with self._condition:
            self._exit_notified = True
            if int(status) != 0:
                self._exit_status = int(status)
            self._condition.notify_all()
        return 0

    @measured('callback.init_data', owner=True)
    def _on_init_data(self, data_pointer, ident: int, user_data) -> int:
        try:
            data = data_pointer.contents
            if data.veccount < 0 or data.veccount > 100_000:
                raise NgspiceLibraryError("ngspice returned an invalid vector count")
            names = tuple(
                _decode(data.vecs[index].contents.vecname)
                for index in range(data.veccount)
            )
            self._invoke(self._callbacks.on_init_data, names)
        except BaseException as exc:
            self._capture_error(exc)
        return 0

    @measured('callback.data', owner=True)
    def _on_data(self, data_pointer, vector_count: int, ident: int, user_data) -> int:
        try:
            data = data_pointer.contents
            count = int(data.veccount)
            if count < 0 or count > 100_000 or vector_count < 0 or vector_count > count:
                raise NgspiceLibraryError("ngspice returned an invalid data vector count")
            time_value: float | None = None
            vectors: dict[str, float] = {}
            for index in range(vector_count):
                item = data.vecsa[index].contents
                name, normalized, named_time = _vector_metadata(item.name)
                is_time = item.is_scale or named_time
                selected = self._callbacks.observation_names
                if not is_time and selected is not None and normalized not in selected:
                    continue
                value = float(item.creal)
                if not math.isfinite(value):
                    raise NgspiceLibraryError(f"ngspice returned a non-finite vector {name}")
                if is_time:
                    time_value = value
                else:
                    vectors[name] = value
            if time_value is None:
                raise NgspiceLibraryError("ngspice data callback omitted the time scale")
            self._invoke(self._callbacks.on_data, time_value, vectors)
        except BaseException as exc:
            self._capture_error(exc)
        return 0

    @measured('callback.thread_running', owner=True)
    def _on_thread_running(self, exited: bool, ident: int, user_data) -> int:
        with self._condition:
            # BGThreadRunning reports fl_exited, not the running state.
            self._launch_pending = False
            self._running = not bool(exited)
            self._condition.notify_all()
        return 0

    def _source_value(self, kind: str, output_pointer, actual_time: float,
                      source_name: bytes | None) -> int:
        name, normalized = _source_metadata(source_name)
        binding = self._sources.get((kind, normalized))
        try:
            if binding is None:
                raise NgspiceLibraryError(f"unregistered external {kind} source {name!r}")
            value = binding.value_at(float(actual_time))
            if type(value) not in (int, float) or not math.isfinite(value):
                raise NgspiceLibraryError(
                    f"external source {name!r} returned a non-finite real value"
                )
            output_pointer[0] = float(value)
        except BaseException as exc:
            self._capture_error(exc)
            output_pointer[0] = 0.0
        return 0

    @measured('callback.vsrc', owner=True)
    def _on_vsrc(self, output_pointer, actual_time: float, source_name: bytes | None,
                 ident: int, user_data) -> int:
        return self._source_value("voltage", output_pointer, actual_time, source_name)

    @measured('callback.isrc', owner=True)
    def _on_isrc(self, output_pointer, actual_time: float, source_name: bytes | None,
                 ident: int, user_data) -> int:
        return self._source_value("current", output_pointer, actual_time, source_name)

    @measured('callback.sync', owner=True)
    def _on_sync(self, actual_time: float, delta_pointer, old_delta: float,
                 redostep: int, ident: int, location: int, user_data) -> int:
        try:
            actual = float(actual_time)
            delta = float(delta_pointer[0])
            old = float(old_delta)
            requested = self._callbacks.on_sync(
                actual, delta, old, int(redostep), int(ident), int(location),
            )
            if requested is not None:
                requested = float(requested)
                if not math.isfinite(requested) or requested <= 0:
                    raise NgspiceLibraryError("sync callback returned an invalid time step")
                delta_pointer[0] = requested
        except BaseException as exc:
            self._capture_error(exc)
        return 0

    def set_breakpoint(self,time: float) -> None:
        """Force acceptance of a future transient time while the solver is paused."""
        if self._breakpoint_function is None:
            raise NgspiceLibraryError("ngspice forced-breakpoint capability is unavailable")
        if type(time) not in (int,float) or not math.isfinite(time) or time<=0:
            raise NgspiceLibraryError("breakpoint time must be finite and positive")
        with self._condition:
            if self._closed or self._launch_pending or self._running:
                raise NgspiceLibraryError("breakpoints require an open paused ngspice library")
            if not self._breakpoint_function(float(time)):
                raise NgspiceLibraryError("ngspice rejected the forced breakpoint")

    def limit_messages(self,count: int) -> None:
        """Bound retained diagnostics when the caller streams complete messages."""
        if type(count) is not int or count<=0:raise ValueError("message limit must be positive")
        with self._condition:
            self._message_limit=count
            del self._messages[:-count]

    def configure_crossings(self, records: tuple[tuple[str, float, int, float], ...]) -> None:
        """Validate a whole monitor batch before replacing native registrations."""
        if type(records) is not tuple or len(records) > 64:
            raise NgspiceLibraryError("invalid native crossing batch")
        encoded = []
        for record in records:
            if type(record) is not tuple or len(record) != 4:
                raise NgspiceLibraryError("invalid native crossing record")
            node, threshold, direction, resolution = record
            if (type(node) is not str or not node or '\0' in node or
                    type(threshold) not in (int, float) or not math.isfinite(threshold) or
                    type(direction) is not int or direction not in (-1, 1) or
                    type(resolution) not in (int, float) or not math.isfinite(resolution) or resolution <= 0):
                raise NgspiceLibraryError("invalid native crossing setting")
            try:
                name = node.encode('utf-8')
            except UnicodeError as exc:
                raise NgspiceLibraryError("invalid native crossing node") from exc
            encoded.append((name, float(threshold), direction, float(resolution)))
        with self._condition:
            if self._closed or self._launch_pending or self._running or self._library.ngSpice_running():
                raise NgspiceLibraryError("crossing registration requires a paused open library")
            if self._clear_crossings is None or self._add_crossing is None:
                raise NgspiceLibraryError("native crossing refinement capability is unavailable")
            if not self._clear_crossings():
                raise NgspiceLibraryError("native crossing monitor clear failed")
            for record in encoded:
                if not self._add_crossing(*record):
                    self._clear_crossings()
                    raise NgspiceLibraryError("native crossing monitor registration failed")
        self._raise_callback_error()

    def configure_source_crossings(self, records: tuple[tuple[str, float, int, float], ...]) -> None:
        """Validate a whole monitor batch before replacing native registrations."""
        if type(records) is not tuple or len(records) > 64:
            raise NgspiceLibraryError("invalid native source crossing batch")
        encoded = []
        for record in records:
            if type(record) is not tuple or len(record) != 4:
                raise NgspiceLibraryError("invalid native source crossing record")
            node, threshold, direction, resolution = record
            if (type(node) is not str or not node or '\0' in node or
                    type(threshold) not in (int, float) or not math.isfinite(threshold) or
                    type(direction) is not int or direction not in (-1, 0, 1) or
                    type(resolution) not in (int, float) or not math.isfinite(resolution) or resolution <= 0):
                raise NgspiceLibraryError("invalid native source crossing setting")
            try:
                name = node.encode('utf-8')
            except UnicodeError as exc:
                raise NgspiceLibraryError("invalid native source crossing node") from exc
            encoded.append((name, float(threshold), direction, float(resolution)))
        with self._condition:
            if self._closed or self._launch_pending or self._running or self._library.ngSpice_running():
                raise NgspiceLibraryError("crossing registration requires a paused open library")
            if self._clear_source_crossings is None or self._add_source_crossing is None:
                raise NgspiceLibraryError("native source crossing refinement capability is unavailable")
            if not self._clear_source_crossings():
                raise NgspiceLibraryError("native source crossing monitor clear failed")
            for record in encoded:
                if not self._add_source_crossing(*record):
                    self._clear_source_crossings()
                    raise NgspiceLibraryError("native source crossing monitor registration failed")
        self._raise_callback_error()

    def notify_external_discontinuity(self) -> None:
        """Request first-order startup while preserving accepted native state."""
        with self._condition:
            if self._closed or self._launch_pending or self._running or self._library.ngSpice_running():
                raise NgspiceLibraryError("discontinuity notification requires paused ngspice")
            if self._discontinuity_function is None:
                raise NgspiceLibraryError("ngspice discontinuity capability is unavailable")
            if not self._discontinuity_function():
                raise NgspiceLibraryError("ngspice rejected discontinuity notification")
        self._raise_callback_error()

    def register_external_sources(self, sources: tuple[ExternalSourceBinding, ...]) -> None:
        if self._closed:
            raise NgspiceLibraryError("ngspice shared library is closed")
        bindings = tuple(sources)
        if not all(isinstance(item, ExternalSourceBinding) for item in bindings):
            raise TypeError("sources must contain ExternalSourceBinding values")
        keys = [(item.source_kind, item.source_name.casefold()) for item in bindings]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate external source binding")
        self._sources = dict(zip(keys, bindings, strict=True))

    def load_deck(self, deck: Path) -> None:
        if self._closed:
            raise NgspiceLibraryError("ngspice shared library is closed")
        try:
            source = Path(deck).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise NgspiceLibraryError(f"cannot read ngspice deck {deck}: {exc}") from exc
        lines = source.splitlines()
        if not lines or not any(line.strip().casefold() == ".end" for line in lines):
            raise NgspiceLibraryError("ngspice deck must contain an .end card")
        encoded = [line.encode("utf-8") for line in lines]
        circuit = (ctypes.c_char_p * (len(encoded) + 1))(*encoded, None)
        result = self._library.ngSpice_Circ(circuit)
        if result != 0:
            raise NgspiceLibraryError(f"ngSpice_Circ failed with status {result}")
        self._raise_callback_error()

    @measured('native.call')
    def command(self, text: str) -> None:
        if self._closed:
            raise NgspiceLibraryError("ngspice shared library is closed")
        if not isinstance(text, str) or not text or "\x00" in text:
            raise ValueError("ngspice command must be nonempty text without NUL")
        tokens = text.split()
        launches_background = bool(tokens) and tokens[0].casefold() in ("bg_run", "bg_resume")
        if launches_background:
            with self._condition:
                if self._launch_pending or self._running or self._library.ngSpice_running():
                    raise NgspiceLibraryError("ngspice background run is already active")
                self._launch_pending = True
        try:
            result = self._library.ngSpice_Command(text.encode("utf-8"))
        except BaseException:
            if launches_background:
                with self._condition:
                    self._launch_pending = False
                    self._condition.notify_all()
            raise
        if result != 0 and launches_background:
            with self._condition:
                self._launch_pending = False
                self._condition.notify_all()
        if result != 0:
            with self._condition:
                diagnostic = next(
                    (message for message in reversed(self._messages) if message.strip()),
                    "",
                )
            detail = f"; ngspice: {diagnostic}" if diagnostic else ""
            raise NgspiceLibraryError(
                f"ngSpice_Command failed with status {result}: {text}{detail}"
            )
        self._raise_callback_error()

    def command_messages(self, text: str) -> tuple[str, ...]:
        """Capture one synchronous command response independently of log tails."""
        with self._condition:
            if self._closed:
                raise NgspiceLibraryError('ngspice shared library is closed')
            if self._launch_pending or self._running or self._library.ngSpice_running():
                raise NgspiceLibraryError('cannot capture options while ngspice is running')
            if self._command_messages is not None:
                raise NgspiceLibraryError('nested native command capture is unsupported')
            self._command_messages = []
        try:
            self.command(text)
            with self._condition:
                return tuple(self._command_messages)
        finally:
            with self._condition:
                self._command_messages = None

    def clear_command_history(self) -> None:
        """Release completed frontend commands without resetting the circuit."""
        if self._closed:
            raise NgspiceLibraryError("ngspice shared library is closed")
        if self._launch_pending or self._running or self._library.ngSpice_running():
            raise NgspiceLibraryError("cannot clear commands while ngspice is running")
        result = self._library.ngSpice_Command(None)
        if result != 0:
            raise NgspiceLibraryError(f"ngSpice_Command history clear failed with status {result}")
        self._raise_callback_error()

    def _raise_callback_error(self) -> None:
        with self._condition:
            if self._callback_errors:
                error = self._callback_errors.pop(0)
                raise NgspiceLibraryError(f"ngspice callback failed: {error}") from error
            if self._exit_status not in (None, 0):
                raise NgspiceLibraryError(f"ngspice exited with status {self._exit_status}")

    def wait_until_stopped(self, timeout_seconds: float) -> StopReason:
        if type(timeout_seconds) not in (int, float) or not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be a finite positive number")
        with self._condition:
            stopped = self._condition.wait_for(lambda: not self._launch_pending and not self._running, timeout_seconds)
        if not stopped:
            self.command("bg_halt")
            with self._condition:
                stopped = self._condition.wait_for(lambda: not self._launch_pending and not self._running, 1.0)
            if not stopped:
                raise TimeoutError("ngspice background thread did not halt after timeout")
            raise TimeoutError("ngspice background run exceeded its wall-clock timeout")
        self._raise_callback_error()
        with self._condition:
            return StopReason(self._exit_status, tuple(self._messages))

    def close(self) -> None:
        if self._closed:
            return
        with self._condition:
            started = self._condition.wait_for(lambda: not self._launch_pending, 1.0)
        if not started:
            raise TimeoutError("ngspice background thread did not start during close")
        if self._running or bool(self._library.ngSpice_running()):
            self.command("bg_halt")
            with self._condition:
                stopped = self._condition.wait_for(lambda: not self._launch_pending and not self._running, 1.0)
            if not stopped or bool(self._library.ngSpice_running()):
                raise TimeoutError("ngspice background thread did not stop during close")
        result = self._library.ngSpice_Command(b"quit")
        if result != 0 and not self._exit_notified:
            raise NgspiceLibraryError(f"ngSpice_Command failed with status {result}: quit")
        self._closed = True
        with self._condition:
            self._condition.notify_all()

    def __enter__(self) -> NgspiceSharedLibrary:
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    @property
    def messages(self) -> tuple[str, ...]:
        with self._condition:
            return tuple(self._messages)

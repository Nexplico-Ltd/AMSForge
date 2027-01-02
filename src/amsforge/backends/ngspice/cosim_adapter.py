# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""ngspice implementation of the backend-neutral analog adapter contract."""

from __future__ import annotations
from amsforge.performance.collect import measured

from fractions import Fraction
from functools import lru_cache
import math
import copy
from pathlib import Path
import re
import tempfile
import threading
from typing import Callable

from amsforge.runtime.cosim_contracts import (
    A2DBinding, A2DNotification, AnalogArrival, CosimError, D2ABinding,
    D2AUpdate,
)

from amsforge.runtime.sampled_voltage import SampledRealBinding, SampledRealValue
from amsforge.runtime.physical_time import time_record
from .cosim_config import A2DSchmittState, NgspiceCosimConfig
from .shared import (
    ExternalSourceBinding, NgspiceLibraryError, NgspiceSharedLibrary,
    SharedCallbacks,
)

from .storage import verify_storage_capability
from .source_cross import SourceCrossMonitorSet, verify_source_cross_capability
from .runtime_deck import prepare_runtime_deck,source_cross_stop_seconds
from .solver_evidence import parse_solver_readback
from .discontinuity import verify_discontinuity_capability
from .crossing import CROSSING_RESOLUTION, crossing_endpoint, verify_crossing_capability


_NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")


class NgspiceAnalogAdapter:
    """Drive one loaded ngspice transient analysis through M3.1's adapter API."""

    @measured('setup')
    def __init__(
        self, deck: Path, config: NgspiceCosimConfig, *,
        library_factory: Callable[..., NgspiceSharedLibrary] = NgspiceSharedLibrary.load,
        model_path: Path | None = None,
        observation_sink=None, message_sink=None, observation_nodes: tuple[str,...] = (), cross_sink=None,
        on_probe_observation=None, probe_bindings=(),
        bounded_callbacks=False,
    ) -> None:
        if not isinstance(config, NgspiceCosimConfig):
            raise TypeError("config must be an NgspiceCosimConfig")
        self.deck = Path(deck)
        self.model_path = Path(model_path).resolve() if model_path is not None else None
        self.config = config
        from .probe_recording import VoltageRecordingBinding
        if (type(probe_bindings) is not tuple or any(not isinstance(b, VoltageRecordingBinding) for b in probe_bindings)
                or len({b.key for b in probe_bindings}) != len(probe_bindings)
                or bool(probe_bindings) != (on_probe_observation is not None)
                or on_probe_observation is not None and not callable(on_probe_observation)):
            raise ValueError('Probe capture requires immutable bindings and a callback.')
        self._probe_bindings = probe_bindings
        if type(bounded_callbacks) is not bool:
            raise ValueError('bounded_callbacks must be boolean')
        self._bounded_callbacks = bounded_callbacks or on_probe_observation is not None
        self._on_probe_observation = on_probe_observation
        self._probe_sequence = 0
        self._last_native_time_hex = None
        self._probe_capture_ready = False
        self._flushed_time = None
        self._flushed_notifications = ()
        self._flushed_cross = ()
        self._observation_sink=observation_sink
        self._message_sink=message_sink
        self._retained_keys=({f"v({node})".casefold() for node in observation_nodes}
                             | {f"v({b.node})".casefold() for b in probe_bindings}
                             | {f"v({s.node})".casefold() for s in config.a2d+config.sampled_real+config.cross}) if observation_sink is not None or self._bounded_callbacks else None
        self._library_factory = library_factory
        self._library = None
        self._storage_capability = None
        self._discontinuity_capability = None
        self._discontinuity_library_path = None
        self._integrated_source_values = {}
        self._storage_library_path = None
        self._crossing_library_path = None
        self._crossing_refinement_evidence = None
        self._source_cross = SourceCrossMonitorSet(config.cross)
        self._cross_bindings = ()
        self._cross_sink = cross_sink
        self._cross_notification_history = []
        self._source_cross_baseline = None
        self._source_cross_capability = None
        self._source_cross_manifest_bytes = None
        self._cross_pending = ()
        self._cross_observation_id = 0
        self._cross_callback_record = None
        self._source_deck_stop = None
        self._runtime_deck_bytes = None
        self._solver_readback_bytes = None
        self._solver_observed_options = None
        self._a2d: tuple[A2DBinding, ...] = ()
        self._d2a: tuple[D2ABinding, ...] = ()
        self._sample_bindings=()
        self._arrival_time=None
        self._arrival_values={}
        self._accepted_values={}
        self._accepted_time=None
        self._states: dict[str, A2DSchmittState] = {}
        self._samples: list[tuple[Fraction, dict[str, float]]] = []
        self._sample_history: list[tuple[Fraction, dict[str, float]]] = []
        self._vectors: set[str] = set()
        self._last_time = Fraction(0)
        self._sync_limit: Fraction | None = None
        self._last_values: dict[str, float] = {}
        self._initial_values: dict[str, float] = {}
        self._source_values: dict[str, float] = {}
        self._ideal_source_nodes = {}
        self._lock = threading.RLock()
        self._terminal = False
        self._initialized = False
        self._closed = False

    @property
    def _sync_limit(self) -> Fraction | None:
        return self._sync_limit_value

    @_sync_limit.setter
    def _sync_limit(self, limit: Fraction | None) -> None:
        self._sync_limit_value = limit
        self._sync_limit_float = float(limit) if limit is not None else None

    def configure_cross_events(self, bindings) -> None:
        from amsforge.runtime.cross_events import CrossBinding
        if self._initialized or self._terminal:raise CosimError('cross endpoints must be configured before initialization')
        if type(bindings) is not tuple or any(not isinstance(b,CrossBinding) for b in bindings):
            raise CosimError('cross bindings must be immutable')
        expected=tuple(CrossBinding(c.monitor_id,c.body_id,c.direction,c.span) for c in self.config.cross)
        if bindings!=expected:raise CosimError('cross bindings differ from native source inventory')
        self._cross_bindings=bindings

    def _cross_voltages(self, values):
        return {c.node.casefold():values.get(f'v({c.node})'.casefold()) for c in self.config.cross}

    def configure_samples(self,bindings: tuple[SampledRealBinding,...]) -> None:
        if self._initialized or self._terminal:
            raise CosimError("sample endpoints must be configured before initialization")
        if not isinstance(bindings,tuple) or any(not isinstance(b,SampledRealBinding) for b in bindings):
            raise CosimError("sample bindings must be an immutable tuple")
        if len({b.id for b in bindings})!=len(bindings) or len({b.channel for b in bindings})!=len(bindings):
            raise CosimError("duplicate sample binding identity")
        if {b.channel for b in bindings}!={s.channel for s in self.config.sampled_real}:
            raise CosimError("sample bindings and ngspice endpoints do not match")
        self._sample_bindings=bindings

    def _accept_arrival(self,time: Fraction) -> None:
        self._arrival_time=time
        self._arrival_values=dict(self._accepted_values)

    def sample_at(self,time: Fraction) -> tuple[SampledRealValue,...]:
        self._ensure_active()
        if not isinstance(time,Fraction) or time!=self._arrival_time:
            raise CosimError("sample time must match accepted arrival",time=time)
        nodes={s.channel:s.node for s in self.config.sampled_real}
        result=[]
        for binding in self._sample_bindings:
            key=f"v({nodes[binding.channel]})".casefold()
            value=self._arrival_values.get(key)
            if type(value) is not float or not math.isfinite(value):
                raise CosimError("missing or nonfinite arrival voltage vector",time=time,bridge_ids=(binding.id,))
            result.append(SampledRealValue(binding.id,value))
        return tuple(result)

    def _close_quietly(self) -> None:
        if self._library is not None and not self._closed:
            try:
                self._library.close()
            except Exception:
                pass
            self._closed = True

    def _on_init_data(self, names: tuple[str, ...]) -> None:
        self._vectors.update(self._vector_name(name) for name in names)

    @staticmethod
    @lru_cache(maxsize=256)
    def _vector_name(name: str) -> str:
        normalized = name.casefold()
        if normalized == "time" or normalized.startswith(("v(", "i(")):
            return normalized
        return f"v({normalized})"

    def _on_data(self, time_value: float, vectors) -> None:
        if type(time_value) not in (int, float) or not math.isfinite(time_value):
            raise NgspiceLibraryError("ngspice returned a non-finite time")
        native_time = float(time_value)
        limit = self._sync_limit
        if limit is not None and native_time == self._sync_limit_float:
            # A forced rational endpoint is represented by its nearest native
            # double. Preserve that endpoint's identity even when it crosses
            # an A2D threshold; do not group neighboring native timestamps.
            time = limit
        else:
            time = Fraction.from_float(native_time)
        retained = self._retained_keys
        copied = {}
        for name, value in vectors.items():
            key = self._vector_name(str(name))
            if retained is None or key in retained:
                copied[key] = float(value)
        if self._retained_keys is not None and self._retained_keys - copied.keys():
            raise NgspiceLibraryError("ngspice returned missing configured observed vectors")
        if any(not math.isfinite(value) for value in copied.values()):
            raise NgspiceLibraryError("ngspice returned a non-finite observed vector")
        with self._lock:
            if self._terminal or self._closed:
                return
            if time < self._last_time:
                # Preserve the existing monotone observation contract. Native
                # output callbacks alone do not identify a rejected trial;
                # the origin of earlier-time records requires separate tracing.
                return
            if self._flushed_time is not None and time > self._flushed_time:
                raise CosimError('ngspice advanced beyond the earliest A2D crossing', time=time)
            self._last_time = time
            self._last_native_time_hex = native_time.hex()
            self._last_values.update(copied)
            if time == 0:
                self._initial_values.update(copied)
            self._samples.append((time, copied))
            if self._observation_sink is None and not self._bounded_callbacks:self._sample_history.append((time,copied))
            elif self._observation_sink is not None:
                self._observation_sink.append({"time":time_record(time),"voltages":copied})
            if self._on_probe_observation is not None:
                if not self._probe_capture_ready:
                    raise CosimError('Native probe capture has no qualified raw callback contract.')
                from amsforge.runtime.observation import AnalogObservation
                for binding in self._probe_bindings:
                    self._on_probe_observation(AnalogObservation(binding.key, copied[f'v({binding.node})'.casefold()],
                        native_time.hex(), 'accepted_analog', evidence=(('native_observation', self._probe_sequence),
                        ('native_contract', 'raw-CKTdump-after-accept-v1'))))
                self._probe_sequence += 1
            if self._bounded_callbacks and len(self._samples) >= 1024:
                arrival, notes = self._consume_batch(initial=not self._initialized)
                if notes or self._cross_pending:
                    self._flushed_time = arrival
                    self._flushed_notifications += notes
                    self._flushed_cross += self._cross_pending
                    if len(self._flushed_notifications) + len(self._flushed_cross) > 2 * max(1, len(self.config.a2d) + len(self.config.cross)):
                        raise CosimError('Native pending observation limit exceeded.')

    def _make_library(self):
        callbacks = SharedCallbacks(on_init_data=self._on_init_data, on_data=self._on_data,
            on_sync=self._limit_sync_step,
            observation_names=frozenset(self._retained_keys) if self._retained_keys is not None else None,
            on_message=(lambda text:self._message_sink.append({"message":text})) if self._message_sink is not None else (lambda text:None))
        path = self._storage_library_path or self._discontinuity_library_path or self._crossing_library_path or self.config.library_path or Path("libngspice.so")
        try:
            return self._library_factory(path, callbacks=callbacks)
        except Exception as exc:
            raise CosimError(f"cannot initialize ngspice shared library: {exc}") from exc

    def _configure_native_before_load(self) -> None:
        """Allow a supervised worker to set native policy before circuit setup."""

    def _limit_sync_step(self, actual: float, delta: float, old_delta: float,
                         redostep: int, ident: int, location: int) -> float | None:
        """Keep ngspice's next accepted point at or before the active stop time."""
        limit = self._sync_limit_float
        if limit is None or location != 0:
            return None
        remaining = limit - actual
        if remaining > 0 and delta > remaining:
            return remaining
        return None

    def _validate_deck(self, a2d: tuple[A2DBinding, ...], d2a: tuple[D2ABinding, ...]):
        try:
            text = self.deck.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise CosimError(f"cannot read ngspice deck {self.deck}: {exc}") from exc
        lines = [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("*")]
        if not any(line.casefold() == ".end" for line in lines):
            raise CosimError("ngspice deck must contain an .end card")
        tran_lines = [line for line in lines if line.casefold().startswith(".tran ")]
        if len(tran_lines) != 1:
            raise CosimError("ngspice deck must define one transient .tran analysis")
        if any(line.casefold() in (".control", ".endc") for line in lines):
            raise CosimError("ngspice deck control sections are not supported by the adapter")
        configured_ids = {item.bridge_id for item in self.config.a2d}
        binding_ids = {item.id for item in a2d}
        if configured_ids != binding_ids:
            missing = tuple(sorted(configured_ids ^ binding_ids))
            raise CosimError("ngspice A2D configuration and bindings do not match", bridge_ids=missing)
        configured_channels = {item.channel for item in self.config.d2a}
        binding_channels = {item.channel for item in d2a}
        if configured_channels != binding_channels:
            missing = tuple(sorted(configured_channels ^ binding_channels))
            raise CosimError("ngspice D2A configuration and bindings do not match", bridge_ids=tuple(
                binding.id for binding in d2a if binding.channel in missing
            ))

        if (self.config.cross or any(s.observation!='capacitor_state' for s in self.config.a2d)) and any(
                line.split()[0].casefold() in {'.include','.inc','.lib','.subckt','.ends','.if','.elseif','.else','.endif'}
                for line in lines):
            raise CosimError('explicit observation topology requires a flat, self-contained deck')
        source_records: dict[tuple[str, str], float] = {}
        external_nodes: set[str] = set()
        model_state_nodes={node.casefold() for node in self.config.capacitor_state_nodes}
        capacitor_nodes: set[str] = set(model_state_nodes)
        if capacitor_nodes and self.model_path is None:
            raise CosimError("model-derived capacitor-state nodes require a compiled model")
        if model_state_nodes:
            model_nodes={token.casefold() for line in lines if line.split()[0].casefold()=="n1"
                         and line.split()[-1].casefold()=="af_instance" for token in line.split()[1:-1]}
            if not model_state_nodes<=model_nodes:
                raise CosimError("model-derived capacitor-state node is absent from bound N1 instance")
        for line in lines:
            tokens = line.split()
            if tokens[0][0].casefold() == "c" and len(tokens) >= 4:
                capacitor_nodes.update(token.casefold() for token in tokens[1:3])
            if len(tokens) < 5 or tokens[0][0].casefold() not in ("v", "i"):
                continue
            kind = "voltage" if tokens[0][0].casefold() == "v" else "current"
            source_name = tokens[0]
            if not any(token.casefold() == "external" for token in tokens[3:]):
                continue
            external_nodes.update(token.casefold() for token in tokens[1:3])
            if kind == "voltage" and tokens[0].casefold().startswith("v"):
                if "dc" not in [token.casefold() for token in tokens[3:]]:
                    raise CosimError(f"external source {source_name} requires an explicit DC initial value")
                dc_index = next(i for i, token in enumerate(tokens) if i >= 3 and token.casefold() == "dc")
                if dc_index + 1 >= len(tokens) or not _NUMBER.fullmatch(tokens[dc_index + 1]):
                    raise CosimError(f"external source {source_name} has an invalid DC initial value")
                initial = float(tokens[dc_index + 1])
            else:
                # Independent current sources use the same explicit `dc value external` form.
                if "dc" not in [token.casefold() for token in tokens[3:]]:
                    raise CosimError(f"external source {source_name} requires an explicit DC initial value")
                dc_index = next(i for i, token in enumerate(tokens) if i >= 3 and token.casefold() == "dc")
                if dc_index + 1 >= len(tokens) or not _NUMBER.fullmatch(tokens[dc_index + 1]):
                    raise CosimError(f"external source {source_name} has an invalid DC initial value")
                initial = float(tokens[dc_index + 1])
            source_records[(kind, source_name.casefold())] = initial

        from .cosim_config import NgspiceA2DConfig
        proof_settings=self.config.a2d+tuple(NgspiceA2DConfig(c.monitor_id,c.node,c.threshold,observation='model_output') for c in self.config.cross)
        for binding in self._probe_bindings:
            if binding.proof == 'model_input':
                if self.model_path is None or binding.node.casefold() not in {node.casefold() for node in self.config.model_input_nodes}:
                    raise CosimError('Recorded model input lacks an explicit model binding.')
            elif binding.proof in ('capacitor_state', 'model_output'):
                proof_settings += (NgspiceA2DConfig(binding.key, binding.node, 0., observation=binding.proof),)
            else:
                raise CosimError('Recorded voltage has an unsupported observation proof.')
        for setting in proof_settings:
            node=setting.node.casefold()
            if setting.observation=='ideal_source':
                drivers=[]
                for line in lines:
                    tokens=line.split()
                    if tokens[0].startswith('.') or node not in [v.casefold() for v in tokens[1:]]:
                        continue
                    kind=tokens[0][0].casefold()
                    if kind=='v' and len(tokens)>=5 and tokens[1].casefold()==node and tokens[2]=='0':
                        matches=[c for c in self.config.d2a if c.source_kind=='voltage' and c.source_name.casefold()==tokens[0].casefold()]
                        if len(matches)!=1 or ('voltage',tokens[0].casefold()) not in source_records:
                            raise CosimError('ideal-source observation has an unbound voltage driver')
                        drivers.append(matches[0].channel)
                    elif kind in {'r','c','i'} and node in [v.casefold() for v in tokens[1:3]]:
                        continue
                    elif tokens[0].casefold()=='n1' and node in {v.casefold() for v in self.config.model_input_nodes} and self.model_path is not None:
                        continue
                    else:
                        raise CosimError('ideal-source observation has ambiguous topology')
                if len(drivers)!=1:
                    raise CosimError('ideal-source observation requires one ground-referenced external voltage source')
                self._ideal_source_nodes[node]=drivers[0]
                continue
            if setting.observation=='model_output':
                trusted={v.casefold() for v in self.config.model_output_nodes}
                instances=[line.split() for line in lines if line.split()[0].casefold()=='n1']
                if self.model_path is None or node not in trusted or len(instances)!=1 or node not in [v.casefold() for v in instances[0][1:-1]]:
                    raise CosimError('model-output observation lacks a validated voltage contribution')
                for line in lines:
                    tokens=line.split()
                    if tokens[0].startswith('.') or node not in [v.casefold() for v in tokens[1:]]:
                        continue
                    if tokens[0].casefold()=='n1' or tokens[0][0].casefold() in {'r','c','i'}:
                        continue
                    raise CosimError('model-output observation has ambiguous parallel drive')
                if node in external_nodes:
                    raise CosimError('model-output observation has external-source feedthrough')
                continue
            if setting.node.casefold() not in model_state_nodes and not any(token.casefold() == setting.node.casefold()
                       for line in lines for token in line.split()[1:3]):
                raise CosimError(f"configured A2D node {setting.node} is absent from the deck",
                                 bridge_ids=(setting.bridge_id,))
            if setting.node.casefold() not in capacitor_nodes:
                raise CosimError(
                    f"A2D node {setting.node} is not capacitor-state backed; same-time D2A reevaluation is unsupported",
                    bridge_ids=(setting.bridge_id,),
                )
            if setting.node.casefold() in external_nodes:
                raise CosimError(
                    f"A2D node {setting.node} has direct external-source feedthrough",
                    bridge_ids=(setting.bridge_id,),
                )
        for setting in self.config.sampled_real:
            node=setting.node.casefold()
            if node not in model_state_nodes and not any(token.casefold()==node for line in lines for token in line.split()[1:3]):
                raise CosimError(f"sampled-real node {node} is absent from the deck")
            if node not in capacitor_nodes or node in external_nodes:
                raise CosimError(f"sampled-real node {node} is not capacitor-state backed or has direct external-source feedthrough")
        source_values: dict[str, float] = {}
        bindings_by_channel = {binding.channel: binding for binding in d2a}
        for setting in self.config.d2a:
            key = (setting.source_kind, setting.source_name.casefold())
            if key not in source_records:
                bridge = bindings_by_channel[setting.channel]
                raise CosimError(f"configured external source {setting.source_name} is absent or has wrong kind",
                                 bridge_ids=(bridge.id,))
            source_values[setting.channel] = source_records[key]
        self._source_values = source_values
        tran_line = tran_lines[0]
        tran_args = tran_line.split()[1:]
        use_initial_conditions = tran_args[-1].casefold() == "uic"
        if use_initial_conditions:
            raise CosimError("ngspice UIC transient omits the required accepted time-zero data sample")
        if len(tran_args) not in (2, 3, 4):
            raise CosimError("ngspice .tran card must have 2, 3, or 4 numeric arguments")
        if len(tran_args) == 2:
            tran_args.append("0")
        tran_args = [format(float(self.config.max_step_seconds), ".17g"), *tran_args[1:3],
                     format(float(self.config.max_step_seconds), ".17g")]
        if self.config.cross:self._source_deck_stop=source_cross_stop_seconds(tran_args[1])
        return prepare_runtime_deck(text.encode('utf-8'), max_step_seconds=self.config.max_step_seconds,
                                    save_none=self._retained_keys is not None,
                                    precision=self.config.solver_precision,source_cross=bool(self.config.cross)).decode('utf-8')

    def _write_runtime_deck(self, source: str) -> Path:
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", suffix=".cir", prefix="amsforge-ngspice-",
                delete=False,
            ) as stream:
                stream.write(source)
                return Path(stream.name)
        except OSError as exc:
            raise CosimError(f"cannot prepare transient control deck: {exc}") from exc

    @measured('setup')
    def initialize(self, a2d: tuple[A2DBinding, ...], d2a: tuple[D2ABinding, ...]) -> AnalogArrival:
        if self._initialized or self._terminal:
            raise CosimError("ngspice adapter is single-use or terminal")
        if {b.channel for b in self._sample_bindings}!={s.channel for s in self.config.sampled_real}:
            raise CosimError("sample bindings must be configured before initialization")
        if len(self._cross_bindings)!=len(self.config.cross):raise CosimError('cross bindings must be configured before initialization')
        self._a2d, self._d2a = tuple(a2d), tuple(d2a)
        try:
            if self._d2a:
                self._discontinuity_library_path = Path(
                    self.config.library_path or Path('libngspice.so')).resolve()
                self._discontinuity_capability = verify_discontinuity_capability(
                    self._discontinuity_library_path)
            if self._retained_keys is not None:
                self._storage_library_path = Path(
                    self._discontinuity_library_path or self.config.library_path or Path("libngspice.so")).resolve(strict=True)
                self._storage_capability = verify_storage_capability(self._storage_library_path)
            outputs=tuple(setting for setting in self.config.a2d if setting.observation=='model_output')
            native_count=len(outputs)+len(self._source_cross.native_inventory)
            if native_count>64:raise CosimError('joint native crossing inventory exceeds 64 endpoints')
            if outputs or self.config.cross:
                self._crossing_library_path=Path(self.config.library_path or Path('libngspice.so')).resolve()
                capability=verify_crossing_capability(self._crossing_library_path)
                if len(outputs)>64:
                    raise CosimError('native crossing refinement supports at most 64 endpoints')
                if outputs:self._crossing_refinement_evidence=copy.deepcopy({
                    'schema_version':'1.0', 'strategy':'native-bisection-before-accept-v1',
                    'resolution_seconds':time_record(CROSSING_RESOLUTION),
                    'endpoints':[crossing_endpoint(setting) for setting in outputs],
                    'capability':capability})
            if self.config.cross:
                self._source_cross_capability=verify_source_cross_capability(self._crossing_library_path)
                import hashlib
                self._source_cross_manifest_bytes=Path(str(self._crossing_library_path.resolve(strict=True))+'.source-cross.json').read_bytes()
                if hashlib.sha256(self._source_cross_manifest_bytes).hexdigest()!=self._source_cross_capability['manifest_sha256']:
                    raise CosimError('source cross capability changed during capture')
            if self._on_probe_observation is not None:
                from .probe_recording import validate_recording_deck
                validate_recording_deck(self.deck.read_bytes())
            runtime_text = self._validate_deck(self._a2d, self._d2a)
            self._runtime_deck_bytes = runtime_text.encode('utf-8')
            runtime_deck = self._write_runtime_deck(runtime_text)
            self._states = {setting.bridge_id: A2DSchmittState(setting) for setting in self.config.a2d}
            try:
                self._library = self._make_library()
                self._configure_native_before_load()
                if self._on_probe_observation is not None:
                    if self._storage_capability is None:
                        raise CosimError('Probe capture requires qualified native storage/source identity.')
                    self._library.command('unset interp')
                    self._probe_capture_ready = True
                if self._message_sink is not None:
                    self._library.limit_messages(1024)
                if self.model_path is not None:
                    if not self.model_path.is_file():
                        raise CosimError("compiled OSDI model is missing")
                    # The shared command is osdi; pre_osdi is a deck directive.
                    # ngspice retains quotes in filenames: use an unquoted safe link.
                    with tempfile.TemporaryDirectory(prefix="amsforge-osdi-", dir="/tmp") as model_dir:
                        load_path = Path(model_dir) / "model.osdi"
                        load_path.symlink_to(self.model_path)
                        self._library.command(f"osdi {load_path}")
                sources = tuple(
                    ExternalSourceBinding(
                        setting.source_name, setting.source_kind,
                        lambda time, channel=setting.channel: self._source_values[channel],
                    ) for setting in self.config.d2a
                )
                self._library.register_external_sources(sources)
                self._library.load_deck(runtime_deck)
            finally:
                runtime_deck.unlink(missing_ok=True)
            for setting in self.config.a2d:
                if f"v({setting.node})".casefold() not in self._vectors:
                    raise CosimError(f"ngspice omitted required vector v({setting.node})",
                                     time=Fraction(0), bridge_ids=(setting.bridge_id,))
            for setting in self.config.sampled_real:
                if f"v({setting.node})".casefold() not in self._vectors:
                    raise CosimError("ngspice omitted required sampled-real vector",time=Fraction(0))
            self._initialized = True
            self._consume_samples(initial=True)
            if any(f'v({binding.node})'.casefold() not in self._initial_values for binding in self._probe_bindings):
                raise CosimError('Recorded voltage has no accepted time-zero native sample.')
            if self.config.cross:
                self._source_cross.initialize(self._cross_voltages(self._initial_values))
                self._source_cross_baseline=[dict(monitor_id=c.monitor_id,node=c.node,
                    voltage=self._initial_values[f'v({c.node})'.casefold()],side=self._source_cross.states[c.monitor_id]._side or 0) for c in self.config.cross]
                configure=getattr(self._library,'configure_source_crossings',None)
                if not callable(configure):raise CosimError('native source crossing capability is unavailable')
                configure(tuple((node,threshold,0,float(CROSSING_RESOLUTION)) for node,threshold in self._source_cross.native_inventory))
            self._accept_arrival(Fraction(0))
            self._integrated_source_values = dict(self._source_values)
            if self.config.solver_precision is not None:
                response = self._library.command_messages('option')
                self._solver_readback_bytes = ('\n'.join(response)+'\n').replace('\r\n','\n').encode('utf-8')
                self._solver_observed_options = parse_solver_readback(self._solver_readback_bytes, self.config.solver_precision)
            if not self._initial_values and self.config.a2d:
                raise CosimError("ngspice produced no time-zero transient sample")
            notifications = []
            for setting in self.config.a2d:
                key = f"v({setting.node})".casefold()
                if key not in self._initial_values:
                    raise CosimError(f"ngspice omitted time-zero vector {key}",
                                     time=Fraction(0), bridge_ids=(setting.bridge_id,))
                notifications.append(A2DNotification(
                    setting.bridge_id,
                    self._states[setting.bridge_id].initialize(self._initial_values[key]),
                ))
            return AnalogArrival(Fraction(0), tuple(notifications))
        except CosimError:
            self._terminal = True
            self._close_quietly()
            raise
        except (Exception, NgspiceLibraryError) as exc:
            self._terminal = True
            self._close_quietly()
            raise CosimError(f"ngspice initialization failed: {exc}", time=Fraction(0)) from exc

    def voltage_at(self,node: str,time: Fraction) -> float:
        """Read a retained physical node at the exact accepted arrival."""
        self._ensure_active()
        if time!=self._arrival_time:
            raise CosimError('voltage observation must match accepted arrival',time=time)
        value=self._arrival_values.get(f'v({node})'.casefold())
        if type(value) not in (int,float) or not math.isfinite(value):
            raise CosimError('missing or nonfinite physical voltage observation',time=time)
        return float(value)

    def _observed(self, node: str, time: Fraction) -> float:
        key = f"v({node})".casefold()
        if key not in self._last_values:
            raise CosimError(f"ngspice omitted required vector {key}", time=time)
        return self._last_values[key]

    def probe_sample_at(self, time: Fraction) -> None:
        """Capture post-settle observations without inventing native timestamps."""
        self._ensure_active()
        if self._on_probe_observation is None or self._last_native_time_hex is None:
            raise CosimError('Requested voltage capture has no native observation evidence.', time=time)
        from amsforge.runtime.observation import AnalogObservation
        for binding in self._probe_bindings:
            self._on_probe_observation(AnalogObservation(binding.key, self.voltage_at(binding.node, time),
                self._last_native_time_hex, 'requested_analog', requested_time=time,
                evidence=(('native_contract', 'raw-CKTdump-after-accept-v1'),
                          ('endpoint_policy', 'existing-native-roundoff-normalization'))))

    def _consume_samples(self, *, initial: bool = False) -> tuple[Fraction, tuple[A2DNotification, ...]]:
        flushed_time, notes, cross = self._flushed_time, self._flushed_notifications, self._flushed_cross
        self._flushed_time, self._flushed_notifications, self._flushed_cross = None, (), ()
        time, tail = self._consume_batch(initial=initial)
        self._cross_pending = cross + self._cross_pending
        return (flushed_time if flushed_time is not None else time), notes + tail

    def _consume_batch(self, *, initial: bool = False) -> tuple[Fraction, tuple[A2DNotification, ...]]:
        self._cross_pending = ()
        crossing_time = None
        crossing_notifications: list[A2DNotification] = []
        samples, self._samples = self._samples, []
        for time, values in samples:
            if crossing_time is not None and time > crossing_time:
                raise CosimError("ngspice advanced beyond the earliest A2D crossing", time=time,
                                 bridge_ids=tuple(item.id for item in self._a2d))
            if initial and time != 0:
                continue
            self._last_values.update(values)
            # A coherent callback record, not the most recent global vector map.
            self._accepted_values=dict(values)
            self._accepted_time=time
            if self.config.cross and not initial and time>0:
                record=(time,dict(values))
                if self._cross_callback_record!=record:
                    if self._cross_callback_record is not None and time<=self._cross_callback_record[0]:
                        raise CosimError('changed same-time source crossing callback',time=time)
                    self._cross_observation_id+=1
                    found=self._source_cross.accept(time,self._cross_voltages(values),observation_id=self._cross_observation_id)
                    self._cross_callback_record=record
                    if found:
                        crossing_time=time
                        self._cross_pending+=found
                        for n in found:
                            row=dict(time=time_record(time),monitor_id=n.monitor_id,direction=n.direction,observation_id=n.observation_id)
                            if self._cross_sink is not None:self._cross_sink.append(row)
                            else:self._cross_notification_history.append(row)
            for setting in self.config.a2d:
                state = self._states.get(setting.bridge_id)
                if state is None or initial:
                    continue
                value = values.get(f"v({setting.node})".casefold())
                if value is not None:
                    changed = state.observe(value)
                    if changed is not None:
                        if crossing_time is None:
                            crossing_time = time
                        if time == crossing_time:
                            crossing_notifications.append(A2DNotification(setting.bridge_id, changed))
        return crossing_time or self._last_time, tuple(crossing_notifications)

    def _install_stops(self, limit: Fraction) -> None:
        if self._library is None:
            return
        # ngspice assigns breakpoint identifiers in insertion order. Clearing
        # old conditions prevents an already-satisfied edge from stopping every
        # subsequent background run at the same accepted point.
        if limit>self._last_time:
            setter=getattr(self._library,"set_breakpoint",None)
            if not callable(setter):
                raise CosimError("ngspice library is missing forced-breakpoint capability",time=self._last_time)
            setter(float(limit))
        self._library.command("delete all")
        self._library.command(f"stop when time = {float(limit):.17g}")
        for setting in self.config.a2d:
            state = self._states.get(setting.bridge_id)
            if state is None or state._value is None:
                continue
            if state._value == 0:
                threshold = setting.threshold_volts + setting.hysteresis_volts / 2
                operator = ">="
            else:
                threshold = setting.threshold_volts - setting.hysteresis_volts / 2
                operator = "<" if setting.hysteresis_volts == 0 else "<="
            self._library.command(
                f"stop when v({setting.node}) {operator} {threshold:.17g}"
            )

        if self.config.cross:
            by_endpoint={}
            for c in self.config.cross:
                by_endpoint.setdefault((c.node.casefold(),c.threshold),self._source_cross.states[c.monitor_id]._side)
            for (node,threshold),side in by_endpoint.items():
                operators=('>',) if side==-1 else ('<',) if side==1 else ('>','<')
                for operator in operators:self._library.command(f'stop when v({node}) {operator} {threshold:.17g}')

    def _arm_crossings(self) -> None:
        outputs=tuple(setting for setting in self.config.a2d if setting.observation=='model_output')
        if not outputs:
            return
        configure=getattr(self._library, 'configure_crossings', None)
        ids=tuple(setting.bridge_id for setting in outputs)
        if not callable(configure):
            raise CosimError('ngspice crossing capability is unavailable', time=self._last_time, bridge_ids=ids)
        records=[]
        for setting in outputs:
            rising=self._states[setting.bridge_id]._value==0
            threshold=setting.threshold_volts+(setting.hysteresis_volts/2 if rising else -setting.hysteresis_volts/2)
            records.append((setting.node, threshold, 1 if rising else -1, float(CROSSING_RESOLUTION)))
        try:
            configure(tuple(records))
        except Exception as exc:
            raise CosimError(f'ngspice crossing registration failed: {exc}',
                             time=self._last_time, bridge_ids=ids) from exc

    @measured('analog.advance')
    def advance(self, limit: Fraction) -> AnalogArrival:
        self._ensure_active()
        if not isinstance(limit, Fraction) or limit < self._last_time:
            raise CosimError("ngspice advance limit must be an exact non-past Fraction", time=self._last_time)
        if self.config.cross and limit>self._source_deck_stop:raise CosimError('source cross advance exceeds the declared transient stop',time=self._last_time,span=self.config.cross[0].span)
        try:
            if limit > self._last_time and self._last_time > 0 and self._source_values != self._integrated_source_values:
                notify = getattr(self._library, 'notify_external_discontinuity', None)
                if not callable(notify):
                    raise CosimError('ngspice discontinuity capability is unavailable', time=self._last_time,
                                     bridge_ids=tuple(b.id for b in self._d2a))
                try:
                    notify()
                except Exception as exc:
                    raise CosimError(f'ngspice discontinuity notification failed: {exc}', time=self._last_time,
                                     bridge_ids=tuple(b.id for b in self._d2a)) from exc
            self._sync_limit = limit if limit > self._last_time else None
            while True:
                previous_time=self._last_time
                self._install_stops(limit)
                if limit>self._last_time:
                    self._arm_crossings()
                self._resume_until_stopped()
                self._integrated_source_values = dict(self._source_values)
                arrival_time, notifications = self._consume_samples()
                if not self.config.cross or notifications or self._cross_pending or arrival_time>=limit:
                    break
                if self._last_time<=previous_time:
                    raise CosimError('source cross continuation made no accepted progress',time=self._last_time)
            self._sync_limit = None
            # ngspice reports accepted times as binary doubles. A time stop
            # requested at an exact Fraction can therefore arrive a fraction
            # of one ULP to either side of the rational endpoint. Normalize
            # only that backend representation error; genuine earlier stops
            # (including A2D crossings) retain their callback time.
            if not notifications and not self._cross_pending and arrival_time != limit:
                # Integration may accumulate a few hundred representable
                # time units before ngspice reaches a decimal endpoint.
                tolerance = 1024 * Fraction.from_float(math.ulp(float(limit)))
                if abs(limit - arrival_time) <= tolerance:
                    arrival_time = limit
                    self._last_time = limit
            if self._last_time > limit:
                raise CosimError("ngspice advanced past requested limit", time=self._last_time)
            self._accept_arrival(arrival_time)
            return AnalogArrival(arrival_time, notifications, self._cross_pending)
        except CosimError:
            self._sync_limit = None
            self._terminal = True
            self._close_quietly()
            raise
        except (Exception, NgspiceLibraryError) as exc:
            self._sync_limit = None
            self._terminal = True
            self._close_quietly()
            raise CosimError(f"ngspice advance failed: {exc}", time=self._last_time,
                             bridge_ids=tuple(item.id for item in self._a2d)) from exc

    def _resume_until_stopped(self) -> None:
        result: list[BaseException] = []

        def resume() -> None:
            try:
                self._library.command("resume")
            except BaseException as exc:
                result.append(exc)

        worker = threading.Thread(target=resume, name="amsforge-ngspice-resume", daemon=True)
        worker.start()
        worker.join(self.config.wall_timeout_seconds)
        if worker.is_alive():
            try:
                self._library.command("bg_halt")
            except Exception:
                pass
            worker.join(1.0)
            raise TimeoutError("ngspice transient exceeded its wall-clock timeout")
        if result:
            raise result[0]
        # The synchronous command has returned and its worker has joined.
        # Clear frontend control nodes, preserving circuit state and stop conditions.
        self._library.clear_command_history()

    def apply_updates(self, time: Fraction, updates: tuple[D2AUpdate, ...]) -> None:
        self._ensure_active()
        if time != self._last_time:
            raise CosimError("D2A update time does not match stopped ngspice time", time=time)
        bindings = {binding.id: binding for binding in self._d2a}
        configs = {setting.channel: setting for setting in self.config.d2a}
        ordered = {update.bridge_id: update for update in updates}
        if len(ordered) != len(updates):
            raise CosimError("duplicate D2A update", time=time)
        unknown = set(ordered) - set(bindings)
        if unknown:
            bridge_id = sorted(unknown)[0]
            raise CosimError("D2A update has no matching binding", time=time,
                             bridge_ids=(bridge_id,))
        validated = {}
        for binding in self._d2a:
            update = ordered.get(binding.id)
            if update is None:
                continue
            if update.channel != binding.channel or update.channel not in configs:
                raise CosimError("D2A update has no configured source channel", time=time,
                                 bridge_ids=(binding.id,))
            if type(update.value) not in (int, float) or not math.isfinite(update.value):
                raise CosimError("D2A update must be finite", time=time, bridge_ids=(binding.id,))
            if self._sample_bindings and time==0 and float(update.value)!=self._source_values[update.channel]:
                raise CosimError("sampled runs require time-zero D2A values to match deck DC operating point",time=time,bridge_ids=(binding.id,))
            validated[update.channel] = float(update.value)
        self._source_values.update(validated)

    def reevaluate(self, time: Fraction) -> AnalogArrival:
        self._ensure_active()
        if time != self._last_time:
            raise CosimError("same-time reevaluation cannot advance ngspice", time=time)
        # Capacitor-state M3.2 circuits have no instantaneous observed-voltage
        # feedthrough from the external source. Their same-time sample is cached.
        notifications = []
        for setting in self.config.a2d:
            channel=self._ideal_source_nodes.get(setting.node.casefold())
            voltage=self._source_values[channel] if channel is not None else self._observed(setting.node,time)
            changed = self._states[setting.bridge_id].observe(voltage)
            if changed is not None:
                notifications.append(A2DNotification(setting.bridge_id, changed))
        return AnalogArrival(time, tuple(notifications))

    def _ensure_active(self) -> None:
        if self._terminal:
            raise CosimError("ngspice adapter is terminal after a prior failure", time=self._last_time)
        if not self._initialized or self._library is None:
            raise CosimError("ngspice adapter has not been initialized")

    def close(self) -> None:
        self._close_quietly()
        self._terminal = True

    @property
    def discontinuity_capability(self):
        """Return independent verified identity for external-input changes."""
        return copy.deepcopy(self._discontinuity_capability)

    @property
    def runtime_deck_bytes(self) -> bytes | None:
        return self._runtime_deck_bytes

    @property
    def solver_readback_bytes(self) -> bytes | None:
        return self._solver_readback_bytes

    @property
    def solver_observed_options(self) -> dict[str, float] | None:
        return None if self._solver_observed_options is None else dict(self._solver_observed_options)

    @property
    def storage_capability(self) -> dict[str, object] | None:
        """Return an independent copy of verified streamed-storage evidence."""
        return copy.deepcopy(self._storage_capability)

    @property
    def crossing_refinement_evidence(self) -> dict[str, object] | None:
        """Return an independent copy of verified native clock-trip evidence."""
        return copy.deepcopy(self._crossing_refinement_evidence)

    @property
    def source_cross_manifest_bytes(self):
        return self._source_cross_manifest_bytes

    @property
    def source_cross_baseline(self):
        return copy.deepcopy(self._source_cross_baseline)

    @property
    def source_cross_capability(self):
        return copy.deepcopy(self._source_cross_capability)

    @property
    def sample_history(self) -> tuple[tuple[Fraction, dict[str, float]], ...]:
        """Return immutable copies of the accepted transient sample records."""
        with self._lock:
            return tuple((time, dict(values)) for time, values in self._sample_history)

    @property
    def messages(self) -> tuple[str, ...]:
        return self._library.messages if self._library is not None else ()

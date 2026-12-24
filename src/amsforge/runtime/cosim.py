# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Coordinate deterministic analog and discrete-event execution."""

from amsforge.performance.collect import measured
from fractions import Fraction
import json

from amsforge.ir.model import IRModule

from .cosim_contracts import (
    A2DBinding, AnalogAdapter, AnalogArrival, CosimError, CosimRun,
    D2ABinding, D2AUpdate, snapshot_bindings, validate_bindings,
)
from .cross_events import CrossBinding, validate_cross_batch
from .physical_session import create_physical_session
from .sampled_voltage import validated_samples
from .physical_time import CosimConfig, time_record
from .observation import BridgeTransfer


class CosimCoordinator:
    """Run one finite co-simulation session against an analog adapter."""

    def __init__(
        self,
        module: IRModule,
        adapter: AnalogAdapter,
        config: CosimConfig,
        *,
        event_engine: str = "python",
        a2d: tuple[A2DBinding, ...],
        d2a: tuple[D2ABinding, ...],
        sampled_real: tuple = (),
        cross: tuple[CrossBinding, ...] = (),
        settle_d2a_before_a2d: bool = False,
        observation_times: tuple[Fraction,...] = (), on_observation=None,
        event_sink=None, assignment_sink=None, sync_sink=None, sample_sink=None,
        on_commit=None, on_bridge_transfer=None,
        requested_observation_times=None, on_requested_observation=None, prepared_event_program=None,
    ) -> None:
        self.module = module
        self.adapter = adapter
        self.config = config
        self.a2d, self.d2a = snapshot_bindings(a2d, d2a)
        self.cross=tuple(cross)
        self._cross_consumed={}
        self._cross_high_water={}
        expected={(c.id,c.body_id,c.direction) for c in module.cross_events}
        if {(c.id,c.body_id,c.direction) for c in self.cross} != expected or len(self.cross)!=len(expected):
            raise CosimError("cross bindings must match source descriptors",span=module.span)
        validate_cross_batch(AnalogArrival(Fraction(0),()),self.cross)
        if self.cross and (config.event_time_tolerance_seconds or settle_d2a_before_a2d):
            raise CosimError("source cross requires zero grouping and arrival-first ordering",span=module.span)
        if self.cross and not callable(getattr(adapter,'configure_cross_events',None)):
            raise CosimError("adapter lacks source cross capability",span=module.span)
        self.sampled_real=tuple(sampled_real)
        validate_bindings(module, self.a2d, self.d2a, self.sampled_real)
        if self.sampled_real and not all(callable(getattr(adapter,name,None)) for name in ('configure_samples','sample_at')):
            raise CosimError("adapter is missing real sampling capability")
        if type(settle_d2a_before_a2d) is not bool:
            raise CosimError("settle_d2a_before_a2d must be boolean")
        self._settle_d2a_before_a2d=settle_d2a_before_a2d
        self._sample_time=None
        self.session = create_physical_session(
            module, config, tuple(binding.target for binding in self.a2d+self.sampled_real),event_engine=event_engine,event_sink=event_sink,assignment_sink=assignment_sink,on_commit=on_commit,prepared_program=prepared_event_program,
        )
        if on_bridge_transfer is not None and not callable(on_bridge_transfer):
            raise ValueError('on_bridge_transfer must be callable')
        self._on_bridge_transfer = on_bridge_transfer
        self._transfer_sequence = 0
        self._trace=sync_sink if sync_sink is not None else []
        self._streamed_sync=sync_sink is not None
        self._sample_sink=sample_sink
        self._observation_times=tuple(observation_times)
        if (any(not isinstance(t,Fraction) or not 0<=t<=config.until_seconds for t in self._observation_times)
                or any(a>=b for a,b in zip(self._observation_times,self._observation_times[1:]))
                or self._observation_times and not callable(on_observation)):
            raise CosimError('observation times must be strictly increasing exact times with a callback')
        self._observation_index=0
        self._on_observation=on_observation
        self._requested_iter = iter(requested_observation_times) if requested_observation_times is not None else iter(())
        self._on_requested = on_requested_observation
        self._requested_previous = None
        if requested_observation_times is not None and not callable(on_requested_observation):
            raise CosimError('requested observations require a callback')
        self._next_requested = None
        self._advance_requested()
        self._used = False

    def trace_bytes(self) -> bytes:
        if self._streamed_sync:return b""
        return "".join(
            json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            + "\n" for record in self._trace
        ).encode("utf-8")

    def _record(
        self, operation: str, time: Fraction, iteration: int,
        bridge_id: str | None = None, value: int | float | None = None, **details,
    ) -> None:
        record: dict[str, object] = {
            "time": time_record(time), "iteration": iteration,
            "operation": operation,
        }
        if bridge_id is not None:
            record["bridge_id"] = bridge_id
        if value is not None:
            record["value"] = value
        record.update(details)
        self._trace.append(record)

    def _fresh_cross(self, arrival):
        fresh=[]
        for n in validate_cross_batch(arrival,self.cross):
            key=(n.monitor_id,n.observation_id)
            payload=(arrival.time,n.direction)
            if key in self._cross_consumed:
                if self._cross_consumed[key]!=payload:
                    raise CosimError("cross observation replay changed its payload",time=arrival.time)
                continue
            if n.observation_id<=self._cross_high_water.get(n.monitor_id,0):
                raise CosimError("stale cross observation identity",time=arrival.time)
            fresh.append(n)
        return tuple(fresh)

    def _notifications(self, arrival: AnalogArrival, *, initial: bool) -> tuple[tuple[A2DBinding, int], ...]:
        if not isinstance(arrival, AnalogArrival) or not isinstance(arrival.time, Fraction):
            raise CosimError("adapter returned an invalid arrival", time=self.session.current_time)
        if arrival.time < self.session.current_time:
            raise CosimError("adapter time moved backwards", time=arrival.time)
        known = {binding.id: binding for binding in self.a2d}
        values: dict[str, int] = {}
        for notification in arrival.notifications:
            if notification.bridge_id not in known:
                raise CosimError("adapter returned unknown A2D bridge", time=arrival.time,
                                 bridge_ids=(notification.bridge_id,))
            if notification.bridge_id in values:
                raise CosimError("adapter returned duplicate A2D bridge", time=arrival.time,
                                 bridge_ids=(notification.bridge_id,))
            if type(notification.value) is not int or notification.value not in (0, 1):
                raise CosimError("A2D value must be binary 0 or 1", time=arrival.time,
                                 bridge_ids=(notification.bridge_id,))
            values[notification.bridge_id] = notification.value
        if initial and set(values) != set(known):
            missing = tuple(binding.id for binding in self.a2d if binding.id not in values)
            raise CosimError("adapter initialization omitted A2D baselines", time=Fraction(0), bridge_ids=missing)
        return tuple((binding, values[binding.id]) for binding in self.a2d if binding.id in values)

    @measured('sync.a2d')
    def _apply_a2d(
        self, arrival: AnalogArrival, *, initial: bool, iteration: int,
    ) -> bool:
        changed = False
        commits = []
        for binding, value in self._notifications(arrival, initial=initial):
            old = self.session.state[binding.target]
            if initial:
                self.session.initialize_external(
                    binding.target, value, bridge_id=binding.id,
                    time=arrival.time, span=binding.span,
                )
            elif old != value:
                commits.append((binding.target, value, binding.id, binding.span))
                changed = True
            self._record("a2d-commit", arrival.time, iteration, binding.id, value)
        if commits:
            self.session.commit_external_batch(tuple(commits), time=arrival.time)
        for binding, value in self._notifications(arrival, initial=initial):
            self._observe_transfer(binding.id, 'a2d', value, arrival.time, iteration)
        return changed

    def _observe_transfer(self, bridge_id, direction, value, time, iteration):
        if self._on_bridge_transfer is not None:
            self._on_bridge_transfer(BridgeTransfer(bridge_id, direction, value, time, iteration, self._transfer_sequence))
            self._transfer_sequence += 1

    @measured('sync.d2a')
    def _d2a_updates(self, time: Fraction, iteration: int, sent: dict[str, int | float]) -> tuple[D2AUpdate, ...]:
        updates: list[D2AUpdate] = []
        for binding in self.d2a:
            value = self.session.state[binding.source]
            if value is None:
                raise CosimError(
                    f"D2A source {binding.source} is uninitialized after first DES drain",
                    time=time, iteration=iteration, bridge_ids=(binding.id,), span=binding.span,
                )
            mapping = dict(binding.value_map)
            if value not in mapping:
                raise CosimError(
                    f"D2A source value {value} has no mapping", time=time,
                    iteration=iteration, bridge_ids=(binding.id,), span=binding.span,
                )
            output = mapping[value]
            if binding.id not in sent or sent[binding.id] != output:
                updates.append(D2AUpdate(binding.id, binding.channel, output))
                sent[binding.id] = output
        return tuple(updates)

    @measured('sync.cycle')
    def _cycle(
        self, time: Fraction, arrival: AnalogArrival, *, initial: bool,
        sent: dict[str, int | float], iteration_start: int = 0,
    ) -> int:
        self._fresh_cross(arrival)
        if self.sampled_real and (self._sample_time is None or time>self._sample_time):
            samples=validated_samples(self.sampled_real,self.adapter.sample_at(time),time)
            self.session.commit_sampled_real(tuple((b.target,value,b.id,b.span) for b,value in samples),time=time)
            self._sample_time=time
            for binding,value in samples:
                self._observe_transfer(binding.id, 'sampled_real', value, time, iteration_start)
                self._record("sampled-real-commit",time,iteration_start,binding.id,value)
                if self._sample_sink is not None:
                    self._sample_sink.append({"time":time_record(time),"bridge_id":binding.id,"target":binding.target,"value":value})
        next_event=self.session.next_time()
        if self._settle_d2a_before_a2d and not initial and next_event is not None and next_event<=time:
            self._notifications(arrival,initial=False)
            self.session.drain_at(time)
            self._record('input-des-drain',time,iteration_start)
            updates=self._d2a_updates(time,iteration_start,sent)
            if updates:
                self.adapter.apply_updates(time,updates)
                for update in updates:
                    self._observe_transfer(update.bridge_id, 'd2a', update.value, time, iteration_start)
                    self._record('d2a-apply',time,iteration_start,update.bridge_id,update.value)
            latest=self.adapter.reevaluate(time)
            if not isinstance(latest,AnalogArrival) or latest.time!=time:
                raise CosimError('input settling must remain at current time',time=time)
            self._notifications(latest,initial=False)
            merged={n.bridge_id:n for n in arrival.notifications}
            merged.update({n.bridge_id:n for n in latest.notifications})
            arrival=AnalogArrival(time,tuple(merged[b.id] for b in self.a2d if b.id in merged))
        for iteration in range(iteration_start, self.config.max_same_time_iterations):
            fresh=self._fresh_cross(arrival)
            self._notifications(arrival,initial=initial)
            self._apply_a2d(arrival, initial=initial, iteration=iteration)
            by_id={b.id:b for b in self.cross}
            for n in fresh:
                b=by_id[n.monitor_id]
                self.session.activate_cross(b.body_id,time=time,monitor_id=n.monitor_id,observation_id=n.observation_id)
                self._cross_consumed[(n.monitor_id,n.observation_id)]=(time,n.direction)
                self._cross_high_water[n.monitor_id]=n.observation_id
                self._record('cross-activate',time,iteration,monitor_id=n.monitor_id,body_id=b.body_id,direction=n.direction,observation_id=n.observation_id)
            self.session.drain_at(time)
            self._record("des-drain", time, iteration)
            updates = self._d2a_updates(time, iteration, sent)
            if updates:
                self.adapter.apply_updates(time, updates)
                for update in updates:
                    self._observe_transfer(update.bridge_id, 'd2a', update.value, time, iteration)
                    self._record("d2a-apply", time, iteration, update.bridge_id, update.value)
            self._record("analog-reevaluate", time, iteration)
            arrival = self.adapter.reevaluate(time)
            if not isinstance(arrival, AnalogArrival) or arrival.time != time:
                raise CosimError(
                    "adapter reevaluation must remain at current time", time=time,
                    bridge_ids=tuple(item.id for item in self.a2d),
                )
            notifications = self._notifications(arrival, initial=False)
            changed = any(self.session.state[b.target] != value for b, value in notifications)
            if not changed and not self._fresh_cross(arrival):
                return iteration + 1
            initial = False
        ids = tuple(binding.id for binding in self.a2d + self.d2a + self.cross)
        raise CosimError(
            "same-time co-simulation iteration limit exceeded", time=time,
            iteration=self.config.max_same_time_iterations, bridge_ids=ids,
            span=self.cross[0].span if self.cross else None,
        )

    def _capture_observation(self,time):
        if self._observation_index<len(self._observation_times) and time==self._observation_times[self._observation_index]:
            self._on_observation(time)
            self._observation_index+=1

    def _advance_requested(self):
        try:
            time = next(self._requested_iter)
        except StopIteration:
            self._next_requested = None
            return
        if (type(time) is not Fraction or not 0 <= time <= self.config.until_seconds
                or self._requested_previous is not None and time <= self._requested_previous):
            raise CosimError('requested observations must be increasing exact times within the horizon')
        self._next_requested = time

    def _capture_requested(self, time):
        if self._next_requested is not None and time == self._next_requested:
            self._on_requested(time)
            self._requested_previous = time
            self._advance_requested()

    @measured('execution')
    def run(self) -> CosimRun:
        if self._used:
            raise CosimError("coordinator is single-use")
        self._used = True
        try:
            if self.cross:
                self.adapter.configure_cross_events(self.cross)
            if self.sampled_real:
                self.adapter.configure_samples(self.sampled_real)
            initial = self.adapter.initialize(self.a2d, self.d2a)
            if not isinstance(initial.time, Fraction) or initial.time != 0:
                raise CosimError("adapter initialization must return time zero", time=initial.time)
            self._record("analog-initialize", Fraction(0), 0)
            self._capture_observation(Fraction(0))
            sent: dict[str, int | float] = {}
            same_time_iterations = self._cycle(Fraction(0), initial, initial=True, sent=sent)
            self._capture_requested(Fraction(0))
            current = Fraction(0)
            while current < self.config.until_seconds:
                next_event = self.session.next_time()
                limit = self.config.until_seconds
                if next_event is not None:
                    limit = min(limit, next_event)
                if self._observation_index<len(self._observation_times):
                    limit=min(limit,self._observation_times[self._observation_index])
                execution_limit = limit
                if self._next_requested is not None:
                    limit = min(limit, self._next_requested)
                arrival = self.adapter.advance(limit)
                if arrival.time > limit:
                    raise CosimError("adapter advanced past requested limit", time=arrival.time)
                if arrival.time < current:
                    raise CosimError("adapter time moved backwards", time=arrival.time)
                fresh=self._fresh_cross(arrival)
                if arrival.time < limit and not arrival.notifications and not fresh:
                    raise CosimError("adapter returned early without a crossing", time=arrival.time)
                if arrival.time == current:
                    notifications = self._notifications(arrival, initial=False)
                    if not fresh and not any(self.session.state[b.target] != value for b, value in notifications):
                        raise CosimError(
                            "adapter returned at the current time without an A2D change",
                            time=arrival.time,
                            bridge_ids=tuple(binding.id for binding, _ in notifications),
                        )
                if arrival.time != current:
                    same_time_iterations = 0
                current = arrival.time
                self._capture_observation(current)
                self._record("analog-arrival", current, 0)
                capture_only = (current == self._next_requested and current < execution_limit
                                and not arrival.notifications and not fresh)
                if not capture_only:
                    same_time_iterations = self._cycle(
                        current, arrival, initial=False, sent=sent,
                        iteration_start=same_time_iterations,
                    )
                self._capture_requested(current)
            if self._observation_index!=len(self._observation_times):
                raise CosimError('missing requested observation endpoint',time=current)
            if self._next_requested is not None:
                raise CosimError('missing post-settle requested observation endpoint', time=current)
            state = tuple((declaration.name, self.session.state[declaration.name])
                          for declaration in self.module.declarations)
            events, assignments = self.session.physical_trace_bytes()
            return CosimRun(current, state, self.trace_bytes(), events, assignments)
        except CosimError:
            self.session.close()
            raise
        except Exception as error:
            self.session.close()
            raise CosimError(
                str(error), time=self.session.current_time,
                span=getattr(error, "span", None),
            ) from error

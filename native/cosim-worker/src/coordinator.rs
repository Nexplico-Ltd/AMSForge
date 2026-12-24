// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Backend-neutral arrival-first synchronization with immediate typed delivery.
use crate::{
    contracts::{
        AnalogAdapter, AnalogArrival, BindingSet, BridgeTransfer, D2AUpdate, RunSummary,
        RuntimeObserver, SyncRecord,
    },
    error::WorkerError,
    policy::{RuntimePolicy, Scalar, SourceSpan},
};
use amsforge_rust_runtime::{
    physical_delivery::{NativeUpdate, PhysicalCommit, PhysicalObserver},
    physical_queue::PhysicalEvent,
    physical_time::PhysicalTime,
    session::Session,
    values::{RuntimeError, Value},
};
use num_bigint::{BigInt, BigUint};
use num_traits::FromPrimitive;
use std::collections::{BTreeMap, BTreeSet};
fn error(message: impl Into<String>, time: &PhysicalTime) -> WorkerError {
    let mut e = WorkerError::new("co-simulation", message);
    e.time = Some(time.clone());
    e
}
/// Numeric equality follows Python mappings, including exact integer/real equality.
fn equal(a: &Scalar, b: &Scalar) -> bool {
    match (a, b) {
        (Scalar::Integer(a), Scalar::Integer(b)) => a == b,
        (Scalar::Real(a), Scalar::Real(b)) => a == b,
        (Scalar::Integer(a), Scalar::Real(b)) | (Scalar::Real(b), Scalar::Integer(a)) => {
            b.fract() == 0.0 && BigInt::from_f64(*b).is_some_and(|v| v == *a)
        }
    }
}
fn scalar(v: Value) -> Option<Scalar> {
    match v {
        Value::Integer(n) => Some(Scalar::Integer(n.into())),
        Value::Real(n) => Some(Scalar::Real(n)),
        Value::Uninitialized => None,
    }
}
fn number(v: &Scalar) -> String {
    match v {
        Scalar::Integer(n) => n.to_string(),
        Scalar::Real(v) => {
            let mut bytes = Vec::new();
            amsforge_rust_runtime::render::push_float(&mut bytes, *v);
            String::from_utf8(bytes).expect("ASCII number")
        }
    }
}
// Rust 1.75 does not support trait-object upcasting; preserve a typed forwarding borrow.
struct Delivery<'a>(&'a mut dyn RuntimeObserver);
impl PhysicalObserver for Delivery<'_> {
    fn event(&mut self, e: &PhysicalEvent) -> Result<(), RuntimeError> {
        self.0.event(e)
    }
    fn commit(&mut self, c: &PhysicalCommit) -> Result<(), RuntimeError> {
        self.0.commit(c)
    }
}
pub struct Coordinator<A: AnalogAdapter> {
    policy: RuntimePolicy,
    bindings: BindingSet,
    pub session: Session,
    pub adapter: A,
    indices: BTreeMap<String, usize>,
    spans: Vec<SourceSpan>,
    used: bool,
    sample_time: Option<PhysicalTime>,
    cross_consumed: BTreeMap<(String, BigUint), (PhysicalTime, i8)>,
    cross_high_water: BTreeMap<String, BigUint>,
    transfer_sequence: BigUint,
    dispatches: BigUint,
    iterations: BigUint,
    observation_times: Vec<PhysicalTime>,
    observation_index: usize,
    requested: Box<dyn Iterator<Item = Result<PhysicalTime, WorkerError>>>,
    next_requested: Option<PhysicalTime>,
    previous_requested: Option<PhysicalTime>,
}
impl<A: AnalogAdapter> Coordinator<A> {
    pub fn new(
        policy: RuntimePolicy,
        bindings: BindingSet,
        session: Session,
        adapter: A,
    ) -> Result<Self, WorkerError> {
        policy.validate()?;
        let zero = PhysicalTime::zero();
        if !bindings.cross.is_empty()
            && (!policy.event_time_tolerance_seconds.is_zero() || bindings.settle_d2a_before_a2d)
        {
            return Err(error(
                "source cross requires zero grouping and arrival-first ordering",
                &zero,
            ));
        }
        let descriptors = session.physical_cross_monitors();
        if descriptors.len() != bindings.cross.len()
            || bindings.cross.iter().any(|b| {
                !descriptors.iter().any(|m| {
                    m.id == b.id
                        && m.body_id == b.body_id
                        && crate::cross::direction(&b.direction).ok() == Some(m.direction)
                })
            })
        {
            return Err(error("cross bindings must match source descriptors", &zero));
        }
        // Bundle decoding verifies source semantics; this boundary also checks direct callers.
        let Some(core) = session.physical_policy() else {
            return Err(error("coordinator requires a physical session", &zero));
        };
        if core.period != policy.tick_period_seconds
            || core.horizon != policy.until_seconds
            || core.tolerance != policy.event_time_tolerance_seconds
            || core.limit != policy.max_events_per_time
            || session.terminal
        {
            return Err(error("physical session differs from runtime policy", &zero));
        }
        let binding_identity = |a: &BindingSet, b: &RuntimePolicy| {
            a.settle_d2a_before_a2d == b.settle_d2a_before_a2d
                && a.a2d == b.a2d
                && a.d2a == b.d2a
                && a.sampled_real == b.sampled_real
                && a.cross == b.cross
        };
        if !binding_identity(&bindings, &policy) {
            return Err(error("bindings differ from runtime policy", &zero));
        }
        if session
            .physical_external_symbols()
            .into_iter()
            .collect::<BTreeSet<_>>()
            != bindings
                .a2d
                .iter()
                .chain(&bindings.sampled_real)
                .map(|b| b.target.as_str())
                .collect::<BTreeSet<_>>()
        {
            return Err(error(
                "physical external ownership differs from bindings",
                &zero,
            ));
        }
        let indices: BTreeMap<_, _> = session
            .program
            .declarations
            .iter()
            .enumerate()
            .map(|(i, d)| (d.name.clone(), i))
            .collect();
        let mut targets = BTreeSet::new();
        let mut channels = BTreeSet::new();
        for b in &bindings.a2d {
            let i = indices
                .get(&b.target)
                .ok_or_else(|| error("A2D target is absent", &zero))?;
            let d = &session.program.declarations[*i];
            if !targets.insert(&b.target)
                || d.kind != "variable"
                || d.value_type != "integer"
                || d.initializer.is_some()
                || session
                    .program
                    .blocks
                    .iter()
                    .flatten()
                    .any(|s| s.target == Some(*i))
            {
                return Err(error(
                    "A2D target requires exclusive mutable integer ownership",
                    &zero,
                ));
            }
        }
        for b in &bindings.d2a {
            let i = indices
                .get(&b.source)
                .ok_or_else(|| error("D2A source is absent", &zero))?;
            let d = &session.program.declarations[*i];
            if !channels.insert(&b.channel)
                || d.kind != "variable"
                || !["integer", "real"].contains(&d.value_type.as_str())
            {
                return Err(error(
                    "D2A source must be a mutable numeric variable",
                    &zero,
                ));
            }
            for (i, (key, value)) in b.value_map.iter().enumerate() {
                key.finite_f64()?;
                value.finite_f64()?;
                if b.value_map[..i].iter().any(|(prior, _)| equal(prior, key)) {
                    return Err(error("duplicate mapping key in D2A value map", &zero));
                }
            }
        }
        channels.extend(bindings.a2d.iter().map(|b| &b.channel));
        for b in &bindings.sampled_real {
            let i = indices
                .get(&b.target)
                .ok_or_else(|| error("sampled-real target is absent", &zero))?;
            let d = &session.program.declarations[*i];
            if !targets.insert(&b.target)
                || !channels.insert(&b.channel)
                || d.kind != "variable"
                || d.value_type != "real"
                || d.initializer.is_some()
                || session
                    .program
                    .blocks
                    .iter()
                    .flatten()
                    .any(|s| s.target == Some(*i))
            {
                return Err(error(
                    "sampled-real target requires exclusive mutable real ownership",
                    &zero,
                ));
            }
        }
        Ok(Self {
            policy,
            bindings,
            session,
            adapter,
            indices,
            spans: vec![],
            used: false,
            sample_time: None,
            cross_consumed: BTreeMap::new(),
            cross_high_water: BTreeMap::new(),
            transfer_sequence: 0u32.into(),
            dispatches: 0u32.into(),
            iterations: 0u32.into(),
            observation_times: vec![],
            observation_index: 0,
            requested: Box::new(std::iter::empty()),
            next_requested: None,
            previous_requested: None,
        })
    }
    pub fn with_source_spans(mut self, spans: Vec<SourceSpan>) -> Result<Self, WorkerError> {
        if spans.len() != self.session.program.spans {
            return Err(WorkerError::input(
                "source span table differs from physical program",
            ));
        }
        for span in &spans {
            span.validate()?;
        }
        self.spans = spans;
        Ok(self)
    }
    pub fn set_observation_times(&mut self, times: Vec<PhysicalTime>) -> Result<(), WorkerError> {
        if self.used
            || times.iter().any(|t| t > &self.policy.until_seconds)
            || times.windows(2).any(|w| w[0] >= w[1])
        {
            return Err(error(
                "observation times must be increasing within the horizon",
                &PhysicalTime::zero(),
            ));
        }
        self.observation_times = times;
        self.observation_index = 0;
        Ok(())
    }
    pub fn set_requested(
        &mut self,
        times: Box<dyn Iterator<Item = Result<PhysicalTime, WorkerError>>>,
    ) -> Result<(), WorkerError> {
        if self.used {
            return Err(error(
                "coordinator is single-use",
                &self.session.physical_time(),
            ));
        }
        self.requested = times;
        self.previous_requested = None;
        let result = self.advance_requested();
        if result.is_err() {
            self.used = true;
            self.session.close();
        }
        result
    }
    fn advance_requested(&mut self) -> Result<(), WorkerError> {
        self.next_requested = self.requested.next().transpose()?;
        if self.next_requested.as_ref().is_some_and(|t| {
            t > &self.policy.until_seconds
                || self.previous_requested.as_ref().is_some_and(|p| t <= p)
        }) {
            return Err(error(
                "requested observations must be increasing exact times within the horizon",
                &self.session.physical_time(),
            ));
        }
        Ok(())
    }
    pub fn state(&self) -> Vec<(String, Value)> {
        self.session
            .program
            .declarations
            .iter()
            .zip(&self.session.state)
            .map(|(d, v)| (d.name.clone(), *v))
            .collect()
    }
    fn span_index(&self, span: &SourceSpan) -> usize {
        self.spans.iter().position(|s| s == span).unwrap_or(0)
    }
    fn mapped(&self, e: RuntimeError) -> WorkerError {
        let span = if e.has_source_span {
            self.spans.get(e.span_index).cloned()
        } else {
            None
        };
        let mut e: WorkerError = e.into();
        e.span = span;
        e.time = Some(self.session.physical_time());
        e
    }
    fn record(
        &self,
        out: &mut dyn RuntimeObserver,
        operation: &'static str,
        time: &PhysicalTime,
        iteration: &BigUint,
        bridge_id: Option<String>,
        value: Option<Scalar>,
    ) -> Result<(), WorkerError> {
        out.sync(&SyncRecord {
            operation,
            source: None,
            time: time.clone(),
            iteration: iteration.clone(),
            bridge_id,
            value,
        })
        .map_err(|e| self.mapped(e))
    }
    fn transfer(
        &mut self,
        out: &mut dyn RuntimeObserver,
        id: &str,
        direction: &'static str,
        value: Scalar,
        time: &PhysicalTime,
        iteration: &BigUint,
    ) -> Result<(), WorkerError> {
        out.transfer(&BridgeTransfer {
            bridge_id: id.into(),
            direction,
            value,
            time: time.clone(),
            iteration: iteration.clone(),
            sequence: self.transfer_sequence.clone(),
        })
        .map_err(|e| self.mapped(e))?;
        self.transfer_sequence += 1u32;
        Ok(())
    }
    fn notifications(
        &self,
        a: &AnalogArrival,
        initial: bool,
    ) -> Result<Vec<(usize, i32)>, WorkerError> {
        if a.time < self.session.physical_time() {
            return Err(error("adapter time moved backwards", &a.time));
        }
        let mut values = BTreeMap::new();
        for n in &a.notifications {
            if !self.bindings.a2d.iter().any(|b| b.id == n.bridge_id) {
                let mut e = error("adapter returned unknown A2D bridge", &a.time);
                e.bridge_ids.push(n.bridge_id.clone());
                return Err(e);
            }
            if values.insert(n.bridge_id.as_str(), n.value).is_some() {
                let mut e = error("adapter returned duplicate A2D bridge", &a.time);
                e.bridge_ids.push(n.bridge_id.clone());
                return Err(e);
            }
            if ![0, 1].contains(&n.value) {
                let mut e = error("A2D value must be binary 0 or 1", &a.time);
                e.bridge_ids.push(n.bridge_id.clone());
                return Err(e);
            }
        }
        if initial && values.len() != self.bindings.a2d.len() {
            let mut e = error("adapter initialization omitted A2D baselines", &a.time);
            e.bridge_ids = self
                .bindings
                .a2d
                .iter()
                .filter(|b| !values.contains_key(b.id.as_str()))
                .map(|b| b.id.clone())
                .collect();
            return Err(e);
        }
        Ok(self
            .bindings
            .a2d
            .iter()
            .enumerate()
            .filter_map(|(i, b)| values.get(b.id.as_str()).map(|v| (i, *v)))
            .collect())
    }
    fn a2d(
        &mut self,
        a: &AnalogArrival,
        initial: bool,
        iteration: &BigUint,
        out: &mut dyn RuntimeObserver,
    ) -> Result<(), WorkerError> {
        let notes = self.notifications(a, initial)?;
        let mut batch = vec![];
        for (i, value) in &notes {
            let b = &self.bindings.a2d[*i];
            let update = NativeUpdate {
                target: b.target.clone(),
                value: Value::Integer(*value),
                bridge_id: b.id.clone(),
                span_index: self.span_index(&b.span),
            };
            if initial {
                self.session
                    .initialize_native(update, &mut Delivery(out))
                    .map_err(|e| self.mapped(e))?;
            } else if self.session.state[self.indices[&b.target]] != Value::Integer(*value) {
                batch.push(update);
            }
            self.record(
                out,
                "a2d-commit",
                &a.time,
                iteration,
                Some(b.id.clone()),
                Some(Scalar::Integer((*value).into())),
            )?;
        }
        if !batch.is_empty() {
            self.session
                .commit_native_batch(batch, a.time.clone(), &mut Delivery(out))
                .map_err(|e| self.mapped(e))?;
        }
        for (i, value) in notes {
            let id = self.bindings.a2d[i].id.clone();
            self.transfer(
                out,
                &id,
                "a2d",
                Scalar::Integer(value.into()),
                &a.time,
                iteration,
            )?;
        }
        Ok(())
    }
    fn d2a(
        &self,
        time: &PhysicalTime,
        iteration: &BigUint,
        sent: &mut BTreeMap<String, Scalar>,
    ) -> Result<Vec<D2AUpdate>, WorkerError> {
        let mut updates = vec![];
        for b in &self.bindings.d2a {
            let value = scalar(self.session.state[self.indices[&b.source]]).ok_or_else(|| {
                let mut e = error(
                    format!(
                        "D2A source {} is uninitialized after first DES drain",
                        b.source
                    ),
                    time,
                );
                e.span = Some(b.span.clone());
                e.iteration = Some(iteration.clone());
                e.bridge_ids.push(b.id.clone());
                e
            })?;
            let output = b
                .value_map
                .iter()
                .find(|(key, _)| equal(key, &value))
                .map(|(_, v)| v)
                .ok_or_else(|| {
                    let mut e = error(
                        format!("D2A source value {} has no mapping", number(&value)),
                        time,
                    );
                    e.span = Some(b.span.clone());
                    e.iteration = Some(iteration.clone());
                    e.bridge_ids.push(b.id.clone());
                    e
                })?;
            if sent
                .get(&b.id)
                .map_or(true, |previous| !equal(previous, output))
            {
                updates.push(D2AUpdate {
                    bridge_id: b.id.clone(),
                    channel: b.channel.clone(),
                    value: output.clone(),
                });
                sent.insert(b.id.clone(), output.clone());
            }
        }
        Ok(updates)
    }
    fn apply(
        &mut self,
        time: &PhysicalTime,
        iteration: &BigUint,
        sent: &mut BTreeMap<String, Scalar>,
        out: &mut dyn RuntimeObserver,
    ) -> Result<(), WorkerError> {
        let updates = self.d2a(time, iteration, sent)?;
        if !updates.is_empty() {
            self.adapter.apply_updates(time, &updates)?;
            for u in updates {
                self.transfer(out, &u.bridge_id, "d2a", u.value.clone(), time, iteration)?;
                self.record(
                    out,
                    "d2a-apply",
                    time,
                    iteration,
                    Some(u.bridge_id),
                    Some(u.value),
                )?;
            }
        }
        Ok(())
    }
    fn drain(
        &mut self,
        time: &PhysicalTime,
        out: &mut dyn RuntimeObserver,
    ) -> Result<(), WorkerError> {
        loop {
            let batch = self
                .session
                .drain_native_at(time.clone(), 4096, &mut Delivery(out))
                .map_err(|e| self.mapped(e))?;
            self.dispatches += batch.completed_dispatches;
            if batch.completed_dispatches < 4096 {
                break;
            }
        }
        Ok(())
    }
    fn fresh_cross(
        &self,
        arrival: &AnalogArrival,
    ) -> Result<Vec<crate::contracts::CrossNotification>, WorkerError> {
        let mut fresh = Vec::new();
        for n in crate::cross::validate_notifications(arrival, &self.bindings.cross)? {
            let key = (n.monitor_id.clone(), n.observation_id.clone());
            let payload = (arrival.time.clone(), n.direction);
            if let Some(previous) = self.cross_consumed.get(&key) {
                if previous != &payload {
                    return Err(error(
                        "cross observation replay changed its payload",
                        &arrival.time,
                    ));
                }
                continue;
            }
            if self
                .cross_high_water
                .get(&n.monitor_id)
                .is_some_and(|high| n.observation_id <= *high)
            {
                return Err(error("stale cross observation identity", &arrival.time));
            }
            fresh.push(n);
        }
        Ok(fresh)
    }
    fn activate_cross(
        &mut self,
        n: &crate::contracts::CrossNotification,
        time: &PhysicalTime,
        iteration: &BigUint,
        out: &mut dyn RuntimeObserver,
    ) -> Result<(), WorkerError> {
        let binding = self
            .bindings
            .cross
            .iter()
            .find(|b| b.id == n.monitor_id)
            .expect("validated source monitor");
        let body = binding.body_id.clone();
        self.session
            .activate_cross(&body, time.clone(), &n.monitor_id, n.observation_id.clone())
            .map_err(|e| self.mapped(e))?;
        self.cross_consumed.insert(
            (n.monitor_id.clone(), n.observation_id.clone()),
            (time.clone(), n.direction),
        );
        self.cross_high_water
            .insert(n.monitor_id.clone(), n.observation_id.clone());
        out.sync(&SyncRecord {
            time: time.clone(),
            iteration: iteration.clone(),
            operation: "cross-activate",
            bridge_id: None,
            value: None,
            source: Some(crate::contracts::CrossActivation {
                monitor_id: n.monitor_id.clone(),
                body_id: body,
                direction: n.direction,
                observation_id: n.observation_id.clone(),
            }),
        })
        .map_err(|e| self.mapped(e))
    }
    fn sample(
        &mut self,
        time: &PhysicalTime,
        iteration: &BigUint,
        out: &mut dyn RuntimeObserver,
    ) -> Result<(), WorkerError> {
        let samples = self.adapter.sample_at(time)?;
        let mut values = BTreeMap::new();
        for sample in samples {
            if !self
                .bindings
                .sampled_real
                .iter()
                .any(|b| b.id == sample.bridge_id)
            {
                return Err(error("unknown or invalid sampled-real bridge", time));
            }
            if values
                .insert(sample.bridge_id.clone(), sample.value)
                .is_some()
            {
                let mut e = error("duplicate sampled-real bridge", time);
                e.bridge_ids.push(sample.bridge_id);
                return Err(e);
            }
            if !sample.value.is_finite() {
                let mut e = error("sampled-real value must be finite binary64", time);
                e.bridge_ids.push(sample.bridge_id);
                return Err(e);
            }
        }
        if values.len() != self.bindings.sampled_real.len() {
            let mut e = error("adapter omitted sampled-real values", time);
            e.bridge_ids = self
                .bindings
                .sampled_real
                .iter()
                .filter(|b| !values.contains_key(&b.id))
                .map(|b| b.id.clone())
                .collect();
            return Err(e);
        }
        let updates = self
            .bindings
            .sampled_real
            .iter()
            .map(|b| NativeUpdate {
                target: b.target.clone(),
                bridge_id: b.id.clone(),
                value: Value::Real(values[&b.id]),
                span_index: self.span_index(&b.span),
            })
            .collect();
        self.session
            .sample_native_batch(updates, time.clone(), &mut Delivery(out))
            .map_err(|e| self.mapped(e))?;
        self.sample_time = Some(time.clone());
        for b in self.bindings.sampled_real.clone() {
            let value = Scalar::Real(values[&b.id]);
            self.transfer(out, &b.id, "sampled_real", value.clone(), time, iteration)?;
            self.record(
                out,
                "sampled-real-commit",
                time,
                iteration,
                Some(b.id),
                Some(value),
            )?;
        }
        Ok(())
    }
    fn cycle(
        &mut self,
        time: &PhysicalTime,
        mut arrival: AnalogArrival,
        mut initial: bool,
        mut iteration: BigUint,
        sent: &mut BTreeMap<String, Scalar>,
        out: &mut dyn RuntimeObserver,
    ) -> Result<BigUint, WorkerError> {
        self.fresh_cross(&arrival)?;
        if !self.bindings.sampled_real.is_empty()
            && self
                .sample_time
                .as_ref()
                .map_or(true, |previous| time > previous)
        {
            self.sample(time, &iteration, out)?;
        }
        if self.bindings.settle_d2a_before_a2d
            && !initial
            && self
                .session
                .next_physical_time()
                .is_some_and(|t| t <= *time)
        {
            self.notifications(&arrival, false)?;
            self.drain(time, out)?;
            self.record(out, "input-des-drain", time, &iteration, None, None)?;
            self.apply(time, &iteration, sent, out)?;
            let latest = self.adapter.reevaluate(time)?;
            if latest.time != *time {
                return Err(error("input settling must remain at current time", time));
            }
            self.notifications(&latest, false)?;
            let mut merged: BTreeMap<_, _> = arrival
                .notifications
                .into_iter()
                .map(|n| (n.bridge_id.clone(), n))
                .collect();
            for n in latest.notifications {
                merged.insert(n.bridge_id.clone(), n);
            }
            arrival = AnalogArrival {
                time: time.clone(),
                notifications: self
                    .bindings
                    .a2d
                    .iter()
                    .filter_map(|b| merged.remove(&b.id))
                    .collect(),
                cross_notifications: vec![],
            };
        }
        while iteration < self.policy.max_same_time_iterations {
            let fresh = self.fresh_cross(&arrival)?;
            self.a2d(&arrival, initial, &iteration, out)?;
            for n in fresh {
                self.activate_cross(&n, time, &iteration, out)?;
            }
            self.drain(time, out)?;
            self.record(out, "des-drain", time, &iteration, None, None)?;
            self.apply(time, &iteration, sent, out)?;
            self.record(out, "analog-reevaluate", time, &iteration, None, None)?;
            arrival = self.adapter.reevaluate(time)?;
            if arrival.time != *time {
                let mut e = error("adapter reevaluation must remain at current time", time);
                e.bridge_ids = self.bindings.a2d.iter().map(|b| b.id.clone()).collect();
                return Err(e);
            }
            let notes = self.notifications(&arrival, false)?;
            let changed = notes.iter().any(|(i, v)| {
                self.session.state[self.indices[&self.bindings.a2d[*i].target]]
                    != Value::Integer(*v)
            });
            self.iterations += 1u32;
            iteration += 1u32;
            if !changed && self.fresh_cross(&arrival)?.is_empty() {
                return Ok(iteration);
            }
            initial = false;
        }
        let mut e = error("same-time co-simulation iteration limit exceeded", time);
        e.iteration = Some(self.policy.max_same_time_iterations.clone());
        e.bridge_ids = self
            .bindings
            .a2d
            .iter()
            .map(|b| b.id.clone())
            .chain(self.bindings.d2a.iter().map(|b| b.id.clone()))
            .chain(self.bindings.cross.iter().map(|b| b.id.clone()))
            .collect();
        e.span = self.bindings.cross.first().map(|b| b.span.clone());
        Err(e)
    }
    fn observe(
        &mut self,
        time: &PhysicalTime,
        out: &mut dyn RuntimeObserver,
    ) -> Result<(), WorkerError> {
        if self.observation_times.get(self.observation_index) == Some(time) {
            out.observation(time, &self.state())
                .map_err(|e| self.mapped(e))?;
            self.observation_index += 1;
        }
        Ok(())
    }
    fn requested(
        &mut self,
        time: &PhysicalTime,
        out: &mut dyn RuntimeObserver,
    ) -> Result<(), WorkerError> {
        if self.next_requested.as_ref() == Some(time) {
            out.requested(time, &self.state())
                .map_err(|e| self.mapped(e))?;
            self.previous_requested = Some(time.clone());
            self.advance_requested()?;
        }
        Ok(())
    }
    pub fn run(&mut self, out: &mut dyn RuntimeObserver) -> Result<RunSummary, WorkerError> {
        if self.used {
            return Err(error(
                "coordinator is single-use",
                &self.session.physical_time(),
            ));
        }
        self.used = true;
        let result = self.execute(out);
        if result.is_err() {
            self.session.close();
        }
        result
    }
    fn execute(&mut self, out: &mut dyn RuntimeObserver) -> Result<RunSummary, WorkerError> {
        let zero = PhysicalTime::zero();
        let initial = self.adapter.initialize()?;
        if initial.time != zero {
            return Err(error(
                "adapter initialization must return time zero",
                &initial.time,
            ));
        }
        crate::boundary::begin_if_armed();
        self.record(out, "analog-initialize", &zero, &0u32.into(), None, None)?;
        self.observe(&zero, out)?;
        let mut sent = BTreeMap::new();
        let mut iterations = self.cycle(&zero, initial, true, 0u32.into(), &mut sent, out)?;
        self.requested(&zero, out)?;
        let mut current = zero;
        while current < self.policy.until_seconds {
            let mut execution_limit = self.policy.until_seconds.clone();
            if let Some(t) = self.session.next_physical_time() {
                execution_limit = execution_limit.min(t);
            }
            if let Some(t) = self.observation_times.get(self.observation_index) {
                execution_limit = execution_limit.min(t.clone());
            }
            let limit = self.next_requested.as_ref().map_or_else(
                || execution_limit.clone(),
                |t| execution_limit.clone().min(t.clone()),
            );
            let arrival = self.adapter.advance(&limit)?;
            if arrival.time > limit {
                return Err(error(
                    "adapter advanced past requested limit",
                    &arrival.time,
                ));
            }
            if arrival.time < current {
                return Err(error("adapter time moved backwards", &arrival.time));
            }
            let fresh = self.fresh_cross(&arrival)?;
            if arrival.time < limit && arrival.notifications.is_empty() && fresh.is_empty() {
                return Err(error(
                    "adapter returned early without a crossing",
                    &arrival.time,
                ));
            }
            if arrival.time == current {
                let notes = self.notifications(&arrival, false)?;
                if fresh.is_empty()
                    && !notes.iter().any(|(i, v)| {
                        self.session.state[self.indices[&self.bindings.a2d[*i].target]]
                            != Value::Integer(*v)
                    })
                {
                    let mut e = error(
                        "adapter returned at the current time without an A2D change",
                        &arrival.time,
                    );
                    e.bridge_ids = notes
                        .iter()
                        .map(|(i, _)| self.bindings.a2d[*i].id.clone())
                        .collect();
                    return Err(e);
                }
            }
            if arrival.time != current {
                iterations = 0u32.into();
            }
            current = arrival.time.clone();
            self.observe(&current, out)?;
            self.record(out, "analog-arrival", &current, &0u32.into(), None, None)?;
            let capture_only = self.next_requested.as_ref() == Some(&current)
                && current < execution_limit
                && arrival.notifications.is_empty()
                && fresh.is_empty();
            if !capture_only {
                iterations = self.cycle(&current, arrival, false, iterations, &mut sent, out)?;
            }
            self.requested(&current, out)?;
        }
        if self.observation_index != self.observation_times.len() {
            return Err(error("missing requested observation endpoint", &current));
        }
        if self.next_requested.is_some() {
            return Err(error(
                "missing post-settle requested observation endpoint",
                &current,
            ));
        }
        Ok(RunSummary {
            final_time: current,
            state: self.state(),
            dispatches: self.dispatches.clone(),
            iterations: self.iterations.clone(),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::contracts::{A2DNotification, SampledReal};
    use crate::policy::{InputBinding, Position};
    use amsforge_rust_runtime::physical_program::create_session;
    fn fixture() -> (RuntimePolicy, BindingSet, Session) {
        let program = serde_json::json!({"protocol":4,"schema":"1.7","name":"m","spans":1,
            "declarations":[{"id":"d0","name":"clk","kind":"variable","value_type":"integer","span":0,"initializer":null,"origin":null},{"id":"d1","name":"out","kind":"variable","value_type":"integer","span":0,"initializer":null,"origin":null},{"id":"d2","name":"idle","kind":"variable","value_type":"integer","span":0,"initializer":null,"origin":null}],
            "expressions":[{"id":"e","kind":"literal","value_type":"integer","span":0,"operands":[],"literal":{"$integer":"0"},"symbol":null,"operator":null,"origin":null}],
            "blocks":[[{"id":"s","op":"assign","span":0,"origin":null,"target":1,"value":0,"ticks":null,"ticks_expr":null,"then_block":null,"else_block":null,"items":null}]],
            "processes":[{"id":"p","kind":"initial","span":0,"block":0,"origin":null,"triggers":[]}],
            "physical":{"period":["1","1"],"horizon":["3","1"],"tolerance":["0","1"],"limit":"10","external_symbols":["clk"]}});
        let span = SourceSpan {
            path: "native.vams".into(),
            start: Position {
                offset: 0,
                line: 1,
                column: 1,
            },
            end: Position {
                offset: 1,
                line: 1,
                column: 2,
            },
        };
        let bindings = BindingSet {
            a2d: vec![InputBinding {
                id: "sense".into(),
                target: "clk".into(),
                channel: "clock".into(),
                span,
            }],
            d2a: vec![],
            sampled_real: vec![],
            cross: vec![],
            settle_d2a_before_a2d: false,
        };
        let time = |n| PhysicalTime::new(BigUint::from(n), 1u32.into()).unwrap();
        let policy = RuntimePolicy {
            tick_period_seconds: time(1u32),
            until_seconds: time(3u32),
            event_time_tolerance_seconds: PhysicalTime::zero(),
            max_same_time_iterations: 4u32.into(),
            max_events_per_time: 16u32.into(),
            until_tick: 3u32.into(),
            settle_d2a_before_a2d: false,
            a2d: bindings.a2d.clone(),
            d2a: vec![],
            sampled_real: vec![],
            cross: vec![],
            required_capabilities: vec![],
        };
        (
            policy,
            bindings,
            create_session(&serde_json::to_vec(&program).unwrap(), None).unwrap(),
        )
    }
    struct Adapter {
        invalid: bool,
    }
    impl AnalogAdapter for Adapter {
        fn initialize(&mut self) -> Result<AnalogArrival, WorkerError> {
            Ok(AnalogArrival {
                time: PhysicalTime::zero(),
                notifications: vec![A2DNotification {
                    bridge_id: "sense".into(),
                    value: 0,
                }],
                cross_notifications: vec![],
            })
        }
        fn advance(&mut self, t: &PhysicalTime) -> Result<AnalogArrival, WorkerError> {
            let mut a = self.reevaluate(t)?;
            if self.invalid {
                a.notifications = vec![
                    A2DNotification {
                        bridge_id: "sense".into(),
                        value: 1,
                    },
                    A2DNotification {
                        bridge_id: "invalid".into(),
                        value: 0,
                    },
                ];
            }
            Ok(a)
        }
        fn apply_updates(&mut self, _: &PhysicalTime, _: &[D2AUpdate]) -> Result<(), WorkerError> {
            Ok(())
        }
        fn reevaluate(&mut self, t: &PhysicalTime) -> Result<AnalogArrival, WorkerError> {
            Ok(AnalogArrival {
                time: t.clone(),
                notifications: vec![],
                cross_notifications: vec![],
            })
        }
        fn sample_at(&mut self, _: &PhysicalTime) -> Result<Vec<SampledReal>, WorkerError> {
            Ok(vec![])
        }
    }
    #[derive(Default)]
    struct Observe {
        fail: bool,
        commits: usize,
    }
    impl PhysicalObserver for Observe {
        fn event(&mut self, _: &PhysicalEvent) -> Result<(), RuntimeError> {
            Ok(())
        }
        fn commit(&mut self, _: &PhysicalCommit) -> Result<(), RuntimeError> {
            self.commits += 1;
            if self.fail {
                Err(RuntimeError::context_free("output failure"))
            } else {
                Ok(())
            }
        }
    }
    impl RuntimeObserver for Observe {
        fn sync(&mut self, _: &SyncRecord) -> Result<(), RuntimeError> {
            Ok(())
        }
        fn transfer(&mut self, _: &BridgeTransfer) -> Result<(), RuntimeError> {
            Ok(())
        }
    }
    #[test]
    fn invalid_late_a2d_batch_is_atomic() {
        let (p, b, s) = fixture();
        let mut c = Coordinator::new(p, b, s, Adapter { invalid: true }).unwrap();
        let mut o = Observe::default();
        assert!(c.run(&mut o).is_err());
        assert_eq!(c.state()[0].1, Value::Integer(0));
        assert_eq!(o.commits, 2);
        assert!(c.session.terminal);
    }
    #[test]
    fn observer_failure_is_terminal_and_coordinator_is_single_use() {
        let (p, b, s) = fixture();
        let mut c = Coordinator::new(p, b, s, Adapter { invalid: false }).unwrap();
        let mut o = Observe {
            fail: true,
            commits: 0,
        };
        assert!(c.run(&mut o).is_err());
        assert!(c.session.terminal);
        let count = o.commits;
        assert!(c.run(&mut o).is_err());
        assert_eq!(count, o.commits);
    }
    #[test]
    fn mismatched_session_policy_is_rejected_before_execution() {
        let (mut p, b, s) = fixture();
        p.event_time_tolerance_seconds = PhysicalTime::new(1u32.into(), 10u32.into()).unwrap();
        assert!(Coordinator::new(p, b, s, Adapter { invalid: false }).is_err());
    }
    #[test]
    fn missing_registered_external_is_rejected_before_baseline() {
        let (p, mut b, s) = fixture();
        let mut p = p;
        b.a2d[0].target = "idle".into();
        p.a2d = b.a2d.clone();
        assert!(Coordinator::new(p, b, s, Adapter { invalid: false }).is_err());
    }
    #[test]
    fn source_cross_unsupported_tie_and_grouping_fail_before_execution() {
        for source_first in [false, true] {
            let (mut p, mut b, s) = fixture();
            b.cross.push(crate::policy::CrossBinding {
                id: "c0".into(),
                body_id: "pc".into(),
                direction: Scalar::Integer(0.into()),
                span: b.a2d[0].span.clone(),
            });
            p.cross = b.cross.clone();
            if source_first {
                b.settle_d2a_before_a2d = true;
                p.settle_d2a_before_a2d = true;
            } else {
                p.event_time_tolerance_seconds =
                    PhysicalTime::new(1u32.into(), 10u32.into()).unwrap();
            }
            let e = match Coordinator::new(p, b, s, Adapter { invalid: false }) {
                Ok(_) => panic!("unsupported source policy accepted"),
                Err(e) => e,
            };
            assert_eq!(
                e.message,
                "source cross requires zero grouping and arrival-first ordering"
            );
        }
    }
    #[test]
    fn integer_float_maps_use_exact_python_equality() {
        assert!(equal(&Scalar::Integer(0.into()), &Scalar::Real(-0.0)));
        assert!(equal(&Scalar::Integer(1.into()), &Scalar::Real(1.0)));
        assert!(!equal(
            &Scalar::Integer(BigInt::from(9007199254740993i64)),
            &Scalar::Real(9007199254740992.0)
        ));
    }
    #[test]
    fn malformed_requested_endpoints_cannot_execute() {
        let (p, b, s) = fixture();
        let mut c = Coordinator::new(p, b, s, Adapter { invalid: false }).unwrap();
        assert!(c
            .set_requested(Box::new(std::iter::once(Ok(PhysicalTime::new(
                4u32.into(),
                1u32.into()
            )
            .unwrap()))))
            .is_err());
        let mut o = Observe::default();
        assert!(c.run(&mut o).is_err());
        assert_eq!(o.commits, 0);
    }
}

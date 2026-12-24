// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Stable nominal ordering with exact effective dispatch boundaries.
use crate::{physical_time::PhysicalTime, queue::Phase, values::RuntimeError};
use num_bigint::BigUint;
use num_traits::Zero;
use std::cmp::Reverse;
use std::collections::BinaryHeap;

#[derive(Clone, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub struct PhysicalEvent {
    pub nominal_time: PhysicalTime,
    pub delta: BigUint,
    pub phase: Phase,
    pub sequence: BigUint,
    pub id: String,
    pub effective_time: Option<PhysicalTime>,
}
impl PhysicalEvent {
    pub fn time(&self) -> &PhysicalTime {
        self.effective_time.as_ref().unwrap_or(&self.nominal_time)
    }
}
#[derive(Debug)]
pub struct PhysicalQueue {
    heap: BinaryHeap<Reverse<PhysicalEvent>>,
    pub current: Option<PhysicalEvent>,
    sequence: BigUint,
    last_boundary: Option<PhysicalTime>,
    last_event: Option<String>,
    count: BigUint,
    limit: BigUint,
}
impl PhysicalQueue {
    pub fn new(limit: BigUint) -> Result<Self, RuntimeError> {
        if limit.is_zero() {
            return Err(RuntimeError::new("max_events_per_time must be a positive integer", 0));
        }
        Ok(Self { heap: BinaryHeap::new(), current: None, sequence: BigUint::zero(),
            last_boundary: None, last_event: None, count: BigUint::zero(), limit })
    }
    fn push(&mut self, id: String, nominal_time: PhysicalTime, delta: BigUint,
            phase: Phase) -> Result<PhysicalEvent, RuntimeError> {
        if id.is_empty() { return Err(RuntimeError::new("event_id must be a nonempty string", 0)); }
        let event = PhysicalEvent { nominal_time, delta, phase, sequence: self.sequence.clone(),
            id, effective_time: None };
        self.sequence += 1u32;
        self.heap.push(Reverse(event.clone()));
        Ok(event)
    }
    pub fn schedule(&mut self, id: String, time: PhysicalTime, phase: Phase) -> Result<PhysicalEvent, RuntimeError> {
        let delta = match &self.current {
            Some(current) if &time < current.time() => {
                return Err(RuntimeError::new(format!("cannot schedule at past time {time}"), 0));
            }
            Some(current) if &time == current.time() => &current.delta + BigUint::from(u32::from(phase < current.phase)),
            _ => BigUint::zero(),
        };
        self.push(id, time, delta, phase)
    }
    pub fn schedule_next_delta(&mut self, id: String, phase: Phase) -> Result<PhysicalEvent, RuntimeError> {
        let c = self.current.as_ref().ok_or_else(|| RuntimeError::new("next-delta scheduling requires a dispatched event", 0))?;
        self.push(id, c.nominal_time.clone(), &c.delta + 1u32, phase)
    }
    pub fn schedule_current_bucket(&mut self, id: String, phase: Phase) -> Result<PhysicalEvent, RuntimeError> {
        let c = self.current.as_ref().ok_or_else(|| RuntimeError::new("same-time scheduling requires a dispatched event", 0))?;
        self.push(id, c.nominal_time.clone(), c.delta.clone(), phase)
    }
    pub fn prepare_external_commit(&mut self, time: PhysicalTime) -> Result<PhysicalEvent, RuntimeError> {
        let delta = match &self.current {
            Some(c) if c.time() == &time => &c.delta + 1u32,
            _ => BigUint::zero(),
        };
        let event = PhysicalEvent { nominal_time: time.clone(), effective_time: Some(time),
            delta, phase: Phase::Active, sequence: self.sequence.clone(), id: "__bridge_commit__".into() };
        self.sequence += 1u32;
        self.current = Some(event.clone());
        Ok(event)
    }
    pub fn peek_next_time(&self) -> Option<&PhysicalTime> {
        self.heap.peek().map(|e| &e.0.nominal_time)
    }
    pub fn peek(&self) -> Option<&PhysicalEvent> { self.heap.peek().map(|e| &e.0) }
    pub fn pop_at(&mut self, boundary: &PhysicalTime, tolerance: &PhysicalTime, horizon: &PhysicalTime)
        -> Result<Option<PhysicalEvent>, RuntimeError> {
        let pending = match self.peek() { Some(e) => e, None => return Ok(None) };
        if boundary > horizon || &pending.nominal_time > horizon || pending.nominal_time > boundary.add(tolerance) {
            return Ok(None);
        }
        let count = if self.last_boundary.as_ref() == Some(boundary) { self.count.clone() } else { BigUint::zero() };
        if count >= self.limit {
            return Err(RuntimeError::context_free(format!("dispatch limit exceeded at time {boundary}; last event {}",
                self.last_event.as_deref().unwrap_or("None"))));
        }
        let mut event = self.heap.pop().expect("pending event").0;
        event.effective_time = Some(boundary.clone());
        self.count = count + 1u32;
        self.last_boundary = Some(boundary.clone());
        self.last_event = Some(event.id.clone());
        self.current = Some(event.clone());
        Ok(Some(event))
    }
}

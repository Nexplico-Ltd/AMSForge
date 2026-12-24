// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use crate::values::RuntimeError;
use num_bigint::BigUint;
use num_traits::Zero;
use std::cmp::Reverse;
use std::collections::BinaryHeap;

#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub enum Phase {
    Active,
    Nba,
}
impl Phase {
    pub fn name(self) -> &'static str {
        match self {
            Self::Active => "active",
            Self::Nba => "nonblocking-update",
        }
    }
}
#[derive(Clone, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub struct Event {
    pub tick: BigUint,
    pub delta: BigUint,
    pub phase: Phase,
    pub sequence: BigUint,
    pub id: String,
}
#[derive(Debug)]
pub struct Queue {
    heap: BinaryHeap<Reverse<Event>>,
    pub current: Option<Event>,
    sequence: BigUint,
    last_tick: Option<BigUint>,
    count: BigUint,
    limit: BigUint,
}
impl Queue {
    pub fn new(limit: BigUint) -> Self {
        Self {
            heap: BinaryHeap::new(),
            current: None,
            sequence: BigUint::zero(),
            last_tick: None,
            count: BigUint::zero(),
            limit,
        }
    }
    fn push(
        &mut self,
        id: String,
        tick: BigUint,
        delta: BigUint,
        phase: Phase,
    ) -> Result<Event, RuntimeError> {
        if id.is_empty() {
            return Err(RuntimeError::new("event_id must be a nonempty string", 0));
        }
        let e = Event {
            tick,
            delta,
            phase,
            sequence: self.sequence.clone(),
            id,
        };
        self.sequence += 1u32;
        self.heap.push(Reverse(e.clone()));
        Ok(e)
    }
    pub fn schedule(
        &mut self,
        id: String,
        tick: BigUint,
        phase: Phase,
    ) -> Result<Event, RuntimeError> {
        let mut delta = BigUint::zero();
        if let Some(c) = &self.current {
            if tick < c.tick {
                return Err(RuntimeError::new(
                    format!("cannot schedule at past tick {}", tick),
                    0,
                ));
            }
            if tick == c.tick {
                delta = &c.delta + BigUint::from(u32::from(phase < c.phase));
            }
        }
        self.push(id, tick, delta, phase)
    }
    pub fn schedule_next_delta(&mut self, id: String, phase: Phase) -> Result<Event, RuntimeError> {
        let c = self.current.as_ref().ok_or_else(|| {
            RuntimeError::new("next-delta scheduling requires a dispatched event", 0)
        })?;
        self.push(id, c.tick.clone(), &c.delta + 1u32, phase)
    }
    pub fn peek(&self) -> Option<&Event> {
        self.heap.peek().map(|v| &v.0)
    }
    pub fn pop(&mut self) -> Result<Option<Event>, RuntimeError> {
        let next = match self.peek() {
            None => return Ok(None),
            Some(e) => e,
        };
        let count = if self.last_tick.as_ref() == Some(&next.tick) {
            self.count.clone()
        } else {
            BigUint::zero()
        };
        if count >= self.limit {
            return Err(RuntimeError::new(
                format!(
                    "dispatch limit exceeded at tick {}; last event {}",
                    next.tick,
                    self.current.as_ref().map_or("None", |e| e.id.as_str())
                ),
                0,
            ));
        }
        let e = self.heap.pop().unwrap().0;
        self.last_tick = Some(e.tick.clone());
        self.count = count + 1u32;
        self.current = Some(e.clone());
        Ok(Some(e))
    }
}

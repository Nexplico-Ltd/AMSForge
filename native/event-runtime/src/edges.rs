// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use crate::{
    program::Program,
    values::{RuntimeError, Value},
};
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum EdgeState {
    Waiting,
    Queued,
    Running,
    RunningPending,
}
pub struct Edges {
    pub states: Vec<EdgeState>,
    subscribers: Vec<Vec<usize>>,
}
impl Edges {
    pub fn new(p: &Program, state: &[Value]) -> Result<Self, RuntimeError> {
        let mut subscribers = vec![Vec::new(); p.declarations.len()];
        let mut order = Vec::new();
        for (i, process) in p.processes.iter().enumerate() {
            for t in &process.triggers {
                if subscribers[t.symbol].is_empty() {
                    order.push(t.symbol);
                }
                if !subscribers[t.symbol].contains(&i) { subscribers[t.symbol].push(i); }
            }
        }
        // Report in first-subscription order, matching the Python reference.
        for &n in &order {
            if !matches!(
                state[n],
                Value::Uninitialized | Value::Integer(0) | Value::Integer(1)
            ) {
                return Err(RuntimeError::new(
                    "watched variable must be binary 0 or 1",
                    p.declarations[n].span,
                ));
            }
        }
        Ok(Self {
            states: vec![EdgeState::Waiting; p.processes.len()],
            subscribers,
        })
    }
    pub fn validate_value(
        &self,
        n: usize,
        v: Value,
        span: usize,
        p: &Program,
    ) -> Result<(), RuntimeError> {
        if !self.subscribers[n].is_empty() && !matches!(v, Value::Integer(0) | Value::Integer(1)) {
            return Err(RuntimeError::new(
                format!(
                    "watched variable {} must be assigned binary 0 or 1",
                    p.declarations[n].name
                ),
                span,
            ));
        }
        Ok(())
    }
    pub fn commit(&mut self, n: usize, old: Value, value: Value, p: &Program) -> Vec<usize> {
        if old == Value::Uninitialized || old == value {
            return Vec::new();
        }
        let edge = if old == Value::Integer(0) && value == Value::Integer(1) {
            "posedge"
        } else {
            "negedge"
        };
        let mut ready = Vec::new();
        for i in &self.subscribers[n] {
            if !p.processes[*i].triggers.iter().any(|term| term.symbol == n && (term.edge == edge || term.edge == "change")) {
                continue;
            }
            match self.states[*i] {
                EdgeState::Waiting => {
                    self.states[*i] = EdgeState::Queued;
                    ready.push(*i);
                }
                EdgeState::Running | EdgeState::RunningPending if matches!(p.schema.as_str(), "1.10" | "1.11" | "1.12") => {
                    self.states[*i] = EdgeState::RunningPending
                }
                _ => {}
            }
        }
        ready
    }
    pub fn start(&mut self, i: usize) -> bool {
        if self.states[i] == EdgeState::Queued {
            self.states[i] = EdgeState::Running;
            true
        } else {
            false
        }
    }
    pub fn finish(&mut self, i: usize) -> bool {
        if self.states[i] == EdgeState::RunningPending {
            self.states[i] = EdgeState::Queued;
            true
        } else {
            self.states[i] = EdgeState::Waiting;
            false
        }
    }
}

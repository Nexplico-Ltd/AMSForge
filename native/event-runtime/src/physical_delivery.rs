// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Immediate typed delivery; observers apply backpressure without transport frames.
use crate::{
    physical_queue::PhysicalEvent,
    physical_time::PhysicalTime,
    queue::Phase,
    values::{RuntimeError, Value},
};
use num_bigint::BigUint;
#[derive(Clone, Debug)]
pub struct PhysicalCommit {
    pub target: String,
    pub value: Value,
    pub effective_time: PhysicalTime,
    pub nominal_time: Option<PhysicalTime>,
    pub sequence: BigUint,
    pub delta: Option<BigUint>,
    pub phase: Option<Phase>,
    pub process_id: String,
    pub statement_id: String,
    pub bridge_id: Option<String>,
    pub insertion_sequence: Option<BigUint>,
    pub span_index: usize,
}
pub trait PhysicalObserver {
    fn event(&mut self, event: &PhysicalEvent) -> Result<(), RuntimeError>;
    fn commit(&mut self, commit: &PhysicalCommit) -> Result<(), RuntimeError>;
}
#[derive(Clone, Debug)]
pub struct NativeUpdate {
    pub target: String,
    pub value: Value,
    pub bridge_id: String,
    pub span_index: usize,
}
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct DrainState {
    pub completed_dispatches: usize,
    pub at_horizon: bool,
    pub empty: bool,
}
impl PhysicalCommit {
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn dispatched(
        target: &str,
        value: Value,
        pid: &str,
        sid: &str,
        bridge: Option<&str>,
        event: &PhysicalEvent,
        sequence: &BigUint,
        span_index: usize,
    ) -> Self {
        Self {
            target: target.into(),
            value,
            effective_time: event.time().clone(),
            nominal_time: Some(event.nominal_time.clone()),
            sequence: sequence.clone(),
            delta: Some(event.delta.clone()),
            phase: Some(event.phase),
            process_id: pid.into(),
            statement_id: sid.into(),
            bridge_id: bridge.map(str::to_string),
            insertion_sequence: Some(event.sequence.clone()),
            span_index,
        }
    }
    pub(crate) fn external(
        update: &NativeUpdate,
        time: PhysicalTime,
        sequence: BigUint,
        baseline: bool,
    ) -> Self {
        Self {
            target: update.target.clone(),
            value: update.value,
            effective_time: time,
            nominal_time: None,
            sequence,
            delta: None,
            phase: None,
            process_id: format!("bridge:{}", update.bridge_id),
            statement_id: if baseline { "baseline" } else { "sampled-real" }.into(),
            bridge_id: Some(update.bridge_id.clone()),
            insertion_sequence: None,
            span_index: update.span_index,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        physical_output::{renderer_calls, reset_renderer_calls},
        physical_program::create_session,
    };
    use serde_json::json;
    struct Count {
        events: usize,
        commits: usize,
    }
    impl PhysicalObserver for Count {
        fn event(&mut self, _: &PhysicalEvent) -> Result<(), RuntimeError> {
            self.events += 1;
            Ok(())
        }
        fn commit(&mut self, _: &PhysicalCommit) -> Result<(), RuntimeError> {
            self.commits += 1;
            Ok(())
        }
    }
    #[test]
    fn native_delivery_does_not_build_physical_frames() {
        let bytes=serde_json::to_vec(&json!({"protocol":4,"schema":"1.7","name":"m","spans":1,
            "declarations":[{"id":"d","name":"x","kind":"variable","value_type":"integer","span":0,"initializer":null,"origin":null}],
            "expressions":[{"id":"e","kind":"literal","value_type":"integer","span":0,"operands":[],"literal":{"$integer":"1"},"symbol":null,"operator":null,"origin":null}],
            "blocks":[[{"id":"s","op":"assign","span":0,"origin":null,"target":0,"value":0,"ticks":null,"ticks_expr":null,"then_block":null,"else_block":null,"items":null}]],
            "processes":[{"id":"p","kind":"initial","span":0,"block":0,"origin":null,"triggers":[]}],
            "physical":{"period":["1","1"],"horizon":["1","1"],"tolerance":["0","1"],"limit":"64","external_symbols":[]}})).unwrap();
        let mut native = create_session(&bytes, None).unwrap();
        let mut count = Count {
            events: 0,
            commits: 0,
        };
        reset_renderer_calls();
        native
            .drain_native_at(PhysicalTime::zero(), 1, &mut count)
            .unwrap();
        assert_eq!((count.events, count.commits), (1, 1));
        assert_eq!(renderer_calls(), [0; 3]);
        let mut framed = create_session(&bytes, None).unwrap();
        framed.drain_at(PhysicalTime::zero(), 1, 100, 8192).unwrap();
        assert_eq!(renderer_calls(), [1; 3]);
    }
}

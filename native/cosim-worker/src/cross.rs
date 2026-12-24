// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Accepted strict-side history and atomic, source-ordered notification validation.
use crate::{
    contracts::{AnalogArrival, CrossNotification},
    error::WorkerError,
    policy::{CrossBinding, Scalar},
};
use amsforge_rust_runtime::values::Value;
use num_traits::Zero;
use std::collections::BTreeMap;
fn error(message: &str) -> WorkerError {
    WorkerError::new("co-simulation", message)
}
pub(crate) fn direction(value: &Scalar) -> Result<i8, WorkerError> {
    for v in [-1i8, 0, 1] {
        if *value == Scalar::Integer(v.into()) {
            return Ok(v);
        }
    }
    Err(error("invalid cross monitor direction"))
}
fn side(value: Value) -> Result<Option<i8>, WorkerError> {
    let value = match value {
        Value::Integer(v) => f64::from(v),
        Value::Real(v) if v.is_finite() => v,
        _ => return Err(error("cross observation must be finite numeric state")),
    };
    Ok(if value > 0.0 {
        Some(1)
    } else if value < 0.0 {
        Some(-1)
    } else {
        None
    })
}
pub struct CrossHistory {
    side: Option<i8>,
}
impl CrossHistory {
    pub fn initialize(value: Value) -> Result<Self, WorkerError> {
        Ok(Self { side: side(value)? })
    }
    pub fn side(&self) -> Option<i8> {
        self.side
    }
    pub fn accept(&mut self, value: Value, direction: i32) -> Result<Option<i32>, WorkerError> {
        if ![-1, 0, 1].contains(&direction) {
            return Err(error("invalid cross monitor direction"));
        }
        let Some(next) = side(value)? else {
            return Ok(None);
        };
        let previous = self.side;
        self.side = Some(next);
        Ok(
            if previous.is_some_and(|p| p != next) && [0, i32::from(next)].contains(&direction) {
                Some(i32::from(next))
            } else {
                None
            },
        )
    }
}
pub fn validate_notifications(
    arrival: &AnalogArrival,
    bindings: &[CrossBinding],
) -> Result<Vec<CrossNotification>, WorkerError> {
    let at = |mut e: WorkerError| {
        e.time = Some(arrival.time.clone());
        e
    };
    let mut known = BTreeMap::new();
    for b in bindings {
        if b.id.is_empty()
            || b.body_id.is_empty()
            || known.insert(b.id.as_str(), b).is_some()
            || direction(&b.direction).is_err()
            || b.span.validate().is_err()
        {
            return Err(at(error("invalid cross binding")));
        }
    }
    let mut seen = BTreeMap::new();
    for n in &arrival.cross_notifications {
        let Some(b) = known.get(n.monitor_id.as_str()) else {
            return Err(at(error("unknown or invalid cross notification")));
        };
        if seen.insert(n.monitor_id.as_str(), n).is_some()
            || ![-1, 1].contains(&n.direction)
            || ![0, n.direction].contains(&direction(&b.direction)?)
            || n.observation_id.is_zero()
        {
            let mut e = at(error("invalid or duplicate cross notification"));
            e.span = Some(b.span.clone());
            return Err(e);
        }
        if arrival.time.is_zero() {
            let mut e = at(error("cross cannot fire at time zero"));
            e.span = Some(b.span.clone());
            return Err(e);
        }
    }
    Ok(bindings
        .iter()
        .filter_map(|b| seen.get(b.id.as_str()).map(|n| (*n).clone()))
        .collect())
}

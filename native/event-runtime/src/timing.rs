// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Evaluate a computed delay once, without narrowing exact scheduler coordinates.
use crate::{program::Program, values::{evaluate, RuntimeError, Value}};
use num_bigint::BigUint;

pub fn evaluate_ticks(expression: usize, state: &[Value], program: &Program) -> Result<BigUint, RuntimeError> {
    match evaluate(expression, state, program)? {
        Value::Integer(value) if value >= 0 => Ok(BigUint::from(value as u32)),
        _ => Err(RuntimeError::new("computed delay must be a nonnegative integer", program.expressions[expression].span)),
    }
}

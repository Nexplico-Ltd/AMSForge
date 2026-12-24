// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use crate::program::Program;
use num_bigint::BigInt;
use num_traits::ToPrimitive;
use serde_json::{json, Value as Json};

#[derive(Clone, Debug)]
pub struct RuntimeError {
    pub category: String,
    pub message: String,
    pub span_index: usize,
    /// Native consumers distinguish source locations from legacy wire fallback zero.
    pub has_source_span: bool,
}
impl RuntimeError {
    pub fn new(message: impl Into<String>, span_index: usize) -> Self {
        Self {
            category: "execution".into(),
            message: message.into(),
            span_index,
            has_source_span: true,
        }
    }
    pub fn context_free(message:impl Into<String>)->Self {
        Self{category:"execution".into(),message:message.into(),span_index:0,has_source_span:false}
    }
    pub fn wire(&self) -> Json {
        json!({"kind":"error","category":self.category,"message":self.message,"span_index":wire_int(self.span_index)})
    }
}
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Value {
    Integer(i32),
    Real(f64),
    Uninitialized,
}
impl Value {
    pub fn wire(self) -> Json {
        match self {
            Self::Integer(v) => signed_wire(v),
            Self::Real(v) => json!({"$real":format!("{:016x}",v.to_bits())}),
            Self::Uninitialized => Json::Null,
        }
    }
    pub fn number(self) -> f64 {
        match self {
            Self::Integer(v) => v as f64,
            Self::Real(v) => v,
            Self::Uninitialized => unreachable!(),
        }
    }
    pub fn truth(self) -> bool {
        self.number() != 0.0
    }
}
pub fn wire_int(v: impl std::fmt::LowerHex) -> Json {
    json!({"$integer":format!("{:x}",v)})
}
pub fn signed_wire(v: i32) -> Json {
    if v < 0 {
        json!({"$integer":format!("-{:x}",-(v as i64))})
    } else {
        wire_int(v)
    }
}
fn integer(v: i64, span: usize) -> Result<Value, RuntimeError> {
    i32::try_from(v)
        .map(Value::Integer)
        .map_err(|_| RuntimeError::new("integer result is outside signed 32-bit range", span))
}
fn real(v: f64, span: usize) -> Result<Value, RuntimeError> {
    if v.is_finite() {
        Ok(Value::Real(v))
    } else {
        Err(RuntimeError::new("real result must be finite", span))
    }
}

pub fn evaluate(index: usize, state: &[Value], program: &Program) -> Result<Value, RuntimeError> {
    let e = &program.expressions[index];
    let invalid = || RuntimeError::new("unsupported or malformed event expression", e.span);
    match e.kind.as_str() {
        "literal" => {
            let lit = e.literal.as_ref().unwrap();
            if e.value_type == "integer" {
                let s = lit["$integer"].as_str().unwrap();
                let n = BigInt::parse_bytes(s.as_bytes(), 16).unwrap();
                n.to_i32().map(Value::Integer).ok_or_else(|| {
                    RuntimeError::new("integer result is outside signed 32-bit range", e.span)
                })
            } else {
                real(
                    f64::from_bits(
                        u64::from_str_radix(lit["$real"].as_str().unwrap(), 16).unwrap(),
                    ),
                    e.span,
                )
            }
        }
        "reference" => {
            let n = e.symbol.unwrap();
            match state[n] {
                Value::Uninitialized => Err(RuntimeError::new(
                    format!(
                        "reference to uninitialized value {}",
                        program.declarations[n].name
                    ),
                    e.span,
                )),
                v => Ok(v),
            }
        }
        "unary" if ["+", "-"].contains(&e.operator.as_deref().unwrap_or("")) => {
            let child = &program.expressions[e.operands[0]];
            if e.operator.as_deref() == Some("-")
                && child.kind == "literal"
                && child.value_type == "integer"
                && child.literal.as_ref().unwrap()["$integer"] == "80000000"
            {
                return Ok(Value::Integer(i32::MIN));
            }
            let v = evaluate(e.operands[0], state, program)?;
            if e.operator.as_deref() == Some("+") {
                return Ok(v);
            }
            match v {
                Value::Integer(n) => integer(-(n as i64), e.span),
                Value::Real(n) => real(-n, e.span),
                _ => Err(invalid()),
            }
        }
        "ceil" => {
            let value = evaluate(e.operands[0], state, program)?.number().ceil();
            if value < i32::MIN as f64 || value > i32::MAX as f64 {
                return Err(RuntimeError::new("integer result is outside signed 32-bit range", e.span));
            }
            Ok(Value::Integer(value as i32))
        }
        "binary" if ["&", "|", "^", "<<", ">>"].contains(&e.operator.as_deref().unwrap_or("")) => {
            let a = evaluate(e.operands[0], state, program)?;
            let b = evaluate(e.operands[1], state, program)?;
            let (Value::Integer(a), Value::Integer(b)) = (a,b) else {
                return Err(RuntimeError::new("bitwise operands must be integers", e.span));
            };
            let op = e.operator.as_deref().unwrap();
            if matches!(op,"<<" | ">>") && !(0..32).contains(&b) {
                return Err(RuntimeError::new("shift count must be between 0 and 31", e.span));
            }
            let (a,b) = (a as i64, b as i64);
            integer(match op { "&" => a & b, "|" => a | b, "^" => a ^ b, "<<" => a << b, _ => a >> b },e.span)
        }
        "binary" if ["+", "-", "*", "/"].contains(&e.operator.as_deref().unwrap_or("")) => {
            let a = evaluate(e.operands[0], state, program)?;
            let b = evaluate(e.operands[1], state, program)?;
            let division = e.operator.as_deref() == Some("/");
            if division && b.number() == 0.0 {
                return Err(RuntimeError::new("division by zero", e.span));
            }
            if let (Value::Integer(a), Value::Integer(b)) = (a, b) {
                let (a, b) = (a as i64, b as i64);
                integer(
                    match e.operator.as_deref().unwrap() {
                        "+" => a + b,
                        "-" => a - b,
                        "*" => a * b,
                        _ => a / b,
                    },
                    e.span,
                )
            } else {
                let (a, b) = (a.number(), b.number());
                real(
                    match e.operator.as_deref().unwrap() {
                        "+" => a + b,
                        "-" => a - b,
                        "*" => a * b,
                        _ => a / b,
                    },
                    e.span,
                )
            }
        }
        _ => Err(invalid()),
    }
}
pub fn condition(index: usize, state: &[Value], program: &Program) -> Result<bool, RuntimeError> {
    let e = &program.expressions[index];
    match e.operator.as_deref().unwrap_or("") {
        "!" => Ok(!condition(e.operands[0], state, program)?),
        "&&" => {
            Ok(condition(e.operands[0], state, program)?
                && condition(e.operands[1], state, program)?)
        }
        "||" => {
            Ok(condition(e.operands[0], state, program)?
                || condition(e.operands[1], state, program)?)
        }
        "==" | "!=" | "<" | "<=" | ">" | ">=" => {
            let a = evaluate(e.operands[0], state, program)?.number();
            let b = evaluate(e.operands[1], state, program)?.number();
            Ok(match e.operator.as_deref().unwrap() {
                "==" => a == b,
                "!=" => a != b,
                "<" => a < b,
                "<=" => a <= b,
                ">" => a > b,
                _ => a >= b,
            })
        }
        _ => Ok(evaluate(index, state, program)?.truth()),
    }
}
pub fn convert(value: Value, target_type: &str, span: usize) -> Result<Value, RuntimeError> {
    match (target_type, value) {
        ("integer", Value::Integer(_)) => Ok(value),
        ("integer", _) => Err(RuntimeError::new(
            "integer target requires an integer result",
            span,
        )),
        ("real", Value::Integer(v)) => Ok(Value::Real(v as f64)),
        ("real", Value::Real(v)) => real(v, span),
        _ => Err(RuntimeError::new("assignment value must be numeric", span)),
    }
}
fn references(index: usize, p: &Program, out: &mut Vec<(usize, usize)>) {
    let e = &p.expressions[index];
    if let Some(n) = e.symbol {
        out.push((n, e.span));
    }
    for child in &e.operands {
        references(*child, p, out);
    }
}
fn parameter(
    n: usize,
    span: usize,
    p: &Program,
    state: &mut [Value],
    visiting: &mut [u8],
) -> Result<(), RuntimeError> {
    if visiting[n] == 2 {
        return Ok(());
    }
    if visiting[n] == 1 {
        return Err(RuntimeError::new("parameter dependency cycle", span));
    }
    visiting[n] = 1;
    let d = &p.declarations[n];
    let e = d
        .initializer
        .ok_or_else(|| RuntimeError::new("parameter requires an initializer", d.span))?;
    let mut refs = Vec::new();
    references(e, p, &mut refs);
    for (r, s) in refs {
        if p.declarations[r].kind == "parameter" {
            parameter(r, s, p, state, visiting)?;
        }
    }
    state[n] = convert(evaluate(e, state, p)?, &d.value_type, p.expressions[e].span)?;
    visiting[n] = 2;
    Ok(())
}
pub fn initialize(p: &Program) -> Result<Vec<Value>, RuntimeError> {
    let mut state = vec![Value::Uninitialized; p.declarations.len()];
    let mut visiting = vec![0; p.declarations.len()];
    for (n, d) in p.declarations.iter().enumerate() {
        if d.kind == "parameter" {
            parameter(n, d.span, p, &mut state, &mut visiting)?;
        }
    }
    if matches!(p.schema.as_str(), "1.10" | "1.11" | "1.12") {
        for (n, d) in p.declarations.iter().enumerate() {
            if d.kind == "variable" {
                if let Some(e) = d.initializer {
                    state[n] = convert(
                        evaluate(e, &state, p)?,
                        &d.value_type,
                        p.expressions[e].span,
                    )?;
                }
            }
        }
    }
    Ok(state)
}
pub fn state_wire(p: &Program, state: &[Value]) -> Json {
    let mut out = serde_json::Map::new();
    for (d, v) in p.declarations.iter().zip(state) {
        out.insert(
            d.name.clone(),
            match v {
                Value::Integer(n) => signed_wire(*n),
                _ => v.wire(),
            },
        );
    }
    Json::Object(out)
}

#[cfg(test)]
mod error_context_tests {
    use super::*;
    #[test]
    fn native_error_context_does_not_change_legacy_wire(){
        let explicit=RuntimeError::new("failure",0);let context_free=RuntimeError::context_free("failure");
        assert!(explicit.has_source_span);assert!(!context_free.has_source_span);
        assert_eq!(explicit.wire(),context_free.wire());
        assert_eq!(context_free.wire(),serde_json::json!({"kind":"error","category":"execution","message":"failure","span_index":{"$integer":"0"}}));
    }
}

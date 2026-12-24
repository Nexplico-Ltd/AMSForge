// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Typed worker policy; configuration integers are not event-runtime i32 values.
use crate::error::WorkerError;
use amsforge_rust_runtime::{physical_time::PhysicalTime, program::natural_hex};
use num_bigint::{BigInt, BigUint};
use num_traits::Zero;
use serde::{de, Deserialize, Deserializer};
use serde_json::Value;

#[derive(Clone, Debug, PartialEq)]
pub enum Scalar {
    Integer(BigInt),
    Real(f64),
}
impl<'de> Deserialize<'de> for Scalar {
    fn deserialize<D: Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        let v = Value::deserialize(d)?;
        let parse = || -> Result<Self, WorkerError> {
            let o = v
                .as_object()
                .filter(|o| o.len() == 1)
                .ok_or_else(|| WorkerError::input("expected tagged scalar"))?;
            if let Some(s) = o.get("$integer").and_then(Value::as_str) {
                natural_hex(s.strip_prefix('-').unwrap_or(s)).map_err(WorkerError::input)?;
                if s == "-0" {
                    return Err(WorkerError::input("negative integer zero"));
                }
                return Ok(Self::Integer(
                    BigInt::parse_bytes(s.as_bytes(), 16)
                        .ok_or_else(|| WorkerError::input("invalid integer"))?,
                ));
            }
            if let Some(s) = o.get("$real").and_then(Value::as_str) {
                if s.len() == 16
                    && s.bytes()
                        .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
                {
                    let v = f64::from_bits(
                        u64::from_str_radix(s, 16)
                            .map_err(|_| WorkerError::input("invalid real"))?,
                    );
                    if v.is_finite() {
                        return Ok(Self::Real(v));
                    }
                }
            }
            Err(WorkerError::input("invalid finite scalar"))
        };
        parse().map_err(de::Error::custom)
    }
}
fn time<'de, D: Deserializer<'de>>(d: D) -> Result<PhysicalTime, D::Error> {
    PhysicalTime::from_wire(<[String; 2]>::deserialize(d)?)
        .map_err(|e| de::Error::custom(e.message))
}
fn integer<'de, D: Deserializer<'de>>(d: D) -> Result<BigUint, D::Error> {
    match Scalar::deserialize(d)? {
        Scalar::Integer(n) => n
            .to_biguint()
            .ok_or_else(|| de::Error::custom("expected nonnegative integer")),
        _ => Err(de::Error::custom("expected integer")),
    }
}
fn hex<'de, D: Deserializer<'de>>(d: D) -> Result<BigUint, D::Error> {
    natural_hex(&String::deserialize(d)?).map_err(de::Error::custom)
}
#[derive(Clone, Debug, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Position {
    pub offset: usize,
    pub line: usize,
    pub column: usize,
}
#[derive(Clone, Debug, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct SourceSpan {
    pub path: String,
    pub start: Position,
    pub end: Position,
}
impl SourceSpan {
    pub fn validate(&self) -> Result<(), WorkerError> {
        if self.path.is_empty()
            || self.path.contains('\0')
            || self.start.line == 0
            || self.end.line == 0
            || self.start.column == 0
            || self.end.column == 0
            || self.start.offset > self.end.offset
            || (self.start.line, self.start.column) > (self.end.line, self.end.column)
        {
            return Err(WorkerError::input("invalid source span"));
        }
        Ok(())
    }
}
#[derive(Clone, Debug, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct InputBinding {
    pub id: String,
    pub target: String,
    pub channel: String,
    pub span: SourceSpan,
}
#[derive(Clone, Debug, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct OutputBinding {
    pub id: String,
    pub source: String,
    pub channel: String,
    pub value_map: Vec<(Scalar, Scalar)>,
    pub span: SourceSpan,
}
#[derive(Clone, Debug, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct CrossBinding {
    pub id: String,
    pub body_id: String,
    pub direction: Scalar,
    pub span: SourceSpan,
}
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuntimePolicy {
    #[serde(deserialize_with = "time")]
    pub tick_period_seconds: PhysicalTime,
    #[serde(deserialize_with = "time")]
    pub until_seconds: PhysicalTime,
    #[serde(deserialize_with = "time")]
    pub event_time_tolerance_seconds: PhysicalTime,
    #[serde(deserialize_with = "integer")]
    pub max_same_time_iterations: BigUint,
    #[serde(deserialize_with = "integer")]
    pub max_events_per_time: BigUint,
    #[serde(deserialize_with = "hex")]
    pub until_tick: BigUint,
    pub settle_d2a_before_a2d: bool,
    pub a2d: Vec<InputBinding>,
    pub d2a: Vec<OutputBinding>,
    pub sampled_real: Vec<InputBinding>,
    pub cross: Vec<CrossBinding>,
    pub required_capabilities: Vec<String>,
}
impl RuntimePolicy {
    pub fn validate(&self) -> Result<(), WorkerError> {
        if self.tick_period_seconds.is_zero()
            || self.max_same_time_iterations.is_zero()
            || self.max_events_per_time.is_zero()
            || self.tick_period_seconds.mul_ticks(&self.until_tick) != self.until_seconds
        {
            return Err(WorkerError::input("invalid runtime policy or horizon"));
        }
        let mut ids = std::collections::HashSet::new();
        for b in self.a2d.iter().chain(&self.sampled_real) {
            b.span.validate()?;
            if !ids.insert(&b.id) || [&b.id, &b.target, &b.channel].iter().any(|s| s.is_empty()) {
                return Err(WorkerError::input("invalid input binding"));
            }
        }
        for b in &self.d2a {
            b.span.validate()?;
            if !ids.insert(&b.id) || [&b.id, &b.source, &b.channel].iter().any(|s| s.is_empty()) {
                return Err(WorkerError::input("invalid output binding"));
            }
        }
        for b in &self.cross {
            b.span.validate()?;
            if !ids.insert(&b.id)
                || b.id.is_empty()
                || b.body_id.is_empty()
                || ![-1, 0, 1]
                    .iter()
                    .any(|n| b.direction == Scalar::Integer(BigInt::from(*n)))
            {
                return Err(WorkerError::input("invalid cross binding"));
            }
        }
        Ok(())
    }
}
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct A2d {
    pub bridge_id: String,
    pub node: String,
    pub threshold_volts: Scalar,
    pub hysteresis_volts: Scalar,
    pub edge_direction: String,
    pub observation: String,
}
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct D2a {
    pub channel: String,
    pub source_name: String,
    pub source_kind: String,
}
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SampledReal {
    pub channel: String,
    pub node: String,
}
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Cross {
    pub monitor_id: String,
    pub node: String,
    pub threshold: Scalar,
    pub direction: Scalar,
    pub body_id: String,
    pub span: SourceSpan,
}
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SolverPrecision {
    pub reltol: Scalar,
    pub abstol: Scalar,
    pub vntol: Scalar,
}
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BackendPolicy {
    pub a2d: Vec<A2d>,
    pub d2a: Vec<D2a>,
    pub sampled_real: Vec<SampledReal>,
    pub cross: Vec<Cross>,
    #[serde(deserialize_with = "time")]
    pub max_step_seconds: PhysicalTime,
    pub wall_timeout_seconds: Scalar,
    pub library_path: Option<String>,
    pub capacitor_state_nodes: Vec<String>,
    pub model_output_nodes: Vec<String>,
    pub model_input_nodes: Vec<String>,
    pub solver_precision: Option<SolverPrecision>,
}

impl Scalar {
    pub fn finite_f64(&self) -> Result<f64, WorkerError> {
        use num_traits::ToPrimitive;
        let v = match self {
            Self::Integer(n) => n.to_f64(),
            Self::Real(v) => Some(*v),
        };
        v.filter(|n| n.is_finite())
            .ok_or_else(|| WorkerError::input("scalar cannot be represented as finite binary64"))
    }
}
impl BackendPolicy {
    pub fn validate(&self) -> Result<(), WorkerError> {
        if self.max_step_seconds.is_zero()
            || self.wall_timeout_seconds.finite_f64()? <= 0.0
            || self
                .library_path
                .as_ref()
                .is_some_and(|s| s.is_empty() || s.contains('\0'))
        {
            return Err(WorkerError::input("invalid backend policy"));
        }
        for nodes in [
            &self.capacitor_state_nodes,
            &self.model_output_nodes,
            &self.model_input_nodes,
        ] {
            if nodes.iter().any(|n| n.is_empty() || n.contains('\0')) {
                return Err(WorkerError::input("invalid observation node"));
            }
        }
        let unique = |items: Vec<&str>| {
            items.iter().all(|s| !s.is_empty() && !s.contains('\0'))
                && items.iter().collect::<std::collections::HashSet<_>>().len() == items.len()
        };
        if !unique(self.a2d.iter().map(|b| b.bridge_id.as_str()).collect())
            || !unique(self.d2a.iter().map(|b| b.channel.as_str()).collect())
            || !unique(self.d2a.iter().map(|b| b.source_name.as_str()).collect())
            || !unique(
                self.sampled_real
                    .iter()
                    .map(|b| b.channel.as_str())
                    .collect(),
            )
            || !unique(self.cross.iter().map(|b| b.monitor_id.as_str()).collect())
            || !unique(self.model_output_nodes.iter().map(String::as_str).collect())
            || !unique(self.model_input_nodes.iter().map(String::as_str).collect())
        {
            return Err(WorkerError::input("duplicate backend identity"));
        }
        for b in &self.a2d {
            b.threshold_volts.finite_f64()?;
            if b.node.is_empty()
                || b.hysteresis_volts.finite_f64()? < 0.0
                || !["both", "rising", "falling"].contains(&b.edge_direction.as_str())
                || !["capacitor_state", "ideal_source", "model_output"]
                    .contains(&b.observation.as_str())
            {
                return Err(WorkerError::input("invalid A2D endpoint"));
            }
        }
        for b in &self.d2a {
            if !["voltage", "current"].contains(&b.source_kind.as_str()) {
                return Err(WorkerError::input("invalid D2A source kind"));
            }
        }
        for b in &self.sampled_real {
            if b.node.is_empty() {
                return Err(WorkerError::input("invalid sampled-real node"));
            }
        }
        for b in &self.cross {
            b.span.validate()?;
            b.threshold.finite_f64()?;
            if b.node.is_empty()
                || b.body_id.is_empty()
                || ![-1, 0, 1]
                    .iter()
                    .any(|n| b.direction == Scalar::Integer(BigInt::from(*n)))
            {
                return Err(WorkerError::input("invalid cross endpoint"));
            }
        }
        if let Some(p) = &self.solver_precision {
            if p.reltol.finite_f64()? <= 0.0
                || p.reltol.finite_f64()? >= 1.0
                || p.abstol.finite_f64()? <= 0.0
                || p.vntol.finite_f64()? <= 0.0
            {
                return Err(WorkerError::input("invalid solver precision"));
            }
        }
        Ok(())
    }
}

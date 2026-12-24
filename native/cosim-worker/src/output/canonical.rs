// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Canonical scientific JSON without an intermediate JSON parse/transport boundary.
use crate::{
    contracts::{AcceptedObservation, RunSummary, SyncRecord},
    error::WorkerError,
    policy::Scalar,
};
use amsforge_rust_runtime::{
    physical_delivery::PhysicalCommit, physical_queue::PhysicalEvent, physical_time::PhysicalTime,
    render as numeric, values::Value,
};
use num_bigint::{BigInt, BigUint};
use num_traits::Zero;
fn error(message: &str) -> WorkerError {
    WorkerError::new("output", message)
}
pub enum CanonicalValue<'a> {
    Null,
    Bool(bool),
    Small(i64),
    Unsigned(&'a BigUint),
    Signed(&'a BigInt),
    Real(f64),
    Text(&'a str),
    Array(Vec<Self>),
    Object(Vec<(&'a str, Self)>),
}
use CanonicalValue as C;
fn hex4(out: &mut Vec<u8>, n: u32) {
    out.extend_from_slice(format!("\\u{n:04x}").as_bytes());
}
fn quoted(out: &mut Vec<u8>, text: &str, ascii: bool) {
    out.push(b'"');
    for c in text.chars() {
        match c {
            '"' => out.extend(b"\\\""),
            '\\' => out.extend(b"\\\\"),
            '\n' => out.extend(b"\\n"),
            '\r' => out.extend(b"\\r"),
            '\t' => out.extend(b"\\t"),
            '\u{8}' => out.extend(b"\\b"),
            '\u{c}' => out.extend(b"\\f"),
            c if c < '\u{20}' => hex4(out, c as u32),
            c if ascii && c >= '\u{7f}' => {
                let n = c as u32;
                if n <= 0xffff {
                    hex4(out, n);
                } else {
                    let n = n - 0x10000;
                    hex4(out, 0xd800 + (n >> 10));
                    hex4(out, 0xdc00 + (n & 0x3ff));
                }
            }
            c => {
                let mut bytes = [0; 4];
                out.extend_from_slice(c.encode_utf8(&mut bytes).as_bytes());
            }
        }
    }
    out.push(b'"');
}
fn emit(out: &mut Vec<u8>, node: &C<'_>, ascii: bool) -> Result<(), WorkerError> {
    match node {
        C::Null => out.extend(b"null"),
        C::Bool(v) => out.extend(if *v {
            b"true".as_slice()
        } else {
            b"false".as_slice()
        }),
        C::Small(v) => out.extend(v.to_string().as_bytes()),
        C::Unsigned(v) => numeric::push_biguint(out, v),
        C::Signed(v) => out.extend(v.to_string().as_bytes()),
        C::Real(v) => {
            if !v.is_finite() {
                return Err(error("canonical output requires finite binary64"));
            }
            numeric::push_float(out, *v);
        }
        C::Text(v) => quoted(out, v, ascii),
        C::Array(values) => {
            out.push(b'[');
            for (i, v) in values.iter().enumerate() {
                if i > 0 {
                    out.push(b',');
                }
                emit(out, v, ascii)?;
            }
            out.push(b']');
        }
        C::Object(fields) => {
            let mut ordered: Vec<_> = fields.iter().collect();
            ordered.sort_by_key(|(key, _)| *key);
            if ordered.windows(2).any(|w| w[0].0 == w[1].0) {
                return Err(error("duplicate canonical object key"));
            }
            out.push(b'{');
            for (i, (key, value)) in ordered.into_iter().enumerate() {
                if i > 0 {
                    out.push(b',');
                }
                quoted(out, key, ascii);
                out.push(b':');
                emit(out, value, ascii)?;
            }
            out.push(b'}');
        }
    }
    Ok(())
}
pub fn render(value: &C<'_>, ascii: bool) -> Result<Vec<u8>, WorkerError> {
    let mut out = Vec::new();
    emit(&mut out, value, ascii)?;
    Ok(out)
}
fn time(t: &PhysicalTime) -> C<'_> {
    C::Object(vec![
        ("denominator", C::Unsigned(t.denominator())),
        ("numerator", C::Unsigned(t.numerator())),
    ])
}
fn value(v: &Value) -> C<'_> {
    match v {
        Value::Integer(v) => C::Small(i64::from(*v)),
        Value::Real(v) => C::Real(*v),
        Value::Uninitialized => C::Null,
    }
}
fn scalar(v: &Scalar) -> C<'_> {
    match v {
        Scalar::Integer(v) => C::Signed(v),
        Scalar::Real(v) => C::Real(*v),
    }
}
pub enum TraceRecord<'a> {
    Event(&'a PhysicalEvent),
    Assignment(&'a PhysicalCommit),
    Sync(&'a SyncRecord),
    Voltages(&'a AcceptedObservation),
    Message(&'a str),
    Sample {
        time: &'a PhysicalTime,
        bridge_id: &'a str,
        target: &'a str,
        value: f64,
    },
    Source {
        time: &'a PhysicalTime,
        monitor_id: &'a str,
        direction: i8,
        observation_id: &'a BigUint,
    },
    Grid {
        time: &'a PhysicalTime,
        voltage: f64,
    },
    State {
        module: &'a str,
        summary: &'a RunSummary,
    },
}
pub fn trace(record: &TraceRecord<'_>) -> Result<Vec<u8>, WorkerError> {
    let node = match record {
        TraceRecord::Event(e) => C::Object(vec![
            ("delta", C::Unsigned(&e.delta)),
            ("effective_time", time(e.time())),
            ("event_id", C::Text(&e.id)),
            ("insertion_sequence", C::Unsigned(&e.sequence)),
            ("nominal_time", time(&e.nominal_time)),
            ("phase", C::Text(e.phase.name())),
        ]),
        TraceRecord::Assignment(c) => {
            if matches!(c.value, Value::Uninitialized) {
                return Err(error("scientific assignment requires an initialized value"));
            }
            if c.nominal_time.is_none() {
                let bridge = c
                    .bridge_id
                    .as_ref()
                    .filter(|id| !id.is_empty())
                    .ok_or_else(|| error("external assignment requires a bridge"))?;
                if c.delta.is_some()
                    || c.phase.is_some()
                    || c.insertion_sequence.is_some()
                    || c.process_id != format!("bridge:{bridge}")
                    || !["baseline", "sampled-real"].contains(&c.statement_id.as_str())
                {
                    return Err(error("invalid external assignment coordinate"));
                }
                return render(
                    &C::Object(vec![
                        ("bridge_id", C::Text(bridge)),
                        ("process_id", C::Text(&c.process_id)),
                        ("statement_id", C::Text(&c.statement_id)),
                        ("target", C::Text(&c.target)),
                        ("time", time(&c.effective_time)),
                        ("value", value(&c.value)),
                    ]),
                    false,
                )
                .map(|mut bytes| {
                    bytes.push(b'\n');
                    bytes
                });
            }
            let (Some(nominal), Some(delta), Some(_), Some(_)) =
                (&c.nominal_time, &c.delta, &c.phase, &c.insertion_sequence)
            else {
                return Err(error("scientific assignment lacks a dispatched coordinate"));
            };
            let mut fields = vec![
                ("delta", C::Unsigned(delta)),
                ("effective_time", time(&c.effective_time)),
                ("nominal_time", time(nominal)),
                ("process_id", C::Text(&c.process_id)),
                ("statement_id", C::Text(&c.statement_id)),
                ("target", C::Text(&c.target)),
                ("time", time(&c.effective_time)),
                ("value", value(&c.value)),
            ];
            if let Some(b) = &c.bridge_id {
                fields.push(("bridge_id", C::Text(b)));
            }
            C::Object(fields)
        }
        TraceRecord::Sync(r) => {
            let mut fields = vec![
                ("time", time(&r.time)),
                ("iteration", C::Unsigned(&r.iteration)),
                ("operation", C::Text(r.operation)),
            ];
            match r.operation {
                "a2d-commit" | "d2a-apply" | "sampled-real-commit" => {
                    let (Some(id), Some(v), None) = (&r.bridge_id, &r.value, &r.source) else {
                        return Err(error("invalid bridge synchronization record"));
                    };
                    fields.push(("bridge_id", C::Text(id)));
                    fields.push(("value", scalar(v)));
                }
                "cross-activate" => {
                    let (Some(c), None, None) = (&r.source, &r.bridge_id, &r.value) else {
                        return Err(error("invalid source synchronization record"));
                    };
                    if ![-1, 1].contains(&c.direction)
                        || c.observation_id.is_zero()
                        || c.monitor_id.is_empty()
                        || c.body_id.is_empty()
                    {
                        return Err(error("invalid source activation coordinate"));
                    }
                    fields.extend([
                        ("monitor_id", C::Text(&c.monitor_id)),
                        ("body_id", C::Text(&c.body_id)),
                        ("direction", C::Small(i64::from(c.direction))),
                        ("observation_id", C::Unsigned(&c.observation_id)),
                    ]);
                }
                "analog-initialize" | "analog-arrival" | "des-drain" | "input-des-drain"
                | "analog-reevaluate" => {
                    if r.source.is_some() || r.bridge_id.is_some() || r.value.is_some() {
                        return Err(error("unexpected synchronization details"));
                    }
                }
                _ => return Err(error("unsupported synchronization operation")),
            }
            C::Object(fields)
        }
        TraceRecord::Voltages(o) => C::Object(vec![
            ("time", time(&o.time)),
            (
                "voltages",
                C::Object(
                    o.voltages
                        .iter()
                        .map(|(k, v)| (k.as_str(), C::Real(*v)))
                        .collect(),
                ),
            ),
        ]),
        TraceRecord::Message(s) => C::Object(vec![("message", C::Text(s))]),
        TraceRecord::Sample {
            time: t,
            bridge_id,
            target,
            value,
        } => C::Object(vec![
            ("time", time(t)),
            ("bridge_id", C::Text(bridge_id)),
            ("target", C::Text(target)),
            ("value", C::Real(*value)),
        ]),
        TraceRecord::Source {
            time: t,
            monitor_id,
            direction,
            observation_id,
        } => C::Object(vec![
            ("time", time(t)),
            ("monitor_id", C::Text(monitor_id)),
            ("direction", C::Small(i64::from(*direction))),
            ("observation_id", C::Unsigned(observation_id)),
        ]),
        TraceRecord::Grid { time: t, voltage } => {
            C::Object(vec![("time", time(t)), ("voltage", C::Real(*voltage))])
        }
        TraceRecord::State { module, summary: s } => C::Object(vec![
            ("schema_version", C::Text("1.0")),
            ("module", C::Text(module)),
            ("final_time", time(&s.final_time)),
            (
                "declarations",
                C::Array(
                    s.state
                        .iter()
                        .map(|(name, v)| {
                            C::Object(vec![
                                ("name", C::Text(name)),
                                ("value", value(v)),
                                ("initialized", C::Bool(!matches!(v, Value::Uninitialized))),
                            ])
                        })
                        .collect(),
                ),
            ),
        ]),
    };
    let mut bytes = render(&node, matches!(record, TraceRecord::State { .. }))?;
    bytes.push(b'\n');
    Ok(bytes)
}

// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use super::{
    json::{error, integer, text, Json as J},
    types::{natural, rational, signal_id, time_data},
};
use crate::{error::WorkerError, ngspice::callbacks::native_hex, policy::Scalar};
use amsforge_rust_runtime::{physical_time::PhysicalTime, queue::Phase};
use num_bigint::{BigInt, BigUint};
use std::collections::{BTreeMap, BTreeSet};
pub const MAX_RECORD_BYTES: usize = 1048576;
#[derive(Clone, Debug)]
pub enum ReferenceValue {
    Text(String),
    Integer(BigInt),
}
#[derive(Clone, Debug)]
pub struct RecordingObservation {
    pub sequence: BigUint,
    pub signal_id: String,
    pub operation: String,
    pub acquisition: String,
    pub value_type: String,
    pub initialized: bool,
    pub value: Option<Scalar>,
    pub tick: Option<BigUint>,
    pub physical_time: Option<PhysicalTime>,
    pub native_time_hex: Option<String>,
    pub requested_time: Option<PhysicalTime>,
    pub delta: Option<BigUint>,
    pub phase: Option<Phase>,
    pub source_sequence: Option<BigUint>,
    pub references: Vec<(String, ReferenceValue)>,
}
pub fn parse_native_hex(s: &str) -> Result<f64, WorkerError> {
    let (negative, s) = s.strip_prefix('-').map_or((false, s), |s| (true, s));
    let mut bits = if s == "0x0.0p+0" {
        0
    } else {
        let (mantissa, exponent) = s
            .split_once('p')
            .ok_or_else(|| error("invalid native recording timestamp"))?;
        let exponent = exponent
            .parse::<i32>()
            .map_err(|_| error("invalid native recording exponent"))?;
        let (whole, fraction) = mantissa
            .split_once('.')
            .ok_or_else(|| error("invalid native recording mantissa"))?;
        if fraction.len() != 13
            || !fraction
                .bytes()
                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        {
            return Err(error("invalid native recording mantissa"));
        }
        let fraction = u64::from_str_radix(fraction, 16)
            .map_err(|_| error("invalid native recording mantissa"))?;
        if whole == "0x1" && (-1022..=1023).contains(&exponent) {
            (((exponent + 1023) as u64) << 52) | fraction
        } else if whole == "0x0" && exponent == -1022 && fraction > 0 {
            fraction
        } else {
            return Err(error("invalid native recording exponent or leading digit"));
        }
    };
    if negative {
        bits |= 1u64 << 63;
    }
    let v = f64::from_bits(bits);
    let original = if negative { format!("-{s}") } else { s.into() };
    if !v.is_finite() || v < 0.0 || native_hex(v) != original {
        return Err(error("noncanonical native recording timestamp"));
    }
    Ok(v)
}
impl RecordingObservation {
    pub fn validate(&self) -> Result<(), WorkerError> {
        let allowed = match self.operation.as_str() {
            "event_value" => ["initial", "event_commit"].contains(&self.acquisition.as_str()),
            "bridge_value" => self.acquisition == "bridge_transfer",
            "voltage" => {
                ["accepted_analog", "requested_analog"].contains(&self.acquisition.as_str())
            }
            _ => false,
        };
        if !signal_id(&self.signal_id)
            || !allowed
            || !["integer", "real"].contains(&self.value_type.as_str())
        {
            return Err(error(
                "invalid observation signal, operation or scalar type",
            ));
        }
        if self.initialized {
            match (&self.value, self.value_type.as_str()) {
                (Some(Scalar::Integer(_)), "integer") => (),
                (Some(Scalar::Real(v)), "real") if v.is_finite() => (),
                _ => return Err(error("recorded scalar type or finiteness mismatch")),
            }
        } else if self.value.is_some() || self.acquisition != "initial" {
            return Err(error("only initial recording state may be uninitialized"));
        }
        if self.tick.is_some() && self.physical_time.is_some() {
            return Err(error("recording ticks and physical times are distinct"));
        }
        if self.operation != "voltage" && self.tick.is_none() && self.physical_time.is_none() {
            return Err(error("event and bridge observations require actual time"));
        }
        if let Some(s) = &self.native_time_hex {
            parse_native_hex(s)?;
        }
        if self.operation == "voltage"
            && (self.native_time_hex.is_none() || self.delta.is_some() || self.phase.is_some())
        {
            return Err(error(
                "analog observations require native time without DES ordering",
            ));
        }
        if self.requested_time.is_some() != (self.acquisition == "requested_analog") {
            return Err(error("requested timestamp does not match acquisition"));
        }
        let mut names = BTreeSet::new();
        for (name, _) in &self.references {
            if name.is_empty() || !names.insert(name) {
                return Err(error("invalid or duplicate observation reference"));
            }
        }
        Ok(())
    }
    pub fn data(&self) -> Result<J, WorkerError> {
        self.validate()?;
        let mut out = BTreeMap::from([
            ("sequence".into(), integer(self.sequence.clone())),
            ("signal_id".into(), text(&self.signal_id)),
            ("operation".into(), text(&self.operation)),
            ("acquisition".into(), text(&self.acquisition)),
            ("value_type".into(), text(&self.value_type)),
            ("initialized".into(), J::Bool(self.initialized)),
            (
                "value".into(),
                match &self.value {
                    Some(Scalar::Integer(v)) => J::Int(v.clone()),
                    Some(Scalar::Real(v)) => J::Real(*v),
                    None => J::Null,
                },
            ),
            (
                "references".into(),
                J::Array(
                    self.references
                        .iter()
                        .map(|(k, v)| {
                            J::Array(vec![
                                text(k),
                                match v {
                                    ReferenceValue::Text(v) => text(v),
                                    ReferenceValue::Integer(v) => J::Int(v.clone()),
                                },
                            ])
                        })
                        .collect(),
                ),
            ),
        ]);
        for (name, v) in [
            ("tick", &self.tick),
            ("delta", &self.delta),
            ("source_sequence", &self.source_sequence),
        ] {
            if let Some(v) = v {
                out.insert(name.into(), integer(v.clone()));
            }
        }
        for (name, v) in [
            ("physical_time", &self.physical_time),
            ("requested_time", &self.requested_time),
        ] {
            if let Some(v) = v {
                out.insert(name.into(), time_data(v));
            }
        }
        if let Some(v) = &self.phase {
            out.insert("phase".into(), text(v.name()));
        }
        if let Some(v) = &self.native_time_hex {
            out.insert("native_time_hex".into(), text(v));
        }
        Ok(J::Object(out))
    }
    pub fn encode(&self) -> Result<Vec<u8>, WorkerError> {
        let mut bytes = self.data()?.bytes()?;
        bytes.push(b'\n');
        if bytes.len() > MAX_RECORD_BYTES {
            return Err(error("recording observation exceeds 1 MiB"));
        }
        Ok(bytes)
    }
    pub fn decode(bytes: &[u8]) -> Result<Self, WorkerError> {
        if bytes.len() > MAX_RECORD_BYTES {
            return Err(error("recording observation exceeds 1 MiB"));
        }
        let root = J::parse(bytes)?;
        let o = root.object()?;
        let required = [
            "sequence",
            "signal_id",
            "operation",
            "acquisition",
            "value_type",
            "initialized",
            "value",
        ];
        let optional = [
            "tick",
            "physical_time",
            "native_time_hex",
            "requested_time",
            "delta",
            "phase",
            "source_sequence",
            "references",
        ];
        if required.iter().any(|k| !o.contains_key(*k))
            || o.keys()
                .any(|k| !required.contains(&k.as_str()) && !optional.contains(&k.as_str()))
        {
            return Err(error("missing or unknown recording observation fields"));
        }
        let opt = |name: &str| o.get(name).filter(|v| !matches!(v, J::Null));
        let phase = opt("phase")
            .map(|p| match p.text()? {
                "active" => Ok(Phase::Active),
                "nonblocking-update" => Ok(Phase::Nba),
                _ => Err(error("invalid recorded scheduler phase")),
            })
            .transpose()?;
        let mut references = Vec::new();
        if let Some(v) = o.get("references") {
            for pair in v.array()? {
                let p = pair.array()?;
                if p.len() != 2 {
                    return Err(error("invalid recording reference pair"));
                }
                let key = p[0].text()?.to_owned();
                let value = match &p[1] {
                    J::Text(v) => ReferenceValue::Text(v.clone()),
                    J::Int(v) => ReferenceValue::Integer(v.clone()),
                    _ => return Err(error("invalid recording reference value")),
                };
                references.push((key, value));
            }
        }
        let row = Self {
            sequence: natural(root.get("sequence")?)?,
            signal_id: root.get("signal_id")?.text()?.into(),
            operation: root.get("operation")?.text()?.into(),
            acquisition: root.get("acquisition")?.text()?.into(),
            value_type: root.get("value_type")?.text()?.into(),
            initialized: root.get("initialized")?.boolean()?,
            value: match root.get("value")? {
                J::Null => None,
                J::Int(v) => Some(Scalar::Integer(v.clone())),
                J::Real(v) => Some(Scalar::Real(*v)),
                _ => return Err(error("invalid recorded scalar")),
            },
            tick: opt("tick").map(natural).transpose()?,
            physical_time: opt("physical_time").map(rational).transpose()?,
            native_time_hex: opt("native_time_hex")
                .map(|v| v.text().map(str::to_owned))
                .transpose()?,
            requested_time: opt("requested_time").map(rational).transpose()?,
            delta: opt("delta").map(natural).transpose()?,
            phase,
            source_sequence: opt("source_sequence").map(natural).transpose()?,
            references,
        };
        row.validate()?;
        Ok(row)
    }
}

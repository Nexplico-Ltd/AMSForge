// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Passive observer projection; runtime scheduling and backend normalization stay outside.
use super::{
    json::error, RecordingObservation as Row, RecordingSpec, RecordingSummary, RecordingWriter,
    ReferenceValue as Ref,
};
use crate::{
    contracts::{AcceptedObservation, BridgeTransfer},
    error::WorkerError,
    policy::Scalar,
};
use amsforge_rust_runtime::{
    physical_delivery::PhysicalCommit, physical_time::PhysicalTime, values::Value,
};
use num_traits::ToPrimitive;
use std::path::Path;
pub struct PassiveRecorder {
    spec: RecordingSpec,
    writer: RecordingWriter,
    initial_recorded: bool,
}
impl PassiveRecorder {
    pub fn create(directory: &Path, spec: &RecordingSpec) -> Result<Self, WorkerError> {
        Ok(Self {
            spec: spec.clone(),
            writer: RecordingWriter::create(directory, spec)?,
            initial_recorded: false,
        })
    }
    pub fn metadata_context(
        &mut self,
        provenance: Vec<(String, String)>,
        tick_period: Option<PhysicalTime>,
    ) -> Result<(), WorkerError> {
        self.writer.set_metadata_context(provenance, tick_period)
    }
    pub fn finish(&mut self) -> Result<RecordingSummary, WorkerError> {
        if !self.initial_recorded {
            return Err(error("initial recording state was not captured"));
        }
        self.writer.finish()
    }
    fn row(&self, id: &str, acquisition: &str, value: Option<Scalar>) -> Result<Row, WorkerError> {
        let signal = self.spec.signal(id)?;
        let value = match (value, signal.value_type.as_str()) {
            (Some(Scalar::Integer(n)), "real") => Some(Scalar::Real(
                n.to_f64()
                    .filter(|v| v.is_finite())
                    .ok_or_else(|| error("recorded integer does not fit finite binary64"))?,
            )),
            (v, _) => v,
        };
        Ok(Row {
            sequence: self.writer.total_count.clone(),
            signal_id: id.into(),
            operation: signal.operation.clone(),
            acquisition: acquisition.into(),
            value_type: signal.value_type.clone(),
            initialized: value.is_some(),
            value,
            tick: None,
            physical_time: None,
            native_time_hex: None,
            requested_time: None,
            delta: None,
            phase: None,
            source_sequence: None,
            references: vec![],
        })
    }
    fn active(&self) -> Result<(), WorkerError> {
        if !self.initial_recorded {
            return Err(error("recording observation precedes initial state"));
        }
        Ok(())
    }
    pub fn initial(&mut self, state: &[(String, Value)]) -> Result<(), WorkerError> {
        if self.initial_recorded {
            return Err(error("initial recording state was already captured"));
        }
        let mut bindings = self.spec.event_bindings.clone();
        bindings.sort_by(|a, b| a.signal_id.cmp(&b.signal_id));
        for b in bindings {
            let matches: Vec<_> = state.iter().filter(|(k, _)| k == &b.target).collect();
            if matches.len() != 1 {
                return Err(error("initial recording target is missing or duplicated"));
            }
            let mut row = self.row(&b.signal_id, "initial", scalar(matches[0].1))?;
            row.physical_time = Some(PhysicalTime::zero());
            self.writer.append(&row)?;
        }
        self.initial_recorded = true;
        Ok(())
    }
    pub fn commit(&mut self, c: &PhysicalCommit) -> Result<(), WorkerError> {
        self.active()?;
        let Some(b) = self
            .spec
            .event_bindings
            .iter()
            .find(|b| b.target == c.target)
        else {
            return Ok(());
        };
        let mut row = self.row(&b.signal_id, "event_commit", scalar(c.value))?;
        row.physical_time = Some(c.effective_time.clone());
        row.delta = c.delta.clone();
        row.phase = c.phase;
        row.source_sequence = Some(c.sequence.clone());
        row.references = vec![
            ("process_id".into(), Ref::Text(c.process_id.clone())),
            ("statement_id".into(), Ref::Text(c.statement_id.clone())),
        ];
        if let Some(id) = &c.bridge_id {
            row.references
                .push(("bridge_id".into(), Ref::Text(id.clone())));
        }
        if let Some(n) = &c.insertion_sequence {
            row.references
                .push(("insertion_sequence".into(), Ref::Integer(n.clone().into())));
        }
        if let Some(t) = &c.nominal_time {
            row.references.push((
                "nominal_time".into(),
                Ref::Text(if t.denominator() == &1u32.into() {
                    t.numerator().to_string()
                } else {
                    format!("{}/{}", t.numerator(), t.denominator())
                }),
            ));
        }
        self.writer.append(&row)
    }
    pub fn transfer(&mut self, t: &BridgeTransfer) -> Result<(), WorkerError> {
        self.active()?;
        let Some(b) = self
            .spec
            .bridge_bindings
            .iter()
            .find(|b| b.bridge_id == t.bridge_id)
        else {
            return Ok(());
        };
        if b.direction != t.direction {
            return Err(error("recording bridge direction mismatch"));
        }
        let mut row = self.row(&b.signal_id, "bridge_transfer", Some(t.value.clone()))?;
        row.physical_time = Some(t.time.clone());
        row.source_sequence = Some(t.sequence.clone());
        row.references = vec![
            ("bridge_id".into(), Ref::Text(t.bridge_id.clone())),
            ("direction".into(), Ref::Text(t.direction.into())),
            ("iteration".into(), Ref::Integer(t.iteration.clone().into())),
        ];
        self.writer.append(&row)
    }
    pub fn analog(
        &mut self,
        a: &AcceptedObservation,
        requested: Option<&PhysicalTime>,
    ) -> Result<(), WorkerError> {
        self.active()?;
        if requested.is_none() && !self.spec.policy.accepted_analog_samples {
            return Ok(());
        }
        if !self.spec.analog_bindings.is_empty()
            && super::codec::parse_native_hex(&a.native_hex)?.to_bits() != a.native_time.to_bits()
        {
            return Err(error(
                "native recording timestamp differs from accepted callback",
            ));
        }
        let bindings = self.spec.analog_bindings.clone();
        for b in bindings {
            if !a
                .evidence
                .iter()
                .any(|(k, v)| k == "native_contract" && v == "raw-CKTdump-after-accept-v1")
            {
                return Err(error(
                    "analog recording lacks qualified raw callback evidence",
                ));
            }
            let key = crate::ngspice::casefold::fold(&format!("v({})", b.node));
            let mut values = a.voltages.iter().filter(|(k, _)| k == &key);
            let value = values
                .next()
                .ok_or_else(|| error("missing recording voltage"))?
                .1;
            if values.next().is_some() {
                return Err(error("duplicate recording voltage"));
            }
            let mut row = self.row(
                &b.key,
                if requested.is_some() {
                    "requested_analog"
                } else {
                    "accepted_analog"
                },
                Some(Scalar::Real(value)),
            )?;
            row.native_time_hex = Some(a.native_hex.clone());
            row.requested_time = requested.cloned();
            row.references = if requested.is_some() {
                vec![
                    (
                        "native_contract".into(),
                        Ref::Text("raw-CKTdump-after-accept-v1".into()),
                    ),
                    (
                        "endpoint_policy".into(),
                        Ref::Text("existing-native-roundoff-normalization".into()),
                    ),
                ]
            } else {
                vec![
                    (
                        "native_observation".into(),
                        Ref::Integer(a.sequence.clone().into()),
                    ),
                    (
                        "native_contract".into(),
                        Ref::Text("raw-CKTdump-after-accept-v1".into()),
                    ),
                ]
            };
            self.writer.append(&row)?;
        }
        Ok(())
    }
}
fn scalar(v: Value) -> Option<Scalar> {
    match v {
        Value::Integer(n) => Some(Scalar::Integer(n.into())),
        Value::Real(n) => Some(Scalar::Real(n)),
        Value::Uninitialized => None,
    }
}

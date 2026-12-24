// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Accepted-point histories, sharing source endpoints without sharing source directions.
use super::callbacks::vector_name;
use crate::{
    contracts::{A2DNotification, AcceptedObservation, AnalogArrival, CrossNotification},
    error::WorkerError,
    policy::{A2d, BackendPolicy, Cross, Scalar},
};
use amsforge_rust_runtime::physical_time::PhysicalTime;
use num_bigint::BigUint;
use std::collections::BTreeMap;
fn error(message: &str) -> WorkerError {
    WorkerError::new("ngspice-monitor", message)
}
pub fn direction(value: &Scalar) -> Result<i8, WorkerError> {
    crate::cross::direction(value)
}

struct Binary {
    config: A2d,
    value: Option<i32>,
}
impl Binary {
    fn trip(&self) -> Result<(f64, &'static str), WorkerError> {
        let threshold = self.config.threshold_volts.finite_f64()?;
        let h = self.config.hysteresis_volts.finite_f64()?;
        Ok(if self.value == Some(0) {
            (threshold + h / 2.0, ">=")
        } else {
            (threshold - h / 2.0, if h == 0.0 { "<" } else { "<=" })
        })
    }
    fn observe(&mut self, v: f64) -> Result<Option<i32>, WorkerError> {
        let threshold = self.config.threshold_volts.finite_f64()?;
        let h = self.config.hysteresis_volts.finite_f64()?;
        let next = if h == 0.0 || self.value.is_none() {
            i32::from(v >= threshold)
        } else if self.value == Some(0) {
            i32::from(v >= threshold + h / 2.0)
        } else {
            i32::from(v > threshold - h / 2.0)
        };
        if self.value == Some(next) {
            return Ok(None);
        }
        self.value = Some(next);
        if next == 1 && self.config.edge_direction == "falling"
            || next == 0 && self.config.edge_direction == "rising"
        {
            Ok(None)
        } else {
            Ok(Some(next))
        }
    }
}
struct Source {
    config: Cross,
    history: Option<crate::cross::CrossHistory>,
}
pub struct MonitorSet {
    binary: Vec<Binary>,
    source: Vec<Source>,
    initialized: bool,
    pub last_time: PhysicalTime,
    pub values: BTreeMap<String, f64>,
    pub native_hex: String,
    source_record: Option<(PhysicalTime, BTreeMap<String, f64>)>,
    source_observation: BigUint,
}
impl MonitorSet {
    pub fn new(policy: &BackendPolicy) -> Result<Self, WorkerError> {
        policy.validate()?;
        Ok(Self {
            binary: policy
                .a2d
                .iter()
                .map(|c| Binary {
                    config: c.clone(),
                    value: None,
                })
                .collect(),
            source: policy
                .cross
                .iter()
                .map(|c| Source {
                    config: c.clone(),
                    history: None,
                })
                .collect(),
            initialized: false,
            last_time: PhysicalTime::zero(),
            values: BTreeMap::new(),
            native_hex: String::new(),
            source_record: None,
            source_observation: 0u32.into(),
        })
    }
    fn checked(
        &self,
        o: &AcceptedObservation,
    ) -> Result<(BTreeMap<String, f64>, Vec<f64>), WorkerError> {
        let values: BTreeMap<_, _> = o.voltages.iter().cloned().collect();
        if values.len() != o.voltages.len() || values.values().any(|v| !v.is_finite()) {
            return Err(error("invalid coherent voltage batch"));
        }
        for c in &self.binary {
            if !values.contains_key(&vector_name(&c.config.node)) {
                return Err(error("missing A2D observation"));
            }
        }
        let mut differences = Vec::new();
        for c in &self.source {
            let v = values
                .get(&vector_name(&c.config.node))
                .ok_or_else(|| error("missing source crossing observation"))?
                - c.config.threshold.finite_f64()?;
            if !v.is_finite() {
                return Err(error("nonfinite source crossing difference"));
            }
            differences.push(v);
        }
        Ok((values, differences))
    }
    pub fn initialize(&mut self, o: &AcceptedObservation) -> Result<AnalogArrival, WorkerError> {
        if self.initialized || !o.time.is_zero() {
            return Err(error("monitor baseline requires one time-zero observation"));
        }
        let (values, differences) = self.checked(o)?;
        let mut notifications = Vec::new();
        for c in &mut self.binary {
            let v = values[&vector_name(&c.config.node)];
            let bit = i32::from(v >= c.config.threshold_volts.finite_f64()?);
            c.value = Some(bit);
            notifications.push(A2DNotification {
                bridge_id: c.config.bridge_id.clone(),
                value: bit,
            });
        }
        for (c, v) in self.source.iter_mut().zip(differences) {
            c.history = Some(crate::cross::CrossHistory::initialize(
                amsforge_rust_runtime::values::Value::Real(v),
            )?);
        }
        self.values = values;
        self.native_hex = o.native_hex.clone();
        self.initialized = true;
        Ok(AnalogArrival {
            time: PhysicalTime::zero(),
            notifications,
            cross_notifications: vec![],
        })
    }
    pub fn accept(
        &mut self,
        o: &AcceptedObservation,
    ) -> Result<Option<AnalogArrival>, WorkerError> {
        if !self.initialized {
            return Err(error("accepted monitor baseline is missing"));
        }
        if o.time < self.last_time {
            return Ok(None);
        }
        let (values, differences) = self.checked(o)?;
        let source_changed = !self.source.is_empty()
            && !o.time.is_zero()
            && self.source_record.as_ref() != Some(&(o.time.clone(), values.clone()));
        if source_changed
            && self
                .source_record
                .as_ref()
                .is_some_and(|(t, _)| o.time <= *t)
        {
            return Err(error("changed same-time source crossing callback"));
        }
        let mut cross_notifications = Vec::new();
        if source_changed {
            self.source_observation += 1u32;
            for (c, v) in self.source.iter_mut().zip(differences) {
                if let Some(side) = c
                    .history
                    .as_mut()
                    .ok_or_else(|| error("source crossing baseline missing"))?
                    .accept(
                        amsforge_rust_runtime::values::Value::Real(v),
                        i32::from(direction(&c.config.direction)?),
                    )?
                {
                    cross_notifications.push(CrossNotification {
                        monitor_id: c.config.monitor_id.clone(),
                        direction: side as i8,
                        observation_id: self.source_observation.clone(),
                    });
                }
            }
            self.source_record = Some((o.time.clone(), values.clone()));
        }
        let mut notifications = Vec::new();
        for c in &mut self.binary {
            if let Some(value) = c.observe(values[&vector_name(&c.config.node)])? {
                notifications.push(A2DNotification {
                    bridge_id: c.config.bridge_id.clone(),
                    value,
                });
            }
        }
        self.last_time = o.time.clone();
        self.values = values;
        self.native_hex = o.native_hex.clone();
        Ok(Some(AnalogArrival {
            time: o.time.clone(),
            notifications,
            cross_notifications,
        }))
    }
    pub fn reevaluate(
        &mut self,
        ideal: &BTreeMap<String, f64>,
    ) -> Result<AnalogArrival, WorkerError> {
        let mut notifications = Vec::new();
        for c in &mut self.binary {
            let node = vector_name(&c.config.node);
            let v = ideal
                .get(&node)
                .or_else(|| self.values.get(&node))
                .ok_or_else(|| error("missing same-time retained voltage"))?;
            if let Some(value) = c.observe(*v)? {
                notifications.push(A2DNotification {
                    bridge_id: c.config.bridge_id.clone(),
                    value,
                });
            }
        }
        Ok(AnalogArrival {
            time: self.last_time.clone(),
            notifications,
            cross_notifications: vec![],
        })
    }
    pub fn stop_settings(&self) -> Result<Vec<(String, f64, &'static str)>, WorkerError> {
        self.binary
            .iter()
            .map(|c| {
                let (trip, operator) = c.trip()?;
                Ok((c.config.node.clone(), trip, operator))
            })
            .collect()
    }
    pub fn output_inventory(&self) -> Result<Vec<(String, f64, i32, f64)>, WorkerError> {
        self.binary
            .iter()
            .filter(|c| c.config.observation == "model_output")
            .map(|c| {
                Ok((
                    c.config.node.clone(),
                    c.trip()?.0,
                    if c.value == Some(0) { 1 } else { -1 },
                    1e-16,
                ))
            })
            .collect()
    }
    pub fn source_inventory(&self) -> Result<Vec<(String, f64, i32, f64)>, WorkerError> {
        let mut out: Vec<(String, f64, i32, f64)> = Vec::new();
        for c in &self.source {
            let node = vector_name(&c.config.node);
            let threshold = c.config.threshold.finite_f64()?;
            if !out
                .iter()
                .any(|(n, t, _, _)| vector_name(n) == node && *t == threshold)
            {
                out.push((c.config.node.clone(), threshold, 0, 1e-16));
            }
        }
        Ok(out)
    }
    pub fn source_stops(&self) -> Result<Vec<(String, f64, &'static str)>, WorkerError> {
        let mut out: Vec<(String, f64, &'static str)> = Vec::new();
        for c in &self.source {
            let threshold = c.config.threshold.finite_f64()?;
            let node = c.config.node.clone();
            let operators = match c
                .history
                .as_ref()
                .and_then(crate::cross::CrossHistory::side)
            {
                Some(-1) => vec![">"],
                Some(1) => vec!["<"],
                _ => vec![">", "<"],
            };
            for op in operators {
                if !out.iter().any(|(n, t, o)| {
                    vector_name(n) == vector_name(&node) && *t == threshold && *o == op
                }) {
                    out.push((node.clone(), threshold, op));
                }
            }
        }
        Ok(out)
    }
    pub fn source_baseline(&self) -> serde_json::Value {
        serde_json::Value::Array(self.source.iter().map(|c|serde_json::json!({"monitor_id":c.config.monitor_id,"node":c.config.node,"voltage":self.values.get(&vector_name(&c.config.node)),"side":c.history.as_ref().and_then(crate::cross::CrossHistory::side).unwrap_or(0)})).collect())
    }
}

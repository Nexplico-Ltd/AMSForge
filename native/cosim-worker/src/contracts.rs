// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Backend-neutral owned observations; a callback name alone is not qualification.
use crate::error::WorkerError;
use amsforge_rust_runtime::physical_time::PhysicalTime;
use num_bigint::BigUint;
#[derive(Clone, Debug)]
pub struct AcceptedObservation {
    pub native_time: f64,
    pub native_hex: String,
    pub time: PhysicalTime,
    pub voltages: Vec<(String, f64)>,
    pub sequence: BigUint,
    pub evidence: Vec<(String, String)>,
}
pub trait AnalogObserver: Send {
    fn accepted(&mut self, observation: &AcceptedObservation) -> Result<(), WorkerError>;
    fn arrived(&mut self, _: &PhysicalTime) -> Result<(), WorkerError> {
        Ok(())
    }
    fn message(&mut self, _: &str) -> Result<(), WorkerError> {
        Ok(())
    }
    fn initialized(&mut self, _: &[String]) -> Result<(), WorkerError> {
        Ok(())
    }
    fn source(&mut self, _kind: &str, _name: &str, _time: f64) -> Result<f64, WorkerError> {
        Err(WorkerError::new(
            "ngspice-callback",
            "unregistered external source",
        ))
    }
    fn sync(
        &mut self,
        _actual: f64,
        _delta: f64,
        _old: f64,
        _redo: i32,
        _ident: i32,
        _location: i32,
    ) -> Result<Option<f64>, WorkerError> {
        Ok(None)
    }
}

#[derive(Clone, Debug, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BindingSet {
    pub a2d: Vec<crate::policy::InputBinding>,
    pub d2a: Vec<crate::policy::OutputBinding>,
    pub sampled_real: Vec<crate::policy::InputBinding>,
    pub cross: Vec<crate::policy::CrossBinding>,
    pub settle_d2a_before_a2d: bool,
}
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct A2DNotification {
    pub bridge_id: String,
    pub value: i32,
}
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct CrossNotification {
    pub monitor_id: String,
    pub direction: i8,
    pub observation_id: BigUint,
}
#[derive(Clone, Debug)]
pub struct AnalogArrival {
    pub time: PhysicalTime,
    pub notifications: Vec<A2DNotification>,
    pub cross_notifications: Vec<CrossNotification>,
}
#[derive(Clone, Debug)]
pub struct D2AUpdate {
    pub bridge_id: String,
    pub channel: String,
    pub value: crate::policy::Scalar,
}
#[derive(Clone, Debug)]
pub struct SampledReal {
    pub bridge_id: String,
    pub value: f64,
}
#[derive(Clone, Debug)]
pub struct VoltageProbe {
    pub key: String,
    pub node: String,
    pub proof: String,
}
pub trait AnalogAdapter {
    fn initialize(&mut self) -> Result<AnalogArrival, WorkerError>;
    fn advance(&mut self, limit: &PhysicalTime) -> Result<AnalogArrival, WorkerError>;
    fn apply_updates(
        &mut self,
        time: &PhysicalTime,
        updates: &[D2AUpdate],
    ) -> Result<(), WorkerError>;
    fn reevaluate(&mut self, time: &PhysicalTime) -> Result<AnalogArrival, WorkerError>;
    fn sample_at(&mut self, time: &PhysicalTime) -> Result<Vec<SampledReal>, WorkerError>;
}

/// Scientific synchronization records remain typed until the output boundary.
#[derive(Clone, Debug)]
pub struct CrossActivation {
    pub monitor_id: String,
    pub body_id: String,
    pub direction: i8,
    pub observation_id: BigUint,
}
#[derive(Clone, Debug)]
pub struct SyncRecord {
    pub time: PhysicalTime,
    pub iteration: BigUint,
    pub operation: &'static str,
    pub source: Option<CrossActivation>,
    pub bridge_id: Option<String>,
    pub value: Option<crate::policy::Scalar>,
}
#[derive(Clone, Debug)]
pub struct BridgeTransfer {
    pub bridge_id: String,
    pub direction: &'static str,
    pub value: crate::policy::Scalar,
    pub time: PhysicalTime,
    pub iteration: BigUint,
    pub sequence: BigUint,
}
pub trait RuntimeObserver: amsforge_rust_runtime::physical_delivery::PhysicalObserver {
    fn sync(
        &mut self,
        record: &SyncRecord,
    ) -> Result<(), amsforge_rust_runtime::values::RuntimeError>;
    fn transfer(
        &mut self,
        record: &BridgeTransfer,
    ) -> Result<(), amsforge_rust_runtime::values::RuntimeError>;
    fn observation(
        &mut self,
        _: &PhysicalTime,
        _: &[(String, amsforge_rust_runtime::values::Value)],
    ) -> Result<(), amsforge_rust_runtime::values::RuntimeError> {
        Ok(())
    }
    fn requested(
        &mut self,
        _: &PhysicalTime,
        _: &[(String, amsforge_rust_runtime::values::Value)],
    ) -> Result<(), amsforge_rust_runtime::values::RuntimeError> {
        Ok(())
    }
}
#[derive(Clone, Debug)]
pub struct RunSummary {
    pub final_time: PhysicalTime,
    pub state: Vec<(String, amsforge_rust_runtime::values::Value)>,
    pub dispatches: BigUint,
    pub iterations: BigUint,
}

// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Single-owner output state shared by checked, nonreentrant observer handles.
pub mod canonical;
pub mod cdr;
pub(crate) mod evidence;
pub mod finalize;
pub mod recording;
pub mod traces;
use crate::{
    contracts::{
        AcceptedObservation, AnalogObserver, BridgeTransfer, RunSummary, RuntimeObserver,
        SyncRecord,
    },
    error::WorkerError,
};
use amsforge_rust_runtime::{
    physical_delivery::{PhysicalCommit, PhysicalObserver},
    physical_queue::PhysicalEvent,
    physical_time::PhysicalTime,
    values::{RuntimeError, Value},
};
use canonical::TraceRecord;
use num_bigint::BigUint;
use std::{
    collections::BTreeMap,
    path::{Path, PathBuf},
    sync::{Arc, Mutex},
};
use traces::{TraceSummary, TraceWriter};
fn error(message: &str) -> WorkerError {
    WorkerError::new("output", message)
}
fn runtime_error(e: WorkerError) -> RuntimeError {
    let mut r = RuntimeError::context_free(e.message);
    r.category = e.category;
    r
}
pub struct OutputSpec {
    pub module: String,
    pub sampled_targets: Vec<(String, String)>,
    pub control_voltage_key: Option<String>,
    pub source_cross: bool,
}
pub struct WorkerOutputs {
    directory: PathBuf,
    spec: OutputSpec,
    writers: BTreeMap<String, TraceWriter>,
    last: Option<AcceptedObservation>,
    arrival_time: Option<PhysicalTime>,
    expected_observation: BigUint,
    failed: Option<WorkerError>,
    finished: bool,
    recording: Option<recording::PassiveRecorder>,
    pub recording_summary: Option<recording::RecordingSummary>,
}
impl WorkerOutputs {
    pub fn create(directory: &Path, spec: OutputSpec) -> Result<Self, WorkerError> {
        if spec.module.is_empty()
            || spec
                .sampled_targets
                .iter()
                .any(|(id, t)| id.is_empty() || t.is_empty())
            || spec
                .sampled_targets
                .iter()
                .map(|(id, _)| id)
                .collect::<std::collections::BTreeSet<_>>()
                .len()
                != spec.sampled_targets.len()
        {
            return Err(error("invalid output specification"));
        }
        let mut names = vec![
            "events.ndjson",
            "assignments.ndjson",
            "synchronization.ndjson",
            "sampled-voltages.ndjson",
            "voltages.ndjson",
            "ngspice-messages.ndjson",
        ];
        if spec.source_cross {
            names.push("source-cross-notifications.ndjson");
        }
        if spec.control_voltage_key.is_some() {
            names.push("cdr-grid-raw.ndjson");
        }
        let mut writers = BTreeMap::new();
        for name in names {
            writers.insert(name.into(), TraceWriter::create(&directory.join(name))?);
        }
        Ok(Self {
            directory: directory.into(),
            spec,
            writers,
            last: None,
            arrival_time: None,
            expected_observation: 0u32.into(),
            failed: None,
            finished: false,
            recording: None,
            recording_summary: None,
        })
    }
    pub fn attach_recording(&mut self, spec: &recording::RecordingSpec) -> Result<(), WorkerError> {
        if self.recording.is_some()
            || self.last.is_some()
            || self.expected_observation != BigUint::from(0u32)
        {
            return Err(error("recording must be attached once before execution"));
        }
        self.recording = Some(recording::PassiveRecorder::create(&self.directory, spec)?);
        Ok(())
    }
    pub fn record_initial(&mut self, state: &[(String, Value)]) -> Result<(), WorkerError> {
        if let Some(r) = &mut self.recording {
            r.initial(state)?;
        }
        Ok(())
    }
    pub fn recording_context(
        &mut self,
        provenance: Vec<(String, String)>,
        tick_period: Option<PhysicalTime>,
    ) -> Result<(), WorkerError> {
        if let Some(r) = &mut self.recording {
            r.metadata_context(provenance, tick_period)?;
        }
        Ok(())
    }
    fn write(&mut self, name: &str, row: &TraceRecord<'_>) -> Result<(), WorkerError> {
        self.writers
            .get_mut(name)
            .ok_or_else(|| error("unexpected output stream"))?
            .write_record(row)
    }
    pub fn finish(
        &mut self,
        summary: &RunSummary,
    ) -> Result<BTreeMap<String, TraceSummary>, WorkerError> {
        if let Some(e) = &self.failed {
            return Err(e.clone());
        }
        if self.finished {
            return Err(error("outputs already finished"));
        }
        let result: Result<BTreeMap<String, TraceSummary>, WorkerError> = (|| {
            let mut state = TraceWriter::create(&self.directory.join("state.json"))?;
            state.write_record(&TraceRecord::State {
                module: &self.spec.module,
                summary,
            })?;
            self.writers.insert("state.json".into(), state);
            let mut summaries = BTreeMap::new();
            for (name, w) in &mut self.writers {
                summaries.insert(name.clone(), w.finish()?);
            }
            if let Some(r) = &mut self.recording {
                self.recording_summary = Some(r.finish()?);
            }
            Ok(summaries)
        })();
        if let Err(e) = &result {
            self.failed = Some(e.clone());
        } else {
            self.finished = true;
        }
        result
    }
}
impl Drop for WorkerOutputs {
    fn drop(&mut self) {
        if !self.finished {
            for writer in self.writers.values_mut() {
                writer.abort();
            }
        }
    }
}
#[derive(Clone)]
pub struct OutputHandle(Arc<Mutex<WorkerOutputs>>);
impl OutputHandle {
    pub fn new(outputs: WorkerOutputs) -> Self {
        Self(Arc::new(Mutex::new(outputs)))
    }
    pub fn with<T>(
        &self,
        f: impl FnOnce(&mut WorkerOutputs) -> Result<T, WorkerError>,
    ) -> Result<T, WorkerError> {
        let mut out = self
            .0
            .try_lock()
            .map_err(|_| error("reentrant or poisoned output observer"))?;
        if let Some(e) = &out.failed {
            return Err(e.clone());
        }
        if out.finished {
            return Err(error("outputs are finished"));
        }
        let result = f(&mut out);
        if let Err(e) = &result {
            if out.failed.is_none() {
                out.failed = Some(e.clone());
            }
        }
        result
    }
    pub fn finish(
        &self,
        summary: &RunSummary,
    ) -> Result<BTreeMap<String, TraceSummary>, WorkerError> {
        self.with(|out| out.finish(summary))
    }
}
impl PhysicalObserver for OutputHandle {
    fn event(&mut self, e: &PhysicalEvent) -> Result<(), RuntimeError> {
        self.with(|o| o.write("events.ndjson", &TraceRecord::Event(e)))
            .map_err(runtime_error)
    }
    fn commit(&mut self, c: &PhysicalCommit) -> Result<(), RuntimeError> {
        self.with(|o| {
            if let Some(r) = &mut o.recording {
                r.commit(c)?;
            }
            o.write("assignments.ndjson", &TraceRecord::Assignment(c))?;
            Ok(())
        })
        .map_err(runtime_error)
    }
}
impl RuntimeObserver for OutputHandle {
    fn sync(&mut self, r: &SyncRecord) -> Result<(), RuntimeError> {
        self.with(|o| {
            o.write("synchronization.ndjson", &TraceRecord::Sync(r))?;
            if let Some(c) = &r.source {
                o.write(
                    "source-cross-notifications.ndjson",
                    &TraceRecord::Source {
                        time: &r.time,
                        monitor_id: &c.monitor_id,
                        direction: c.direction,
                        observation_id: &c.observation_id,
                    },
                )?;
            }
            Ok(())
        })
        .map_err(runtime_error)
    }
    fn transfer(&mut self, r: &BridgeTransfer) -> Result<(), RuntimeError> {
        self.with(|o| {
            if let Some(recorder) = &mut o.recording {
                recorder.transfer(r)?;
            }
            if r.direction == "sampled_real" {
                let target = o
                    .spec
                    .sampled_targets
                    .iter()
                    .find(|(id, _)| id == &r.bridge_id)
                    .map(|(_, t)| t.clone())
                    .ok_or_else(|| error("unknown sampled transfer"))?;
                let crate::policy::Scalar::Real(value) = r.value else {
                    return Err(error("sampled transfer requires binary64"));
                };
                o.write(
                    "sampled-voltages.ndjson",
                    &TraceRecord::Sample {
                        time: &r.time,
                        bridge_id: &r.bridge_id,
                        target: &target,
                        value,
                    },
                )?;
            }
            Ok(())
        })
        .map_err(runtime_error)
    }
    fn requested(&mut self, t: &PhysicalTime, _: &[(String, Value)]) -> Result<(), RuntimeError> {
        self.with(|o| {
            if let Some(r) = &mut o.recording {
                if o.arrival_time.as_ref() != Some(t) {
                    return Err(error(
                        "requested recording requires a confirmed native arrival",
                    ));
                }
                r.analog(
                    o.last
                        .as_ref()
                        .ok_or_else(|| error("missing accepted recording snapshot"))?,
                    Some(t),
                )?;
            }
            Ok(())
        })
        .map_err(runtime_error)
    }
    fn observation(&mut self, t: &PhysicalTime, _: &[(String, Value)]) -> Result<(), RuntimeError> {
        self.with(|o| {
            if let Some(key) = &o.spec.control_voltage_key {
                if o.arrival_time.as_ref() != Some(t) {
                    return Err(error(
                        "observation time must match confirmed native arrival",
                    ));
                }
                let value = o
                    .last
                    .as_ref()
                    .and_then(|last| last.voltages.iter().find(|(k, _)| k == key))
                    .map(|(_, v)| *v)
                    .ok_or_else(|| error("missing accepted observation voltage"))?;
                o.write(
                    "cdr-grid-raw.ndjson",
                    &TraceRecord::Grid {
                        time: t,
                        voltage: value,
                    },
                )?;
            }
            Ok(())
        })
        .map_err(runtime_error)
    }
}
impl AnalogObserver for OutputHandle {
    fn arrived(&mut self, time: &PhysicalTime) -> Result<(), WorkerError> {
        self.with(|o| {
            if o.last.is_none() {
                return Err(error("native arrival lacks an accepted observation"));
            }
            o.arrival_time = Some(time.clone());
            Ok(())
        })
    }

    fn accepted(&mut self, a: &AcceptedObservation) -> Result<(), WorkerError> {
        self.with(|o| {
            if !a.native_time.is_finite()
                || a.native_time < 0.0
                || a.sequence != o.expected_observation
                || o.last.as_ref().is_some_and(|last| a.time < last.time)
            {
                return Err(error("invalid accepted output coordinate"));
            }
            o.write("voltages.ndjson", &TraceRecord::Voltages(a))?;
            if let Some(r) = &mut o.recording {
                r.analog(a, None)?;
            }
            o.last = Some(a.clone());
            o.arrival_time = None;
            o.expected_observation += 1u32;
            Ok(())
        })
    }
    fn message(&mut self, text: &str) -> Result<(), WorkerError> {
        self.with(|o| o.write("ngspice-messages.ndjson", &TraceRecord::Message(text)))
    }
}

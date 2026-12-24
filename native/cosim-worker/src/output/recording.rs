// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Passive native recording with the existing gzip and saved-row contracts.
mod codec;
mod compression;
pub(crate) mod json;
mod passive;
mod scan;
mod types;
use crate::error::WorkerError;
use amsforge_rust_runtime::physical_time::PhysicalTime;
pub use codec::{RecordingObservation, ReferenceValue};
pub use compression::{compression_identity, CompressionIdentity};
use flate2::{write::GzEncoder, Compression, GzBuilder};
use json::{error, integer, obj, text, Json as J};
use num_bigint::BigUint;
pub use passive::PassiveRecorder;
pub use scan::validate_recording;
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    fs::{File, OpenOptions},
    io::{Read, Write},
    os::{fd::IntoRawFd, unix::fs::OpenOptionsExt},
    path::{Path, PathBuf},
};
pub use types::{RecordedSignal, RecordingPolicy, RecordingSpec, RequestedGrid};
#[derive(Clone, Debug)]
pub struct RecordingSummary {
    pub total_count: BigUint,
    pub counts: BTreeMap<(String, String), BigUint>,
    pub stream_sha256: String,
    pub metadata: Vec<u8>,
}
pub struct RecordingWriter {
    directory: PathBuf,
    spec: RecordingSpec,
    encoder: Option<GzEncoder<File>>,
    buffer: Vec<u8>,
    pub total_count: BigUint,
    counts: BTreeMap<(String, String), BigUint>,
    failed: Option<WorkerError>,
    finished: bool,
    summary: Option<RecordingSummary>,
    provenance: Vec<(String, String)>,
    tick_period: Option<PhysicalTime>,
}
fn sync_close(file: File) -> Result<(), WorkerError> {
    file.sync_all()?;
    let fd = file.into_raw_fd();
    if unsafe { libc::close(fd) } != 0 {
        return Err(error(format!(
            "recording close failed: {}",
            std::io::Error::last_os_error()
        )));
    }
    Ok(())
}
pub(crate) fn digest_file(path: &Path) -> Result<String, WorkerError> {
    let mut file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW)
        .open(path)?;
    if !file.metadata()?.is_file() {
        return Err(error("recording artifact is not a regular file"));
    }
    let mut h = Sha256::new();
    let mut bytes = [0; 65536];
    loop {
        let n = file.read(&mut bytes)?;
        if n == 0 {
            break;
        }
        h.update(&bytes[..n]);
    }
    Ok(format!("{:x}", h.finalize()))
}
impl RecordingWriter {
    pub fn create(directory: &Path, spec: &RecordingSpec) -> Result<Self, WorkerError> {
        spec.validate()?;
        let file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(directory.join("probe-observations.ndjson.gz"))?;
        let encoder = GzBuilder::new()
            .mtime(0)
            .operating_system(255)
            .write(file, Compression::new(6));
        Ok(Self {
            directory: directory.into(),
            spec: spec.clone(),
            encoder: Some(encoder),
            buffer: Vec::with_capacity(1048576),
            total_count: 0u32.into(),
            counts: spec.expected_counts(),
            failed: None,
            finished: false,
            summary: None,
            provenance: vec![],
            tick_period: None,
        })
    }
    pub fn buffered_bytes(&self) -> usize {
        self.buffer.len()
    }
    fn active(&self) -> Result<(), WorkerError> {
        if let Some(e) = &self.failed {
            return Err(e.clone());
        }
        if self.finished || self.encoder.is_none() {
            return Err(error("recording writer is closed"));
        }
        Ok(())
    }
    fn latch<T>(&mut self, value: Result<T, WorkerError>) -> Result<T, WorkerError> {
        if let Err(e) = &value {
            if self.failed.is_none() {
                self.failed = Some(e.clone());
            }
        }
        value
    }
    pub fn set_metadata_context(
        &mut self,
        provenance: Vec<(String, String)>,
        tick_period: Option<PhysicalTime>,
    ) -> Result<(), WorkerError> {
        self.active()?;
        if tick_period.as_ref().is_some_and(PhysicalTime::is_zero)
            || provenance
                .iter()
                .map(|(k, _)| k)
                .collect::<std::collections::BTreeSet<_>>()
                .len()
                != provenance.len()
        {
            return Err(error("invalid recording metadata context"));
        }
        self.provenance = provenance;
        self.tick_period = tick_period;
        Ok(())
    }
    fn flush(&mut self) -> Result<(), WorkerError> {
        let r = self
            .encoder
            .as_mut()
            .ok_or_else(|| error("recording encoder is closed"))?
            .write_all(&self.buffer)
            .map_err(Into::into);
        self.latch(r)?;
        self.buffer.clear();
        Ok(())
    }
    pub fn append(&mut self, row: &RecordingObservation) -> Result<(), WorkerError> {
        self.active()?;
        let result = (|| {
            let signal = self.spec.signal(&row.signal_id)?;
            if signal.operation != row.operation
                || signal.value_type != row.value_type
                || row.sequence != self.total_count
                || !self
                    .counts
                    .contains_key(&(row.signal_id.clone(), row.acquisition.clone()))
            {
                return Err(error(
                    "recording signal, acquisition, type or contiguous sequence mismatch",
                ));
            }
            let line = row.encode()?;
            if self.buffer.len() + line.len() > 1048576 {
                self.flush()?;
            }
            self.buffer.extend_from_slice(&line);
            self.total_count += 1u32;
            *self
                .counts
                .get_mut(&(row.signal_id.clone(), row.acquisition.clone()))
                .unwrap() += 1u32;
            Ok(())
        })();
        self.latch(result)
    }
    fn metadata(&self, sha: &str) -> J {
        let mut evidence = vec![
            J::Array(vec![
                text("event_commit_contract"),
                text("passive-commit-v1"),
            ]),
            J::Array(vec![
                text("bridge_transfer_contract"),
                text("passive-transfer-v1"),
            ]),
        ];
        if !self.spec.analog_bindings.is_empty() {
            evidence.push(J::Array(vec![
                text("native_contract"),
                text("raw-CKTdump-after-accept-v1"),
            ]));
        }
        obj([
            (
                "signals",
                J::Array(self.spec.signals.iter().map(types::signal_data).collect()),
            ),
            ("plan", self.spec.plan.clone()),
            ("policy", self.spec.policy.data()),
            (
                "provenance",
                J::Array(
                    self.provenance
                        .iter()
                        .map(|(k, v)| J::Array(vec![text(k), text(v)]))
                        .collect(),
                ),
            ),
            ("stream_path", text("probe-observations.ndjson.gz")),
            ("stream_sha256", text(sha)),
            ("total_count", integer(self.total_count.clone())),
            (
                "counts",
                J::Array(
                    self.counts
                        .iter()
                        .map(|((sid, acq), n)| {
                            J::Array(vec![text(sid), text(acq), integer(n.clone())])
                        })
                        .collect(),
                ),
            ),
            (
                "tick_period",
                self.tick_period.as_ref().map_or(J::Null, types::time_data),
            ),
            ("capture_evidence", J::Array(evidence)),
            ("status", text("completed")),
            ("schema_version", text("1.0")),
        ])
    }
    pub fn finish(&mut self) -> Result<RecordingSummary, WorkerError> {
        if let Some(e) = &self.failed {
            return Err(e.clone());
        }
        if let Some(summary) = &self.summary {
            return Ok(summary.clone());
        }
        self.active()?;
        let result = (|| {
            self.flush()?;
            let file = self.encoder.take().unwrap().finish()?;
            sync_close(file)?;
            let sha = digest_file(&self.directory.join("probe-observations.ndjson.gz"))?;
            let mut bytes = self.metadata(&sha).bytes()?;
            bytes.push(b'\n');
            if bytes.len() > 16 * 1048576 {
                return Err(error("recording metadata exceeds 16 MiB"));
            }
            let mut file = OpenOptions::new()
                .write(true)
                .create_new(true)
                .mode(0o600)
                .open(self.directory.join("probe-recording.json"))?;
            file.write_all(&bytes)?;
            sync_close(file)?;
            let summary = validate_recording(&self.directory, &self.spec)?;
            if summary.metadata != bytes || summary.stream_sha256 != sha {
                return Err(error("recording changed during final validation"));
            }
            Ok(summary)
        })();
        let summary = self.latch(result)?;
        self.finished = true;
        self.summary = Some(summary.clone());
        Ok(summary)
    }
    pub fn abort(&mut self) {
        self.encoder.take();
        self.buffer.clear();
        for name in ["probe-observations.ndjson.gz", "probe-recording.json"] {
            let _ = std::fs::remove_file(self.directory.join(name));
        }
        self.finished = true;
        if self.failed.is_none() {
            self.failed = Some(error("recording was aborted"));
        }
    }
}
impl Drop for RecordingWriter {
    fn drop(&mut self) {
        if !self.finished {
            self.abort();
        }
    }
}

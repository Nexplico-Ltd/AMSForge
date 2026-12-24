// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Bounded row/byte staging with checked write, fsync and close before sealing.
use super::canonical::{self, TraceRecord};
use crate::error::WorkerError;
use num_bigint::BigUint;
use sha2::{Digest, Sha256};
use std::{
    fs::{File, OpenOptions},
    io::{Seek, Write},
    os::{fd::IntoRawFd, unix::fs::OpenOptionsExt},
    path::{Path, PathBuf},
};
const ROWS: usize = 1024;
const BYTES: usize = 1048576;
#[derive(Clone, Debug)]
pub struct TraceSummary {
    pub records: BigUint,
    pub bytes: BigUint,
    pub sha256: String,
}
pub struct TraceWriter {
    file: Option<File>,
    path: Option<PathBuf>,
    buffer: Vec<u8>,
    buffered: usize,
    records: BigUint,
    bytes: BigUint,
    hash: Sha256,
    sealed: bool,
    failed: Option<WorkerError>,
    summary: Option<TraceSummary>,
}
fn error(message: impl Into<String>) -> WorkerError {
    WorkerError::new("output", message)
}
impl TraceWriter {
    pub fn create(path: &Path) -> Result<Self, WorkerError> {
        let f = OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(path)?;
        let mut w = Self::from_file(f)?;
        w.path = Some(path.to_owned());
        Ok(w)
    }
    /// Own an empty sink; devices permit real kernel failure qualification.
    pub fn from_file(mut file: File) -> Result<Self, WorkerError> {
        let meta = file.metadata()?;
        if meta.len() != 0 || meta.is_file() && file.stream_position()? != 0 {
            return Err(error("trace sink must be empty at offset zero"));
        }
        Ok(Self {
            file: Some(file),
            path: None,
            buffer: Vec::with_capacity(BYTES),
            buffered: 0,
            records: 0u32.into(),
            bytes: 0u32.into(),
            hash: Sha256::new(),
            sealed: false,
            failed: None,
            summary: None,
        })
    }
    pub fn buffered_records(&self) -> usize {
        self.buffered
    }
    pub fn buffered_bytes(&self) -> usize {
        self.buffer.len()
    }
    fn latch<T>(&mut self, r: Result<T, WorkerError>) -> Result<T, WorkerError> {
        if let Err(e) = &r {
            if self.failed.is_none() {
                self.failed = Some(e.clone());
            }
        }
        r
    }
    fn active(&self) -> Result<(), WorkerError> {
        if let Some(e) = &self.failed {
            return Err(e.clone());
        }
        if self.sealed || self.file.is_none() {
            return Err(error("trace sink is closed"));
        }
        Ok(())
    }
    fn flush(&mut self) -> Result<(), WorkerError> {
        let r = self
            .file
            .as_mut()
            .ok_or_else(|| error("trace sink is closed"))?
            .write_all(&self.buffer)
            .map_err(|e| error(format!("trace write failed: {e}")));
        self.latch(r)?;
        self.buffer.clear();
        self.buffered = 0;
        Ok(())
    }
    pub fn write_record(&mut self, record: &TraceRecord<'_>) -> Result<(), WorkerError> {
        self.active()?;
        let rendered = canonical::trace(record);
        let line = self.latch(rendered)?;
        self.write_line(line)
    }
    pub(crate) fn write_value(
        &mut self,
        value: &canonical::CanonicalValue<'_>,
    ) -> Result<(), WorkerError> {
        self.active()?;
        let rendered = canonical::render(value, true);
        let mut line = self.latch(rendered)?;
        line.push(b'\n');
        self.write_line(line)
    }
    fn write_line(&mut self, line: Vec<u8>) -> Result<(), WorkerError> {
        if !self.buffer.is_empty() && line.len() > BYTES - self.buffer.len() {
            self.flush()?;
        }
        if line.len() > BYTES {
            let r = self
                .file
                .as_mut()
                .unwrap()
                .write_all(&line)
                .map_err(|e| error(format!("oversized trace write failed: {e}")));
            self.latch(r)?;
        } else {
            self.buffer.extend_from_slice(&line);
            self.buffered += 1;
        }
        self.hash.update(&line);
        self.records += 1u32;
        self.bytes += line.len();
        if self.buffered >= ROWS {
            self.flush()?;
        }
        Ok(())
    }
    pub fn finish(&mut self) -> Result<TraceSummary, WorkerError> {
        if let Some(e) = &self.failed {
            return Err(e.clone());
        }
        if let Some(s) = &self.summary {
            return Ok(s.clone());
        }
        self.active()?;
        self.flush()?;
        let file = self.file.take().unwrap();
        let sync = file
            .sync_all()
            .map_err(|e| error(format!("trace fsync failed: {e}")));
        self.latch(sync)?;
        let fd = file.into_raw_fd();
        let close = unsafe { libc::close(fd) };
        if close != 0 {
            let e = error(format!(
                "trace close failed: {}",
                std::io::Error::last_os_error()
            ));
            return self.latch(Err(e));
        }
        let summary = TraceSummary {
            records: self.records.clone(),
            bytes: self.bytes.clone(),
            sha256: format!("{:x}", self.hash.clone().finalize()),
        };
        self.summary = Some(summary.clone());
        self.sealed = true;
        Ok(summary)
    }
    pub fn abort(&mut self) {
        self.file.take();
        self.buffer.clear();
        self.buffered = 0;
        self.sealed = true;
        if let Some(path) = self.path.take() {
            let _ = std::fs::remove_file(path);
        }
        if self.failed.is_none() {
            self.failed = Some(error("trace sink was aborted"));
        }
    }
}
impl Drop for TraceWriter {
    fn drop(&mut self) {
        if !self.sealed {
            self.abort();
        }
    }
}

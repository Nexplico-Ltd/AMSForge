// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Final private artifact scan and terminal record publication.
use crate::{contracts::RunSummary, error::WorkerError, supervision};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    ffi::CString,
    fs::{self, File, OpenOptions},
    io::{Read, Write},
    os::{
        fd::RawFd,
        unix::fs::{MetadataExt, OpenOptionsExt},
    },
    path::{Path, PathBuf},
};

#[derive(Default)]
pub struct RuntimeEvidence {
    pub nonce: String,
    pub input_sha256: Option<Value>,
    pub expected_sha256: BTreeMap<String, String>,
    pub supervisor_fd: Option<RawFd>,
    pub deadline: Option<std::time::Instant>,
}

fn check(evidence: &RuntimeEvidence) -> Result<(), WorkerError> {
    if evidence
        .deadline
        .is_some_and(|deadline| std::time::Instant::now() >= deadline)
    {
        return Err(WorkerError::new(
            "deadline",
            "native worker deadline exceeded before terminal publication",
        ));
    }
    if let Some(fd) = evidence.supervisor_fd {
        supervision::check(fd)?;
    }
    Ok(())
}

fn invalid(message: impl Into<String>) -> WorkerError {
    WorkerError::new("integrity", message)
}

fn publish_no_replace(source: &Path, destination: &Path) -> Result<(), WorkerError> {
    use std::os::unix::ffi::OsStrExt;
    let source = CString::new(source.as_os_str().as_bytes())
        .map_err(|_| invalid("invalid temporary record path"))?;
    let destination = CString::new(destination.as_os_str().as_bytes())
        .map_err(|_| invalid("invalid terminal record path"))?;
    let result = unsafe {
        libc::renameat2(
            libc::AT_FDCWD,
            source.as_ptr(),
            libc::AT_FDCWD,
            destination.as_ptr(),
            libc::RENAME_NOREPLACE,
        )
    };
    if result != 0 {
        return Err(std::io::Error::last_os_error().into());
    }
    Ok(())
}

fn walk(
    root: &Path,
    parent: &Path,
    hashes: &mut BTreeMap<String, String>,
) -> Result<(), WorkerError> {
    for entry in fs::read_dir(parent)? {
        let entry = entry?;
        let path = entry.path();
        let metadata = fs::symlink_metadata(&path)?;
        if metadata.file_type().is_dir() {
            walk(root, &path, hashes)?;
        } else if metadata.file_type().is_file() {
            let relative = path
                .strip_prefix(root)
                .map_err(|_| invalid("result path escaped root"))?;
            let name = relative
                .to_str()
                .ok_or_else(|| invalid("non-UTF8 result path"))?
                .replace(std::path::MAIN_SEPARATOR, "/");
            let mut file = OpenOptions::new()
                .read(true)
                .custom_flags(libc::O_NOFOLLOW)
                .open(&path)?;
            let mut digest = Sha256::new();
            let mut bytes = [0u8; 65536];
            let mut size = 0u64;
            loop {
                let n = file.read(&mut bytes)?;
                if n == 0 {
                    break;
                }
                size = size
                    .checked_add(n as u64)
                    .ok_or_else(|| invalid("artifact size overflow"))?;
                digest.update(&bytes[..n]);
            }
            if size != metadata.len() || file.metadata()?.len() != size {
                return Err(invalid(format!("artifact changed during scan: {name}")));
            }
            file.sync_all()?;
            hashes.insert(name, format!("{:x}", digest.finalize()));
        } else {
            return Err(invalid("unsupported result artifact type"));
        }
    }
    // Child directory entries must be durable before their parent and the terminal record.
    OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_DIRECTORY | libc::O_NOFOLLOW)
        .open(parent)?
        .sync_all()?;
    Ok(())
}

pub fn finish(
    result: &Path,
    record: &Path,
    _summary: RunSummary,
    evidence: RuntimeEvidence,
) -> Result<(), WorkerError> {
    if evidence.nonce.is_empty() || evidence.input_sha256.is_none() {
        return Err(invalid("missing runtime terminal evidence"));
    }
    if record.exists() || fs::symlink_metadata(record).is_ok() {
        return Err(invalid("terminal record already exists"));
    }
    check(&evidence)?;
    if !fs::symlink_metadata(result)?.file_type().is_dir() {
        return Err(invalid("private result must be a directory"));
    }
    let record_parent = record
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    if !fs::symlink_metadata(record_parent)?.file_type().is_dir() {
        return Err(invalid("terminal record parent must be a directory"));
    }
    let mut hashes = BTreeMap::new();
    walk(result, result, &mut hashes)?;
    if !hashes.contains_key("manifest.json") {
        return Err(invalid("missing manifest.json"));
    }
    if hashes != evidence.expected_sha256 {
        return Err(invalid("final artifact inventory or digest mismatch"));
    }
    check(&evidence)?;
    let terminal = json!({
        "schema_version": "1.0",
        "status": "success",
        "nonce": &evidence.nonce,
        "input_sha256": evidence.input_sha256.as_ref().unwrap(),
        "result_sha256": hashes
    });
    let mut bytes = serde_json::to_vec_pretty(&terminal)?;
    bytes.push(b'\n');
    let mut temporary_name = record.as_os_str().to_os_string();
    temporary_name.push(".tmp");
    let temporary = PathBuf::from(temporary_name);
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&temporary)?;
    let mut published = false;
    let owned = file.metadata()?;
    let outcome = (|| -> Result<(), WorkerError> {
        file.write_all(&bytes)?;
        file.sync_all()?;
        check(&evidence)?;
        publish_no_replace(&temporary, record)?;
        published = true;
        File::open(record_parent)?.sync_all()?;
        check(&evidence)?;
        Ok(())
    })();
    if outcome.is_err() {
        let _ = fs::remove_file(&temporary);
        if published
            && fs::symlink_metadata(record).is_ok_and(|current| {
                current.file_type().is_file()
                    && current.dev() == owned.dev()
                    && current.ino() == owned.ino()
            })
        {
            let _ = fs::remove_file(record);
        }
    }
    outcome
}

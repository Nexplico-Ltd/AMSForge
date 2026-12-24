// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Identity of the actual zlib ABI used by the linked native compressor.
use super::{digest_file, json::error};
use crate::error::WorkerError;
use std::{ffi::CStr, path::PathBuf};
#[derive(Clone, Debug, serde::Serialize)]
pub struct CompressionIdentity {
    pub version: String,
    pub library_path: PathBuf,
    pub library_sha256: String,
}
#[link(name = "z")]
extern "C" {
    fn zlibVersion() -> *const libc::c_char;
}
pub fn compression_identity() -> Result<CompressionIdentity, WorkerError> {
    let version = unsafe { zlibVersion() };
    if version.is_null() {
        return Err(error("zlib returned no runtime version"));
    }
    let version = unsafe { CStr::from_ptr(version) }
        .to_str()
        .map_err(|_| error("invalid zlib version"))?
        .to_owned();
    let mut info = std::mem::MaybeUninit::<libc::Dl_info>::zeroed();
    if unsafe { libc::dladdr(zlibVersion as *const libc::c_void, info.as_mut_ptr()) } == 0 {
        return Err(error("cannot identify linked zlib object"));
    }
    let info = unsafe { info.assume_init() };
    if info.dli_fname.is_null() {
        return Err(error("missing zlib object path"));
    }
    use std::os::unix::ffi::OsStrExt;
    let library_path = std::fs::canonicalize(std::ffi::OsStr::from_bytes(
        unsafe { CStr::from_ptr(info.dli_fname) }.to_bytes(),
    ))?;
    let library_sha256 = digest_file(&library_path)?;
    Ok(CompressionIdentity {
        version,
        library_path,
        library_sha256,
    })
}

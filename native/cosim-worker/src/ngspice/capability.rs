// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Symbol availability is not runtime capability/sidecar qualification.
#[derive(Clone, Debug)]
pub struct SymbolAvailability {
    pub breakpoint: bool,
    pub external_discontinuity: bool,
    pub crossing_monitors: bool,
    pub source_crossing_monitors: bool,
}

use crate::{error::WorkerError, strict_json};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs::File,
    io::Read,
    os::fd::AsRawFd,
    path::{Path, PathBuf},
};
#[derive(Clone, Debug)]
pub struct CapabilityRequirements {
    pub storage: bool,
    pub discontinuity: bool,
    pub crossing: bool,
    pub source_cross: bool,
}
pub struct VerifiedLibrary {
    pub path: PathBuf,
    pub library_sha256: String,
    pub evidence: BTreeMap<String, Value>,
    pub sidecars: BTreeMap<String, Vec<u8>>,
    binary: File,
}
impl VerifiedLibrary {
    pub fn load_path(&self) -> PathBuf {
        PathBuf::from(format!("/proc/self/fd/{}", self.binary.as_raw_fd()))
    }
}
fn error(message: impl Into<String>) -> WorkerError {
    WorkerError::new("ngspice-capability", message)
}
fn digest_string(v: &Value) -> bool {
    v.as_str().is_some_and(|s| {
        s.len() == 64
            && s.bytes()
                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    })
}
pub fn verify_library(
    path: &Path,
    needs: &CapabilityRequirements,
) -> Result<VerifiedLibrary, WorkerError> {
    let path = std::fs::canonicalize(path)?;
    let mut binary = File::open(&path)?;
    if !binary.metadata()?.is_file() {
        return Err(error("native library is not a regular file"));
    }
    let mut hash = Sha256::new();
    let mut bytes = [0u8; 65536];
    loop {
        let n = binary.read(&mut bytes)?;
        if n == 0 {
            break;
        }
        hash.update(&bytes[..n]);
    }
    let library_sha256 = format!("{:x}", hash.finalize());
    let identities: Value = serde_json::from_str(include_str!("capability-identities.json"))?;
    let mut evidence = BTreeMap::new();
    let mut sidecars = BTreeMap::new();
    for (required, kind, suffix) in [
        (needs.storage, "storage", "storage"),
        (needs.discontinuity, "discontinuity", "discontinuity"),
        (needs.crossing, "crossing", "crossing"),
        (needs.source_cross, "source_cross", "source-cross"),
    ] {
        if !required {
            continue;
        }
        let raw = std::fs::read(format!("{}.{}.json", path.display(), suffix))
            .map_err(|e| error(format!("missing {kind} sidecar: {e}")))?;
        let mut actual = strict_json::parse(&raw)?;
        let expected = identities[kind]
            .as_object()
            .ok_or_else(|| error("invalid compiled identity catalog"))?;
        let object = actual
            .as_object_mut()
            .ok_or_else(|| error("sidecar must be an object"))?;
        let mut keys: BTreeSet<_> = expected.keys().map(String::as_str).collect();
        keys.insert("library_sha256");
        if kind == "source_cross" {
            keys.insert("physical_probes");
        }
        if object.keys().map(String::as_str).collect::<BTreeSet<_>>() != keys
            || object.get("schema_version").and_then(Value::as_u64) != Some(1)
        {
            return Err(error(format!("invalid {kind} sidecar fields")));
        }
        if expected.iter().any(|(k, v)| object.get(k) != Some(v))
            || object["library_sha256"] != library_sha256
        {
            return Err(error(format!("unqualified {kind} build or binary digest")));
        }
        if kind == "source_cross" {
            let probes = object["physical_probes"]
                .as_object()
                .ok_or_else(|| error("missing physical source-cross qualification"))?;
            if probes.keys().map(String::as_str).collect::<BTreeSet<_>>()
                != BTreeSet::from(["smooth", "zero_plateau", "capacity", "qualification_sha256"])
                || probes.values().any(|v| !digest_string(v))
                || probes["qualification_sha256"] != identities["source_qualification"]
            {
                return Err(error("unrecognized source-cross physical qualification"));
            }
        }
        object.insert(
            "manifest_sha256".into(),
            Value::String(format!("{:x}", Sha256::digest(&raw))),
        );
        evidence.insert(kind.into(), actual);
        sidecars.insert(kind.into(), raw);
    }
    Ok(VerifiedLibrary {
        path,
        library_sha256,
        evidence,
        sidecars,
        binary,
    })
}
pub fn parse_thread_readback(lines: &[String]) -> Result<u32, WorkerError> {
    let values: Vec<_> = lines
        .iter()
        .filter_map(|line| {
            let mut words: Vec<_> = line.split_whitespace().collect();
            if words
                .first()
                .is_some_and(|s| s.eq_ignore_ascii_case("stdout"))
            {
                words.remove(0);
            }
            if words.len() == 2
                && words[0].eq_ignore_ascii_case("num_threads")
                && words[1].bytes().all(|b| b.is_ascii_digit())
            {
                Some(words[1])
            } else {
                None
            }
        })
        .collect();
    if values != ["1"] {
        return Err(error(
            "native thread policy requires exactly one num_threads=1",
        ));
    }
    Ok(1)
}

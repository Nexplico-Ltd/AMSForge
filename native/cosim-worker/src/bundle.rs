// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Descriptor-owned immutable bytes; no original source or unchecked path is reopened.
use crate::{
    error::WorkerError,
    policy::{BackendPolicy, RuntimePolicy, SourceSpan},
    strict_json,
};
use amsforge_rust_runtime::{physical_program::create_session, physical_time::PhysicalTime};
use serde::Deserialize;
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    ffi::CString,
    fs::File,
    io::Read,
    os::fd::{AsRawFd, FromRawFd},
    path::Path,
};
const MAX_DESCRIPTOR: u64 = 16 * 1024 * 1024;
const REFERENCES: [&str; 11] = [
    "module_ir",
    "event_ir",
    "physical_program",
    "source_spans",
    "resolved_bridges",
    "backend",
    "runtime",
    "recording",
    "manifest_seed",
    "artifacts",
    "observations",
];
const CAPABILITIES: [&str; 6] = [
    "mixed-v1",
    "sampled-real-v1",
    "source-cross-v1",
    "recording-v1",
    "cdr-v1",
    "solver-v1",
];
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Asset {
    pub sha256: String,
    pub size: u64,
    pub role: String,
    pub logical_path: Option<String>,
    pub resolved_path: Option<String>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Descriptor {
    schema_version: String,
    kind: String,
    nonce: String,
    assets: BTreeMap<String, Asset>,
    prepared: BTreeMap<String, Option<String>>,
}
pub struct PreparedBundle {
    pub descriptor_sha256: String,
    pub nonce: String,
    pub runtime: RuntimePolicy,
    pub backend: BackendPolicy,
    pub requirements: Vec<String>,
    pub spans: Vec<SourceSpan>,
    pub assets: BTreeMap<String, Asset>,
    pub contents: BTreeMap<String, Vec<u8>>,
    pub references: BTreeMap<String, Option<String>>,
    pub program: Vec<u8>,
}
pub fn safe_path(s: &str) -> Result<(), WorkerError> {
    if s.contains(['\0', '\\']) || s.split('/').any(|s| s.is_empty() || s == "." || s == "..") {
        return Err(WorkerError::input("unsafe asset path"));
    }
    Ok(())
}
fn text(s: &str) -> Result<(), WorkerError> {
    if s.is_empty() || s.contains('\0') {
        return Err(WorkerError::input("expected nonempty text"));
    }
    Ok(())
}
fn open_at(parent: &File, name: &str, directory: bool) -> Result<File, WorkerError> {
    let name = CString::new(name).map_err(|_| WorkerError::input("NUL path"))?;
    let flags = libc::O_RDONLY
        | libc::O_CLOEXEC
        | libc::O_NOFOLLOW
        | libc::O_NONBLOCK
        | if directory { libc::O_DIRECTORY } else { 0 };
    // SAFETY: parent owns a live descriptor; name is NUL terminated; ownership transfers once.
    let fd = unsafe { libc::openat(parent.as_raw_fd(), name.as_ptr(), flags) };
    if fd < 0 {
        return Err(std::io::Error::last_os_error().into());
    }
    let file = unsafe { File::from_raw_fd(fd) };
    if !(if directory {
        file.metadata()?.is_dir()
    } else {
        file.metadata()?.is_file()
    }) {
        return Err(WorkerError::input("unsupported asset file type"));
    }
    Ok(file)
}
fn root(path: &Path) -> Result<(File, String), WorkerError> {
    let absolute = if path.is_absolute() {
        path.to_path_buf()
    } else {
        std::env::current_dir()?.join(path)
    };
    let spelling = absolute
        .to_str()
        .ok_or_else(|| WorkerError::input("non UTF-8 descriptor path"))?;
    let parts: Vec<_> = spelling
        .strip_prefix('/')
        .unwrap_or(spelling)
        .split('/')
        .collect();
    if parts
        .iter()
        .any(|p| p.is_empty() || *p == "." || *p == "..")
    {
        return Err(WorkerError::input("unsafe descriptor path"));
    }
    let mut fd = File::open("/")?;
    for part in &parts[..parts.len() - 1] {
        fd = open_at(&fd, part, true)?;
    }
    Ok((fd, parts[parts.len() - 1].to_string()))
}
fn asset_file(root: &File, name: &str) -> Result<File, WorkerError> {
    safe_path(name)?;
    let pieces: Vec<_> = name.split('/').collect();
    let mut fd = root.try_clone()?;
    for piece in &pieces[..pieces.len() - 1] {
        fd = open_at(&fd, piece, true)?;
    }
    open_at(&fd, pieces[pieces.len() - 1], false)
}
fn inventory(
    root: &File,
    prefix: &str,
    out: &mut BTreeSet<String>,
    depth: usize,
) -> Result<(), WorkerError> {
    if depth > 128 {
        return Err(WorkerError::input(
            "asset directory nesting exceeds supported depth",
        ));
    }
    // /proc resolves our already-owned descriptor, not a bundle-supplied pathname.
    for entry in std::fs::read_dir(format!("/proc/self/fd/{}", root.as_raw_fd()))? {
        let entry = entry?;
        let name = entry
            .file_name()
            .into_string()
            .map_err(|_| WorkerError::input("non UTF-8 asset path"))?;
        safe_path(&name)?;
        let relative = format!("{prefix}{name}");
        if entry.file_type()?.is_dir() {
            inventory(
                &open_at(root, &name, true)?,
                &(relative + "/"),
                out,
                depth + 1,
            )?;
        } else {
            let _ = open_at(root, &name, false)?;
            out.insert(relative);
        }
    }
    Ok(())
}
fn value(
    contents: &BTreeMap<String, Vec<u8>>,
    refs: &BTreeMap<String, Option<String>>,
    name: &str,
) -> Result<Value, WorkerError> {
    let path = refs
        .get(name)
        .and_then(Option::as_ref)
        .ok_or_else(|| WorkerError::input("missing prepared reference"))?;
    strict_json::parse(&contents[path])
}
fn time(v: &Value) -> Result<PhysicalTime, WorkerError> {
    Ok(PhysicalTime::from_wire(serde_json::from_value(v.clone())?)?)
}
fn fields(v: &Value, expected: &[&str]) -> Result<(), WorkerError> {
    if v.as_object()
        .map(|o| o.keys().map(String::as_str).collect::<BTreeSet<_>>())
        != Some(expected.iter().copied().collect())
    {
        return Err(WorkerError::input("unexpected prepared payload fields"));
    }
    Ok(())
}
impl PreparedBundle {
    pub fn read(path: &Path) -> Result<Self, WorkerError> {
        let (root, leaf) = root(path)?;
        let file = open_at(&root, &leaf, false)?;
        if file.metadata()?.len() > MAX_DESCRIPTOR {
            return Err(WorkerError::input("descriptor exceeds 16 MiB"));
        }
        let mut bytes = Vec::new();
        file.take(MAX_DESCRIPTOR + 1).read_to_end(&mut bytes)?;
        if bytes.len() as u64 > MAX_DESCRIPTOR {
            return Err(WorkerError::input("descriptor exceeds 16 MiB"));
        }
        let descriptor_value = strict_json::parse(&bytes)?;
        let asset_values = descriptor_value["assets"]
            .as_object()
            .ok_or_else(|| WorkerError::input("expected asset map"))?;
        for a in asset_values.values() {
            fields(
                a,
                &["sha256", "size", "role", "logical_path", "resolved_path"],
            )?;
        }
        let d: Descriptor = serde_json::from_value(descriptor_value)?;
        if d.schema_version != "1.0" || d.kind != "amsforge-prepared-mixed" {
            return Err(WorkerError::input("unsupported descriptor schema"));
        }
        text(&d.nonce)?;
        let expected_refs: BTreeSet<_> = REFERENCES.iter().map(|s| s.to_string()).collect();
        if d.prepared.keys().cloned().collect::<BTreeSet<_>>() != expected_refs {
            return Err(WorkerError::input("unexpected prepared references"));
        }
        let mut roles = BTreeMap::<&str, usize>::new();
        for (name, a) in &d.assets {
            safe_path(name)?;
            if a.sha256.len() != 64
                || !a
                    .sha256
                    .bytes()
                    .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
            {
                return Err(WorkerError::input("invalid SHA256"));
            }
            if ![
                "source",
                "project",
                "bridges",
                "deck",
                "policy",
                "solver",
                "probe-plan",
                "recording-policy",
                "prepared",
            ]
            .contains(&a.role.as_str())
            {
                return Err(WorkerError::input("unknown asset role"));
            }
            *roles.entry(&a.role).or_default() += 1;
            match (&a.logical_path, &a.resolved_path, a.role.as_str()) {
                (None, None, "prepared") => (),
                (None, None, r) if r != "source" && r != "project" => (),
                (Some(l), Some(r), role) if role != "prepared" && r.starts_with('/') => {
                    text(l)?;
                    text(r)?;
                }
                _ => return Err(WorkerError::input("invalid captured path identity")),
            }
        }
        let count = |role| roles.get(role).copied().unwrap_or(0);
        if count("source") == 0
            || ["project", "bridges", "deck"]
                .iter()
                .any(|r| count(*r) != 1)
            || ["policy", "solver", "probe-plan", "recording-policy"]
                .iter()
                .any(|r| count(*r) > 1)
            || count("probe-plan") != count("recording-policy")
            || d.prepared["recording"].is_some() != (count("probe-plan") == 1)
        {
            return Err(WorkerError::input("missing or ambiguous captured input"));
        }
        for (key, r) in &d.prepared {
            if key == "recording" && r.is_none() {
                continue;
            }
            let name = r
                .as_ref()
                .ok_or_else(|| WorkerError::input("missing reference"))?;
            safe_path(name)?;
            if d.assets.get(name).map(|a| a.role.as_str()) != Some("prepared") {
                return Err(WorkerError::input("invalid reference role"));
            }
        }
        let mut actual = BTreeSet::new();
        inventory(&root, "", &mut actual, 0)?;
        let mut expected: BTreeSet<_> = d.assets.keys().cloned().collect();
        expected.insert(leaf);
        if actual != expected {
            return Err(WorkerError::input("asset inventory mismatch"));
        }
        let mut contents = BTreeMap::new();
        for (name, a) in &d.assets {
            let mut file = asset_file(&root, name)?;
            if file.metadata()?.len() != a.size {
                return Err(WorkerError::input("asset size mismatch"));
            }
            let mut bytes = Vec::new();
            let mut hash = Sha256::new();
            let mut chunk = [0u8; 65536];
            loop {
                let n = file.read(&mut chunk)?;
                if n == 0 {
                    break;
                }
                if (bytes.len() as u64).saturating_add(n as u64) > a.size {
                    return Err(WorkerError::input("asset grew during read"));
                }
                hash.update(&chunk[..n]);
                bytes.extend_from_slice(&chunk[..n]);
            }
            if bytes.len() as u64 != a.size || format!("{:x}", hash.finalize()) != a.sha256 {
                return Err(WorkerError::input("asset digest mismatch"));
            }
            contents.insert(name.clone(), bytes);
        }
        let payload = |name| value(&contents, &d.prepared, name);
        let runtime: RuntimePolicy = serde_json::from_value(payload("runtime")?)?;
        runtime.validate()?;
        let backend_value = payload("backend")?;
        fields(
            &backend_value,
            &[
                "a2d",
                "d2a",
                "sampled_real",
                "cross",
                "max_step_seconds",
                "wall_timeout_seconds",
                "library_path",
                "capacitor_state_nodes",
                "model_output_nodes",
                "model_input_nodes",
                "solver_precision",
            ],
        )?;
        let backend: BackendPolicy = serde_json::from_value(backend_value)?;
        backend.validate()?;
        let spans: Vec<SourceSpan> = serde_json::from_value(payload("source_spans")?)?;
        let source_paths: BTreeSet<_> = d
            .assets
            .values()
            .filter(|a| a.role == "source")
            .filter_map(|a| a.resolved_path.as_ref())
            .collect();
        for s in &spans {
            s.validate()?;
            if !source_paths.contains(&s.path) {
                return Err(WorkerError::input("span outside captured sources"));
            }
        }
        let envelope = payload("physical_program")?;
        fields(
            &envelope,
            &["schema_version", "status", "program", "diagnostics"],
        )?;
        if envelope["schema_version"] != "1.0"
            || envelope["status"] != "supported"
            || envelope["diagnostics"] != serde_json::json!([])
        {
            return Err(WorkerError::new(
                "unsupported",
                "native physical program is not supported",
            ));
        }
        let program = envelope
            .get("program")
            .filter(|p| p.is_object())
            .ok_or_else(|| WorkerError::input("missing physical program"))?;
        if program["spans"].as_u64() != Some(spans.len() as u64) {
            return Err(WorkerError::input("source span count mismatch"));
        }
        let physical = &program["physical"];
        if time(&physical["period"])? != runtime.tick_period_seconds
            || time(&physical["horizon"])? != runtime.until_seconds
            || time(&physical["tolerance"])? != runtime.event_time_tolerance_seconds
            || physical["limit"].as_str()
                != Some(runtime.max_events_per_time.to_str_radix(16).as_str())
        {
            return Err(WorkerError::input("physical policy mismatch"));
        }
        let program = serde_json::to_vec(program)?;
        let _validated_session = create_session(&program, None).map_err(|e| {
            let span = if e.has_source_span {
                spans.get(e.span_index).cloned()
            } else {
                None
            };
            let mut error = WorkerError::from(e);
            error.span = span;
            error
        })?;
        // Raw IR is opaque here: ignoring decimal expression fields avoids narrowing them.
        #[derive(Deserialize)]
        struct Header {
            name: String,
            schema_version: String,
        }
        let mut headers = Vec::new();
        for key in ["module_ir", "event_ir"] {
            let opaque = &contents[d.prepared[key].as_ref().unwrap()];
            strict_json::validate_opaque(opaque)?;
            let header: Header = serde_json::from_slice(opaque)?;
            if !["1.7", "1.8", "1.10", "1.11", "1.12"].contains(&header.schema_version.as_str()) {
                return Err(WorkerError::input("unsupported IR schema"));
            }
            headers.push(header.name);
        }
        if headers[0] != headers[1] || envelope["program"]["name"] != headers[0] {
            return Err(WorkerError::input("prepared module identity mismatch"));
        }
        let resolved = payload("resolved_bridges")?;
        for name in ["tick_period_seconds", "event_time_tolerance_seconds"] {
            if time(&resolved[name])? != time(&payload("runtime")?[name])? {
                return Err(WorkerError::input("resolved policy mismatch"));
            }
        }
        for name in [
            "max_events_per_time",
            "max_same_time_iterations",
            "settle_d2a_before_a2d",
        ] {
            if resolved[name] != payload("runtime")?[name] {
                return Err(WorkerError::input("resolved runtime mismatch"));
            }
        }
        crate::bundle_validation::bindings(
            &contents[d.prepared["module_ir"].as_ref().unwrap()],
            &contents[d.prepared["event_ir"].as_ref().unwrap()],
            &runtime,
            &backend,
            &envelope["program"],
            &spans,
            &resolved,
        )?;
        if d.prepared["recording"].is_some() {
            fields(
                &payload("recording")?,
                &[
                    "plan",
                    "policy",
                    "signals",
                    "event_bindings",
                    "bridge_bindings",
                    "analog_bindings",
                    "fingerprint",
                ],
            )?;
        }
        let observations = payload("observations")?;
        fields(
            &observations,
            &[
                "cdr_observations",
                "cdr_ui_seconds",
                "cdr_control_symbol",
                "cdr_control_node",
                "observation_times",
                "requested_observation_policy",
                "source_config_path",
                "source_stop_seconds",
                "source_inputs",
                "cdr_inputs",
            ],
        )?;
        let mut required = BTreeSet::from(["mixed-v1".to_string()]);
        for (active, name) in [
            (!runtime.sampled_real.is_empty(), "sampled-real-v1"),
            (!runtime.cross.is_empty(), "source-cross-v1"),
            (d.prepared["recording"].is_some(), "recording-v1"),
            (count("solver") > 0, "solver-v1"),
            (
                observations["cdr_observations"]
                    .as_bool()
                    .ok_or_else(|| WorkerError::input("expected CDR boolean"))?,
                "cdr-v1",
            ),
        ] {
            if active {
                required.insert(name.into());
            }
        }
        let requirements = runtime.required_capabilities.clone();
        if requirements
            .iter()
            .any(|s| !CAPABILITIES.contains(&s.as_str()))
            || requirements.iter().collect::<BTreeSet<_>>().len() != requirements.len()
            || requirements.iter().cloned().collect::<BTreeSet<_>>() != required
        {
            return Err(WorkerError::input(
                "unsupported or inconsistent capabilities",
            ));
        }
        let artifacts = payload("artifacts")?;
        let artifacts = artifacts
            .as_object()
            .ok_or_else(|| WorkerError::input("expected artifact map"))?;
        let static_names = [
            "model.ir.json",
            "model.va",
            "model.cir",
            "origin-map.json",
            "bridges.json",
        ];
        if static_names.iter().any(|s| !artifacts.contains_key(*s)) {
            return Err(WorkerError::input("missing static artifact"));
        }
        for (name, path) in artifacts {
            safe_path(name)?;
            if !static_names.contains(&name.as_str()) && !name.starts_with("inputs/") {
                return Err(WorkerError::input("runtime artifact injection"));
            }
            if path
                .as_str()
                .and_then(|p| d.assets.get(p))
                .map(|a| a.role.as_str())
                != Some("prepared")
            {
                return Err(WorkerError::input("invalid artifact reference"));
            }
        }
        let seed = payload("manifest_seed")?;
        fields(&seed, &["manifest", "job"])?;
        fields(
            &seed["job"],
            &[
                "top",
                "manifest_path",
                "output",
                "sources",
                "measurement_request",
            ],
        )?;
        if !seed["manifest"].is_object() || seed["job"]["top"] != headers[0] {
            return Err(WorkerError::input("invalid manifest seed"));
        }
        crate::bundle_validation::seed(&seed, &d.assets, &contents, &headers[0])?;
        Ok(Self {
            descriptor_sha256: format!("{:x}", Sha256::digest(&bytes)),
            nonce: d.nonce,
            runtime,
            backend,
            requirements,
            spans,
            assets: d.assets,
            contents,
            references: d.prepared,
            program,
        })
    }
}

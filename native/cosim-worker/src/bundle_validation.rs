// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Cross-payload checks do not repeat source parsing or physical instruction lowering.
use crate::{
    bundle::Asset,
    error::WorkerError,
    policy::{BackendPolicy, RuntimePolicy, Scalar, SourceSpan},
    strict_json,
};
use serde::Deserialize;
use serde_json::{value::RawValue, Value};
use std::collections::{BTreeMap, BTreeSet};
#[derive(Deserialize)]
struct Bridge {
    id: String,
    direction: String,
    symbol: String,
    channel: String,
    value_map: Vec<(Box<RawValue>, Box<RawValue>)>,
}
#[derive(Deserialize)]
struct Declaration {
    id: String,
    name: String,
    kind: String,
    value_type: String,
    span: SourceSpan,
}
#[derive(Deserialize)]
struct Projection {
    name: String,
    span: SourceSpan,
    bridges: Vec<Bridge>,
    declarations: Vec<Declaration>,
    #[serde(default)]
    cross_events: Vec<Value>,
}
fn scalar(raw: &RawValue) -> Result<Scalar, WorkerError> {
    let text = raw.get();
    if text.starts_with('{') {
        return Ok(serde_json::from_str(text)?);
    }
    if text.contains(['.', 'e', 'E']) {
        let v: f64 = serde_json::from_str(text)?;
        if !v.is_finite() {
            return Err(WorkerError::input("invalid IR real"));
        }
        Ok(Scalar::Real(v))
    } else {
        num_bigint::BigInt::parse_bytes(text.as_bytes(), 10)
            .map(Scalar::Integer)
            .ok_or_else(|| WorkerError::input("invalid IR integer"))
    }
}
pub fn bindings(
    module: &[u8],
    event: &[u8],
    runtime: &RuntimePolicy,
    backend: &BackendPolicy,
    program: &Value,
    spans: &[SourceSpan],
    resolved: &Value,
) -> Result<(), WorkerError> {
    let module: Projection = serde_json::from_slice(module)?;
    let event: Projection = serde_json::from_slice(event)?;
    module.span.validate()?;
    if module.span != event.span
        || module.name != event.name
        || resolved["module"] != module.name
        || !event.bridges.is_empty()
    {
        return Err(WorkerError::input("module/event identity mismatch"));
    }
    let decls = program["declarations"]
        .as_array()
        .ok_or_else(|| WorkerError::input("missing declaration table"))?;
    if decls.len() != event.declarations.len() {
        return Err(WorkerError::input("declaration inventory mismatch"));
    }
    for (p, e) in decls.iter().zip(&event.declarations) {
        let span = p["span"].as_u64().and_then(|n| spans.get(n as usize));
        if p["id"] != e.id
            || p["name"] != e.name
            || p["kind"] != e.kind
            || p["value_type"] != e.value_type
            || span != Some(&e.span)
        {
            return Err(WorkerError::input("prepared event declaration mismatch"));
        }
    }
    let choose = |direction| {
        module
            .bridges
            .iter()
            .filter(move |b| b.direction == direction)
            .collect::<Vec<_>>()
    };
    for (bindings, bridges) in [
        (&runtime.a2d, choose("a2d")),
        (&runtime.sampled_real, choose("sampled_real")),
    ] {
        if bindings.len() != bridges.len() {
            return Err(WorkerError::input("input binding inventory mismatch"));
        }
        for (b, p) in bindings.iter().zip(bridges) {
            if b.id != p.id
                || b.target != p.symbol
                || b.channel != p.channel
                || b.span != module.span
            {
                return Err(WorkerError::input("input binding differs from IR"));
            }
        }
    }
    let outputs = choose("d2a");
    if outputs.len() != runtime.d2a.len() {
        return Err(WorkerError::input("output binding inventory mismatch"));
    }
    for (b, p) in runtime.d2a.iter().zip(outputs) {
        let map: Result<Vec<_>, WorkerError> = p
            .value_map
            .iter()
            .map(|(a, b)| Ok((scalar(a)?, scalar(b)?)))
            .collect();
        if b.id != p.id
            || b.source != p.symbol
            || b.channel != p.channel
            || b.span != module.span
            || b.value_map != map?
        {
            return Err(WorkerError::input("output binding differs from IR"));
        }
    }
    let external: Vec<_> = runtime
        .a2d
        .iter()
        .chain(&runtime.sampled_real)
        .map(|b| b.target.as_str())
        .collect();
    if program["physical"]["external_symbols"] != serde_json::json!(external) {
        return Err(WorkerError::input("external symbol inventory mismatch"));
    }
    if runtime
        .a2d
        .iter()
        .map(|b| b.id.as_str())
        .collect::<Vec<_>>()
        != backend
            .a2d
            .iter()
            .map(|b| b.bridge_id.as_str())
            .collect::<Vec<_>>()
        || runtime
            .d2a
            .iter()
            .map(|b| b.channel.as_str())
            .collect::<Vec<_>>()
            != backend
                .d2a
                .iter()
                .map(|b| b.channel.as_str())
                .collect::<Vec<_>>()
        || runtime
            .sampled_real
            .iter()
            .map(|b| b.channel.as_str())
            .collect::<Vec<_>>()
            != backend
                .sampled_real
                .iter()
                .map(|b| b.channel.as_str())
                .collect::<Vec<_>>()
    {
        return Err(WorkerError::input("backend binding inventory mismatch"));
    }
    if runtime.cross.len() != module.cross_events.len()
        || runtime.cross.len() != backend.cross.len()
    {
        return Err(WorkerError::input("cross binding inventory mismatch"));
    }
    for ((b, c), ir) in runtime
        .cross
        .iter()
        .zip(&backend.cross)
        .zip(&module.cross_events)
    {
        if b.id != c.monitor_id
            || b.body_id != c.body_id
            || b.direction != c.direction
            || b.span != c.span
            || ir["id"] != b.id
            || ir["body_id"] != b.body_id
        {
            return Err(WorkerError::input("cross binding differs from IR"));
        }
    }
    if !runtime.cross.is_empty()
        && (!runtime.event_time_tolerance_seconds.is_zero() || runtime.settle_d2a_before_a2d)
    {
        return Err(WorkerError::input(
            "source cross requires arrival-first zero grouping",
        ));
    }
    Ok(())
}
pub fn seed(
    seed: &Value,
    assets: &BTreeMap<String, Asset>,
    contents: &BTreeMap<String, Vec<u8>>,
    top: &str,
) -> Result<(), WorkerError> {
    let manifest = seed["manifest"]
        .as_object()
        .ok_or_else(|| WorkerError::input("invalid static manifest seed"))?;
    let required = [
        "schema_version",
        "status",
        "testbench_sha256",
        "amsforge_version",
        "openvaf",
        "ngspice",
        "project_revision",
        "runtime_profile",
        "base_image",
        "image_digest",
        "ir_schema_version",
        "project_path",
        "project_sha256",
        "sources",
        "bridges_sha256",
        "numerical_policy_sha256",
        "origins",
    ];
    let optional = [
        "analog_integral_strategy",
        "generated_integrals",
        "source_cross_input_evidence",
        "cdr_input_evidence",
    ];
    if required.iter().any(|key| !manifest.contains_key(*key))
        || manifest
            .keys()
            .any(|key| !required.contains(&key.as_str()) && !optional.contains(&key.as_str()))
        || manifest["schema_version"] != "1.0"
        || manifest["status"] != "completed"
        || manifest["openvaf"] != "not run"
        || manifest["ngspice"] != "not run"
    {
        return Err(WorkerError::input(
            "manifest seed must contain static provenance only",
        ));
    }
    let project = assets.iter().find(|(_, a)| a.role == "project").unwrap();
    let captured = strict_json::parse(&contents[project.0])?;
    if captured["top"] != top
        || seed["job"]["manifest_path"].as_str() != project.1.resolved_path.as_deref()
    {
        return Err(WorkerError::input("project seed identity mismatch"));
    }
    let output = seed["job"]["output"]
        .as_str()
        .ok_or_else(|| WorkerError::input("missing output identity"))?;
    if !output.starts_with('/') || output.split('/').any(|s| s == "..") || output.contains('\0') {
        return Err(WorkerError::input("invalid output identity"));
    }
    let paths = seed["job"]["sources"]
        .as_array()
        .ok_or_else(|| WorkerError::input("missing source references"))?;
    let names = captured["sources"]
        .as_array()
        .ok_or_else(|| WorkerError::input("missing captured sources"))?;
    if paths.len() != names.len()
        || paths.len() != assets.values().filter(|a| a.role == "source").count()
    {
        return Err(WorkerError::input("source inventory mismatch"));
    }
    let mut unique = BTreeSet::new();
    let parent = std::path::Path::new(project.1.resolved_path.as_ref().unwrap())
        .parent()
        .unwrap();
    for (path, name) in paths.iter().zip(names) {
        let a = path
            .as_str()
            .and_then(|p| assets.get(p))
            .filter(|a| a.role == "source")
            .ok_or_else(|| WorkerError::input("invalid source reference"))?;
        let resolved = a.resolved_path.as_ref().unwrap();
        if name.as_str() != a.logical_path.as_deref()
            || !unique.insert(resolved)
            || !std::path::Path::new(resolved).starts_with(parent)
            || resolved.split('/').any(|s| s == "..")
        {
            return Err(WorkerError::input("source identity mismatch"));
        }
    }
    Ok(())
}

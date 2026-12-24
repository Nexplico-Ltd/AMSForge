// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Bind scientific evidence to actual native readbacks and verified library bytes.
use super::recording::json::{integer, obj, text, Json as J};
use crate::{
    bundle::PreparedBundle,
    error::WorkerError,
    ngspice::adapter::NativeNgspice,
    worker::{asset, from_value, reference, set, time, write},
};
use amsforge_rust_runtime::physical_time::PhysicalTime;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{collections::BTreeMap, path::Path};

pub(crate) fn assemble(
    bundle: &PreparedBundle,
    adapter: &NativeNgspice,
    observations: &Value,
    directory: &Path,
    manifest: &mut J,
    hashes: &mut BTreeMap<String, String>,
) -> Result<(), WorkerError> {
    if let Some(precision) = &bundle.backend.solver_precision {
        let readback = adapter
            .solver_readback_bytes()
            .ok_or_else(|| WorkerError::new("integrity", "missing actual solver readback"))?;
        let artifacts = [
            ("inputs/solver-profile.json", asset(bundle, "solver")?),
            ("ngspice-runtime.cir", adapter.runtime_deck_bytes()),
            ("ngspice-solver-options.txt", readback),
        ];
        let mut identities = BTreeMap::new();
        for (name, bytes) in artifacts {
            // Shared preparation may already have captured the same profile.
            if hashes.get(name).is_some() {
                if hashes[name] != format!("{:x}", Sha256::digest(bytes)) {
                    return Err(WorkerError::input("solver capture differs from runtime"));
                }
            } else {
                write(directory, name, bytes, hashes)?;
            }
            identities.insert(name, format!("{:x}", Sha256::digest(bytes)));
        }
        let options = json!({"reltol":precision.reltol.finite_f64()?, "abstol":precision.abstol.finite_f64()?, "vntol":precision.vntol.finite_f64()?});
        // NativeNgspice validated the exact native option response at initialization.
        set(
            manifest,
            "ngspice_solver",
            from_value(&json!({"schema_version":"1.0", "mode":"explicit",
            "requested_options":options, "observed_options":options,
            "readback_method":"current-options-after-time-zero-v1", "artifacts":identities}))?,
        )?;
    }
    let verified = adapter.capability();
    let outputs = bundle.backend.a2d.iter().filter(|c| c.observation == "model_output").map(|c| {
        Ok(json!({"bridge_id":c.bridge_id,"node":c.node,"threshold_volts":c.threshold_volts.finite_f64()?,
            "hysteresis_volts":c.hysteresis_volts.finite_f64()?,"edge_direction":c.edge_direction}))
    }).collect::<Result<Vec<_>, WorkerError>>()?;
    if !outputs.is_empty() {
        set(
            manifest,
            "ngspice_crossing_refinement",
            from_value(&json!({"schema_version":"1.0",
            "strategy":"native-bisection-before-accept-v1", "resolution_seconds":{"numerator":1,"denominator":10000000000000000u64},
            "endpoints":outputs, "capability":verified.evidence["crossing"]}))?,
        )?;
    }
    if bundle.runtime.cross.is_empty() {
        return Ok(());
    }
    let module = J::parse(reference(bundle, "module_ir")?)?;
    let descriptors = module.get("cross_events")?.array()?;
    let mut inventory = Vec::new();
    for (source, setting) in descriptors.iter().zip(&bundle.backend.cross) {
        inventory.push(obj([
            ("monitor_id", text(&setting.monitor_id)),
            ("body_id", text(&setting.body_id)),
            ("source_origin", source.get("origin_id")?.clone()),
            (
                "source_span",
                obj([
                    ("file", text(&setting.span.path)),
                    ("start_offset", integer(setting.span.start.offset)),
                    ("end_offset", integer(setting.span.end.offset)),
                    ("start_line", integer(setting.span.start.line)),
                    ("start_column", integer(setting.span.start.column)),
                    ("end_line", integer(setting.span.end.line)),
                    ("end_column", integer(setting.span.end.column)),
                ]),
            ),
            ("source_symbol", source.get("node")?.get("symbol")?.clone()),
            ("source_aliases", source.get("source_aliases")?.clone()),
            ("node", text(&setting.node)),
            ("threshold", J::Real(setting.threshold.finite_f64()?)),
            (
                "direction",
                integer(crate::cross::direction(&setting.direction)?),
            ),
        ]));
    }
    let capability = &verified.evidence["source_cross"];
    write(
        directory,
        "source-cross-capability.json",
        &verified.sidecars["source_cross"],
        hashes,
    )?;
    if !hashes.contains_key("ngspice-runtime.cir") {
        write(
            directory,
            "ngspice-runtime.cir",
            adapter.runtime_deck_bytes(),
            hashes,
        )?;
    }
    let states = module
        .get("cross_states")?
        .array()?
        .iter()
        .map(|state| {
            Ok(obj([
                ("symbol", state.get("symbol")?.clone()),
                ("owner_body_id", state.get("owner_body_id")?.clone()),
                ("value", state.get("initial_value")?.clone()),
            ]))
        })
        .collect::<Result<Vec<_>, WorkerError>>()?;
    let baseline =
        obj([
            ("schema_version", text("1.0")),
            ("time", time(&PhysicalTime::zero())),
            (
                "monitors",
                from_value(adapter.source_cross_baseline().ok_or_else(|| {
                    WorkerError::new("integrity", "missing native source baseline")
                })?)?,
            ),
            ("states", J::Array(states)),
        ]);
    let mut bytes = baseline.bytes()?;
    bytes.push(b'\n');
    write(directory, "source-cross-baseline.json", &bytes, hashes)?;
    set(
        manifest,
        "source_cross_config_path",
        from_value(&observations["source_config_path"])?,
    )?;
    set(
        manifest,
        "source_cross_events",
        obj([
            ("schema_version", text("1.0")),
            ("inventory", J::Array(inventory)),
            ("capability", from_value(capability)?),
            (
                "resolution_seconds",
                obj([
                    ("numerator", integer(1)),
                    ("denominator", integer(10000000000000000u64)),
                ]),
            ),
            (
                "baseline",
                obj([
                    ("file", text("source-cross-baseline.json")),
                    ("sha256", text(&hashes["source-cross-baseline.json"])),
                ]),
            ),
        ]),
    )?;
    Ok(())
}

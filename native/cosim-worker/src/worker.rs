// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Native execution over owned prepared bytes; publication remains with the parent.
use crate::output::finalize::{finish, RuntimeEvidence};
use crate::output::recording::json::{integer, obj, text, Json as J};
use crate::{
    bundle::PreparedBundle,
    compiler,
    contracts::{BindingSet, VoltageProbe},
    boundary,
    coordinator::Coordinator,
    error::WorkerError,
    identity,
    ngspice::adapter::{BackendConfig, NativeNgspice},
    output::{recording::RecordingSpec, OutputHandle, OutputSpec, WorkerOutputs},
    supervision,
};
use amsforge_rust_runtime::physical_program::create_session;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    fs::{self, OpenOptions},
    io::{Read, Write},
    os::fd::RawFd,
    path::{Path, PathBuf},
    time::{Duration, Instant},
};

pub struct WorkerPaths {
    pub result: PathBuf,
    pub record: PathBuf,
}
fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}
fn file_digest(path: &Path) -> Result<String, WorkerError> {
    let mut hash = Sha256::new();
    let mut file = fs::File::open(path)?;
    let mut buf = [0u8; 65536];
    loop {
        let n = file.read(&mut buf)?;
        if n == 0 {
            break;
        }
        hash.update(&buf[..n]);
    }
    Ok(format!("{:x}", hash.finalize()))
}
/// Hash a file on a separate thread so independent work (the OpenVAF compile) can proceed.
fn spawn_digest(path: PathBuf) -> std::thread::JoinHandle<Result<String, WorkerError>> {
    std::thread::spawn(move || file_digest(&path))
}
/// Wait for a digest thread; a panic in it is an integrity failure, not a worker crash.
fn join_digest(
    handle: std::thread::JoinHandle<Result<String, WorkerError>>,
) -> Result<String, WorkerError> {
    handle
        .join()
        .map_err(|_| WorkerError::new("integrity", "executable digest thread panicked"))?
}
pub(crate) fn reference<'a>(
    bundle: &'a PreparedBundle,
    name: &str,
) -> Result<&'a [u8], WorkerError> {
    bundle
        .references
        .get(name)
        .and_then(|p| p.as_ref())
        .and_then(|p| bundle.contents.get(p))
        .map(Vec::as_slice)
        .ok_or_else(|| WorkerError::input(format!("missing prepared {name}")))
}
pub(crate) fn asset<'a>(bundle: &'a PreparedBundle, role: &str) -> Result<&'a [u8], WorkerError> {
    let name = bundle
        .assets
        .iter()
        .find(|(_, a)| a.role == role)
        .map(|(p, _)| p)
        .ok_or_else(|| WorkerError::input(format!("missing {role} asset")))?;
    Ok(&bundle.contents[name])
}
pub(crate) fn write(
    result: &Path,
    name: &str,
    bytes: &[u8],
    hashes: &mut BTreeMap<String, String>,
) -> Result<(), WorkerError> {
    crate::bundle::safe_path(name)?;
    let path = result.join(name);
    fs::create_dir_all(path.parent().unwrap())?;
    let mut file = OpenOptions::new().write(true).create_new(true).open(path)?;
    file.write_all(bytes)?;
    file.sync_all()?;
    hashes.insert(name.into(), digest(bytes));
    Ok(())
}
pub(crate) fn from_value(v: &Value) -> Result<J, WorkerError> {
    J::parse(&serde_json::to_vec(v)?)
}
pub(crate) fn set(manifest: &mut J, name: &str, value: J) -> Result<(), WorkerError> {
    let J::Object(fields) = manifest else {
        return Err(WorkerError::input("invalid manifest"));
    };
    fields.insert(name.into(), value);
    Ok(())
}
pub(crate) fn time(t: &amsforge_rust_runtime::physical_time::PhysicalTime) -> J {
    obj([
        ("numerator", integer(t.numerator().clone())),
        ("denominator", integer(t.denominator().clone())),
    ])
}
fn input_hashes(bundle: &PreparedBundle) -> Value {
    let mut inputs =
        json!({"project":null,"config":null,"deck":null,"policy":null,"solver":null,"sources":{}});
    for a in bundle.assets.values() {
        let role = match a.role.as_str() {
            "bridges" => "config",
            role => role,
        };
        if role == "source" {
            inputs["sources"][a.resolved_path.as_ref().unwrap()] = json!(a.sha256);
        } else if [
            "project",
            "config",
            "deck",
            "policy",
            "solver",
            "probe-plan",
            "recording-policy",
        ]
        .contains(&role)
        {
            inputs[role] = json!(a.sha256);
        }
    }
    inputs
}

pub fn run(
    bundle: PreparedBundle,
    paths: WorkerPaths,
    supervisor_fd: RawFd,
) -> Result<(), WorkerError> {
    supervision::check(supervisor_fd)?;
    let timing_path = boundary::report_path_from_env()?;
    for path in [&paths.result, &paths.record] {
        if fs::symlink_metadata(path).is_ok() {
            return Err(WorkerError::new(
                "invocation",
                "worker private output must be new",
            ));
        }
    }
    let seed = J::parse(reference(&bundle, "manifest_seed")?)?;
    let observations: Value = serde_json::from_slice(reference(&bundle, "observations")?)?;
    let cdr_ui = if observations["cdr_observations"] == true {
        let ui = amsforge_rust_runtime::physical_time::PhysicalTime::new(
            1u32.into(),
            1000000000u32.into(),
        )?;
        let grid = &observations["observation_times"];
        let wire = |value: &Value| -> Result<_, WorkerError> {
            amsforge_rust_runtime::physical_time::PhysicalTime::from_wire(serde_json::from_value(
                value.clone(),
            )?)
            .map_err(Into::into)
        };
        if seed.get("job")?.get("top")?.text()? != "cdr_top"
            || bundle.runtime.until_seconds != ui.mul_ticks(&4096u32.into())
            || wire(&observations["cdr_ui_seconds"])? != ui
            || !grid.is_object()
            || grid.as_object().unwrap().len() != 3
            || !wire(&grid["start"])?.is_zero()
            || wire(&grid["step"])? != ui
            || wire(&grid["stop"])? != bundle.runtime.until_seconds
            || !bundle
                .backend
                .capacitor_state_nodes
                .iter()
                .any(|node| Some(node.as_str()) == observations["cdr_control_node"].as_str())
        {
            return Err(WorkerError::input(
                "invalid prepared CDR grid or control binding",
            ));
        }
        Some(ui)
    } else {
        None
    };
    let seconds = bundle.backend.wall_timeout_seconds.finite_f64()?;
    let budget = Duration::try_from_secs_f64(seconds)
        .map_err(|_| WorkerError::input("invalid worker budget"))?;
    let deadline = Instant::now()
        .checked_add(budget)
        .ok_or_else(|| WorkerError::input("worker deadline overflow"))?;
    fs::create_dir(&paths.result)?;
    let mut hashes = BTreeMap::new();
    let artifacts: BTreeMap<String, String> =
        serde_json::from_slice(reference(&bundle, "artifacts")?)?;
    for (name, path) in artifacts {
        write(&paths.result, &name, &bundle.contents[&path], &mut hashes)?;
    }
    write(
        &paths.result,
        "testbench.cir",
        asset(&bundle, "deck")?,
        &mut hashes,
    )?;
    // The executable digest only feeds the manifest; hash it while OpenVAF compiles. An error
    // resolving or reading the executable is still reported where the digest is used.
    let executable_digest = std::env::current_exe().map(spawn_digest);
    let compiler = compiler::compile_supervised(&paths.result, deadline, Some(supervisor_fd))?;
    hashes.insert("model.osdi".into(), compiler.model_sha256);
    hashes.insert("openvaf.stdout".into(), compiler.stdout_sha256);
    hashes.insert("openvaf.stderr".into(), compiler.stderr_sha256);
    supervision::check(supervisor_fd)?;
    let recording = bundle.references["recording"]
        .as_ref()
        .map(|p| {
            RecordingSpec::from_prepared(&bundle.contents[p], bundle.runtime.until_seconds.clone())
        })
        .transpose()?;
    let mut outputs = WorkerOutputs::create(
        &paths.result,
        OutputSpec {
            module: seed.get("job")?.get("top")?.text()?.into(),
            sampled_targets: bundle
                .runtime
                .sampled_real
                .iter()
                .map(|b| (b.id.clone(), b.target.clone()))
                .collect(),
            source_cross: !bundle.runtime.cross.is_empty(),
            control_voltage_key: cdr_ui.as_ref().map(|_| {
                crate::ngspice::callbacks::vector_name(
                    observations["cdr_control_node"].as_str().unwrap(),
                )
            }),
        },
    )?;
    if let Some(spec) = &recording {
        outputs.attach_recording(spec)?;
    }
    let outputs = OutputHandle::new(outputs);
    let bindings = BindingSet {
        a2d: bundle.runtime.a2d.clone(),
        d2a: bundle.runtime.d2a.clone(),
        sampled_real: bundle.runtime.sampled_real.clone(),
        cross: bundle.runtime.cross.clone(),
        settle_d2a_before_a2d: bundle.runtime.settle_d2a_before_a2d,
    };
    let mut backend = bundle.backend.clone();
    if backend.library_path.is_none() {
        backend.library_path = Some(
            std::env::var("AMSFORGE_NGSPICE_SHARED_LIBRARY")
                .unwrap_or_else(|_| "/opt/amsforge/tools/ngspice-storage/lib/libngspice.so".into()),
        );
    }
    let config = BackendConfig {
        policy: backend,
        bindings: bindings.clone(),
        deck: asset(&bundle, "deck")?.into(),
        model_path: Some(paths.result.join("model.osdi")),
        observation_nodes: bundle.backend.capacitor_state_nodes.clone(),
        probe_bindings: recording.as_ref().map_or_else(Vec::new, |r| {
            r.analog_bindings
                .iter()
                .map(|b| VoltageProbe {
                    key: b.key.clone(),
                    node: b.node.clone(),
                    proof: b.proof.clone(),
                })
                .collect()
        }),
    };
    let adapter = NativeNgspice::open(&config, Box::new(outputs.clone()))?;
    let session = create_session(&bundle.program, None)?;
    let mut coordinator = Coordinator::new(bundle.runtime.clone(), bindings, session, adapter)?
        .with_source_spans(bundle.spans.clone())?;
    let initial_state = coordinator.state();
    outputs.with(|o| o.record_initial(&initial_state))?;
    if let Some(ui) = &cdr_ui {
        coordinator
            .set_observation_times((0u32..=4096).map(|i| ui.mul_ticks(&i.into())).collect())?;
    }
    if let Some(r) = &recording {
        coordinator.set_requested(r.policy.iter_requested(&bundle.runtime.until_seconds)?)?;
    }
    if timing_path.is_some() {
        boundary::arm();
    }
    let summary = coordinator.run(&mut outputs.clone())?;
    if let Some(path) = &timing_path {
        let report = boundary::finish()
            .ok_or_else(|| WorkerError::new("invocation", "boundary recorder was not active"))?;
        boundary::write_report(path, &report)?;
    }
    supervision::check(supervisor_fd)?;
    if Instant::now() >= deadline {
        return Err(WorkerError::new(
            "deadline",
            "native worker deadline exceeded",
        ));
    }
    let adapter = &mut coordinator.adapter;
    let mut manifest = seed.get("manifest")?.clone();
    let verified = adapter.capability();
    for (key, value) in [
        (
            "ngspice_shared_library",
            text(
                verified
                    .path
                    .to_str()
                    .ok_or_else(|| WorkerError::input("non-UTF8 library path"))?,
            ),
        ),
        (
            "ngspice_shared_library_sha256",
            text(&verified.library_sha256),
        ),
        (
            "ngspice_storage_capability",
            from_value(&verified.evidence["storage"])?,
        ),
        (
            "ngspice_thread_policy",
            from_value(adapter.thread_policy_evidence())?,
        ),
        ("until_tick", integer(bundle.runtime.until_tick.clone())),
        ("until_seconds", time(&bundle.runtime.until_seconds)),
        (
            "tick_period_seconds",
            time(&bundle.runtime.tick_period_seconds),
        ),
        (
            "event_time_tolerance_seconds",
            time(&bundle.runtime.event_time_tolerance_seconds),
        ),
        ("max_step_seconds", time(&bundle.backend.max_step_seconds)),
        ("wall_timeout_seconds", J::Real(seconds)),
        (
            "max_same_time_iterations",
            integer(bundle.runtime.max_same_time_iterations.clone()),
        ),
        (
            "max_events_per_time",
            integer(bundle.runtime.max_events_per_time.clone()),
        ),
        (
            "bridge_schema_version",
            J::parse(&bundle.contents[&bundle.references["resolved_bridges"].clone().unwrap()])?
                .get("schema_version")?
                .clone(),
        ),
        (
            "openmp_num_threads",
            text(
                &std::env::var("OMP_NUM_THREADS")
                    .unwrap_or_else(|_| "not configured: runtime default".into()),
            ),
        ),
        (
            "capacitor_state_nodes",
            J::Array(
                bundle
                    .backend
                    .capacitor_state_nodes
                    .iter()
                    .map(|s| text(s))
                    .collect(),
            ),
        ),
    ] {
        set(&mut manifest, key, value)?;
    }
    if let Some(e) = verified.evidence.get("discontinuity") {
        set(
            &mut manifest,
            "ngspice_discontinuity_capability",
            from_value(e)?,
        )?;
    }
    crate::output::evidence::assemble(
        &bundle,
        adapter,
        &observations,
        &paths.result,
        &mut manifest,
        &mut hashes,
    )?;
    let executable = join_digest(executable_digest?)?;
    let mut build = identity::read();
    build["linked_zlib"] = serde_json::to_value(crate::output::recording::compression_identity()?)?;
    let verified = adapter.capability();
    build["linked_ngspice"] = json!({"library_path":verified.path,
        "library_sha256":verified.library_sha256,"capabilities":verified.evidence});
    let mut build_bytes = serde_json::to_vec(&build)?;
    build_bytes.push(b'\n');
    write(
        &paths.result,
        "native-build-identity.json",
        &build_bytes,
        &mut hashes,
    )?;
    set(
        &mut manifest,
        "event_engine",
        from_value(
            &json!({"schema_version":"2.0", "engine":"rust", "implementation":"native-worker",
        "distribution_version":build["distribution_version"],"worker_sha256":executable,"core_source_sha256":build["core_source_sha256"]}),
        )?,
    )?;
    set(
        &mut manifest,
        "cosim_backend",
        from_value(
            &json!({"schema_version":"1.0","kind":"rust-native", "prepared_bundle_sha256":bundle.descriptor_sha256,
        "build_identity_sha256":digest(&build_bytes)}),
        )?,
    )?;
    for tool in ["openvaf", "ngspice"] {
        let version = compiler::version_probe(&paths.result, tool, deadline, supervisor_fd)?;
        set(&mut manifest, tool, text(&version))?;
    }
    adapter.close()?;
    if let Some(r) = &recording {
        let inputs = input_hashes(&bundle);
        let execution_identity = String::from_utf8(manifest.bytes()?)
            .map_err(|_| WorkerError::input("invalid manifest encoding"))?;
        outputs.with(|o| {
            o.recording_context(
                vec![
                    (
                        "project_sha256".into(),
                        inputs["project"].as_str().unwrap().into(),
                    ),
                    (
                        "probe_plan_sha256".into(),
                        inputs["probe-plan"].as_str().unwrap().into(),
                    ),
                    (
                        "recording_policy_sha256".into(),
                        inputs["recording-policy"].as_str().unwrap().into(),
                    ),
                    ("execution_identity".into(), execution_identity),
                ],
                Some(bundle.runtime.tick_period_seconds.clone()),
            )
        })?;
        let _ = r;
    }
    let summaries = outputs.finish(&summary)?;
    for (name, trace) in summaries {
        hashes.insert(name, trace.sha256);
    }
    // OutputHandle is sealed; summary access is read-only and cannot invoke observers again.
    if let Some(r) = recording {
        let metadata = fs::read(paths.result.join("probe-recording.json"))?;
        let stream_hash = file_digest(&paths.result.join("probe-observations.ndjson.gz"))?;
        let block = json!({"schema_version":"1.0","fingerprint":r.fingerprint,
            "probe_plan_sha256":input_hashes(&bundle)["probe-plan"],"recording_policy_sha256":input_hashes(&bundle)["recording-policy"],
            "artifacts":{"probe-recording.json":digest(&metadata),"probe-observations.ndjson.gz":stream_hash}});
        hashes.insert("probe-recording.json".into(), digest(&metadata));
        hashes.insert("probe-observations.ndjson.gz".into(), stream_hash);
        set(&mut manifest, "probe_recording", from_value(&block)?)?;
    }
    if let Some(ui) = &cdr_ui {
        let summaries = crate::output::cdr::render(
            &paths.result,
            &bundle.runtime.until_seconds,
            ui,
            &initial_state,
        )?;
        let mut artifacts = BTreeMap::new();
        for (name, summary) in summaries {
            artifacts.insert(name.clone(), text(&summary.sha256));
            hashes.insert(name, summary.sha256);
        }
        set(&mut manifest, "cdr_observations", J::Object(artifacts))?;
        set(&mut manifest, "cdr_observation_ui_seconds", time(ui))?;
    }
    if !bundle.runtime.cross.is_empty() {
        if let J::Object(fields) = &mut manifest {
            if let Some(J::Object(block)) = fields.get_mut("source_cross_events") {
                block.insert(
                    "notifications".into(),
                    obj([
                        ("file", text("source-cross-notifications.ndjson")),
                        ("sha256", text(&hashes["source-cross-notifications.ndjson"])),
                    ]),
                );
            }
        }
        let inventory = J::Object(
            hashes
                .iter()
                .map(|(name, digest)| (name.clone(), text(digest)))
                .collect(),
        );
        set(&mut manifest, "source_cross_artifacts", inventory)?;
    }
    let mut manifest_bytes = manifest.bytes()?;
    manifest_bytes.push(b'\n');
    write(&paths.result, "manifest.json", &manifest_bytes, &mut hashes)?;
    finish(
        &paths.result,
        &paths.record,
        summary,
        RuntimeEvidence {
            nonce: bundle.nonce.clone(),
            input_sha256: Some(input_hashes(&bundle)),
            expected_sha256: hashes,
            supervisor_fd: Some(supervisor_fd),
            deadline: Some(deadline),
        },
    )
}

#[cfg(test)]
mod digest_tests {
    use super::*;

    fn temp_file(name: &str, bytes: usize) -> PathBuf {
        let path = std::env::temp_dir().join(format!("amsforge-digest-{}-{name}", std::process::id()));
        let pattern: Vec<u8> = (0..251u32).map(|i| i as u8).collect();
        let mut content = Vec::with_capacity(bytes);
        while content.len() < bytes {
            content.extend_from_slice(&pattern);
        }
        content.truncate(bytes);
        fs::write(&path, content).unwrap();
        path
    }

    #[test]
    fn the_overlapped_digest_equals_the_synchronous_one() {
        let path = temp_file("equal", 300_000);
        let expected = file_digest(&path).unwrap();
        assert_eq!(join_digest(spawn_digest(path.clone())).unwrap(), expected);
        fs::remove_file(path).unwrap();
    }

    #[test]
    fn spawning_does_not_wait_for_the_digest() {
        let path = temp_file("large", 48_000_000);
        let started = Instant::now();
        let handle = spawn_digest(path.clone());
        let spawned_in = started.elapsed();
        let digest = join_digest(handle).unwrap();
        let finished_in = started.elapsed();
        assert_eq!(digest.len(), 64);
        assert!(
            spawned_in * 5 < finished_in,
            "spawn took {spawned_in:?} of {finished_in:?}: it must not run the digest inline"
        );
        fs::remove_file(path).unwrap();
    }

    #[test]
    fn a_missing_file_is_reported_at_the_join() {
        let path = std::env::temp_dir().join(format!("amsforge-digest-{}-missing", std::process::id()));
        let handle = spawn_digest(path);
        assert!(join_digest(handle).is_err());
    }

    #[test]
    fn a_panicking_digest_thread_maps_to_an_integrity_error() {
        let handle: std::thread::JoinHandle<Result<String, WorkerError>> =
            std::thread::spawn(|| panic!("simulated digest failure"));
        let error = join_digest(handle).unwrap_err();
        assert_eq!(error.category, "integrity");
    }
}

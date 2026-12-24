// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
mod common;
use common::Fixture;
use std::process::Command;
static PROCESS_FDS: std::sync::Mutex<()> = std::sync::Mutex::new(());
fn binary() -> &'static str {
    env!("CARGO_BIN_EXE_amsforge-cosim-worker")
}

#[test]
fn identity_needs_no_python() {
    let _guard = PROCESS_FDS.lock().unwrap();
    let output = Command::new(binary())
        .arg("--identity")
        .env("PATH", "/no-python-here")
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let data: serde_json::Value = serde_json::from_slice(&output.stdout).unwrap();
    assert_eq!(data["implementation"], "native-worker");
    assert_eq!(data["distribution_version"], "1.0.0");
    assert_eq!(data["core_source_sha256"].as_str().unwrap().len(), 64);
}

#[test]
fn requires_supervisor_pipe() {
    let _guard = PROCESS_FDS.lock().unwrap();
    let fixture = Fixture::new();
    let result = fixture.root.join("result");
    let record = fixture.root.join("record.json");
    let status = Command::new(binary())
        .args(["run", "--bundle"])
        .arg(fixture.descriptor())
        .arg("--result")
        .arg(&result)
        .arg("--record")
        .arg(&record)
        .args(["--supervisor-fd", "-1"])
        .status()
        .unwrap();
    assert_eq!(status.code(), Some(2));
    assert!(!result.exists() && !record.exists());
}

#[test]
fn rejects_unknown_requirements_before_loading_solver() {
    let _guard = PROCESS_FDS.lock().unwrap();
    let fixture = Fixture::new();
    fixture.edit("runtime", |d| {
        d["required_capabilities"] = serde_json::json!(["unknown-v1"])
    });
    let mut pipe = [-1; 2];
    assert_eq!(unsafe { libc::pipe(pipe.as_mut_ptr()) }, 0);
    let result = fixture.root.join("result");
    let record = fixture.root.join("record.json");
    let output = Command::new(binary())
        .args(["run", "--bundle"])
        .arg(fixture.descriptor())
        .arg("--result")
        .arg(&result)
        .arg("--record")
        .arg(&record)
        .arg("--supervisor-fd")
        .arg(pipe[0].to_string())
        .env(
            "AMSFORGE_NGSPICE_SHARED_LIBRARY",
            "/must-not-load-this-library",
        )
        .output()
        .unwrap();
    unsafe {
        libc::close(pipe[0]);
        libc::close(pipe[1]);
    }
    assert!(!output.status.success());
    assert!(!result.exists() && !record.exists());
    assert!(!String::from_utf8_lossy(&output.stderr).contains("must-not-load-this-library"));
}

#[test]
fn missing_compiler_never_emits_success() {
    let _guard = PROCESS_FDS.lock().unwrap();
    let f = Fixture::new();
    let mut pipe = [-1; 2];
    assert_eq!(unsafe { libc::pipe(pipe.as_mut_ptr()) }, 0);
    let result = f.root.join("result");
    let record = f.root.join("record.json");
    let out = Command::new(binary())
        .args(["run", "--bundle"])
        .arg(f.descriptor())
        .arg("--result")
        .arg(&result)
        .arg("--record")
        .arg(&record)
        .arg("--supervisor-fd")
        .arg(pipe[0].to_string())
        .env("PATH", "/no-compiler-here")
        .output()
        .unwrap();
    unsafe {
        libc::close(pipe[0]);
        libc::close(pipe[1]);
    }
    assert_eq!(out.status.code(), Some(1));
    assert!(String::from_utf8_lossy(&out.stderr).contains("openvaf"));
    assert!(!record.exists());
    assert!(!result.join("manifest.json").exists());
}

#[test]
fn supervisor_rejects_regular_write_and_dead_descriptors() {
    let _guard = PROCESS_FDS.lock().unwrap();
    use std::os::fd::AsRawFd;
    let f = Fixture::new();
    let file = std::fs::File::open(f.descriptor()).unwrap();
    assert!(amsforge_cosim_worker::supervision::check(file.as_raw_fd()).is_err());
    let mut pipe = [-1; 2];
    assert_eq!(unsafe { libc::pipe(pipe.as_mut_ptr()) }, 0);
    assert!(amsforge_cosim_worker::supervision::check(pipe[0]).is_ok());
    assert!(amsforge_cosim_worker::supervision::check(pipe[1]).is_err());
    unsafe {
        libc::close(pipe[1]);
    }
    assert!(amsforge_cosim_worker::supervision::check(pipe[0]).is_err());
    unsafe {
        libc::close(pipe[0]);
    }
}

#[test]
fn build_identity_is_stable_and_truthful() {
    let _guard = PROCESS_FDS.lock().unwrap();
    let read = || {
        Command::new(binary())
            .arg("--identity")
            .output()
            .unwrap()
            .stdout
    };
    assert_eq!(read(), read());
    let d: serde_json::Value = serde_json::from_slice(&read()).unwrap();
    assert_eq!(d["profile"], "debug");
    assert_eq!(d["runtime_qualified"], false);
    assert_eq!(d["compiler_pin_matches"], true);
}

// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
mod common;

use amsforge_cosim_worker::contracts::RunSummary;
use amsforge_cosim_worker::output::finalize::{finish, RuntimeEvidence};
use amsforge_rust_runtime::physical_time::PhysicalTime;
use num_bigint::BigUint;
use serde_json::json;
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;

fn summary() -> RunSummary {
    RunSummary {
        final_time: PhysicalTime::zero(),
        state: vec![],
        dispatches: BigUint::from(0u8),
        iterations: BigUint::from(0u8),
    }
}

fn evidence(bytes: &[u8]) -> RuntimeEvidence {
    let mut expected_sha256 = BTreeMap::new();
    expected_sha256.insert(
        "manifest.json".into(),
        format!("{:x}", Sha256::digest(bytes)),
    );
    RuntimeEvidence {
        nonce: "test-nonce".into(),
        input_sha256: Some(json!({"project":"captured"})),
        expected_sha256,
        supervisor_fd: None,
        deadline: None,
    }
}

#[test]
fn valid_result_has_python_compatible_terminal_record() {
    let fixture = common::Fixture::new();
    let result = fixture.root.join("result");
    std::fs::create_dir(&result).unwrap();
    let manifest = b"{\"status\":\"completed\"}\n";
    std::fs::write(result.join("manifest.json"), manifest).unwrap();
    let record = fixture.root.join("terminal.json");
    finish(&result, &record, summary(), evidence(manifest)).unwrap();
    let terminal: serde_json::Value =
        serde_json::from_slice(&std::fs::read(&record).unwrap()).unwrap();
    assert_eq!(terminal["schema_version"], "1.0");
    assert_eq!(terminal["status"], "success");
    assert_eq!(terminal["nonce"], "test-nonce");
    assert_eq!(terminal["input_sha256"]["project"], "captured");
    assert_eq!(
        terminal["result_sha256"]["manifest.json"],
        format!("{:x}", Sha256::digest(manifest))
    );
    assert!(!record.with_file_name("terminal.json.tmp").exists());
}

#[test]
fn changed_artifact_cannot_publish_success() {
    let fixture = common::Fixture::new();
    let result = fixture.root.join("result");
    std::fs::create_dir(&result).unwrap();
    let expected = b"{\"status\":\"completed\"}\n";
    std::fs::write(result.join("manifest.json"), b"tampered").unwrap();
    let record = fixture.root.join("terminal.json");
    assert!(finish(&result, &record, summary(), evidence(expected)).is_err());
    assert!(!record.exists());
}

#[test]
fn existing_terminal_record_is_preserved() {
    let fixture = common::Fixture::new();
    let result = fixture.root.join("result");
    std::fs::create_dir(&result).unwrap();
    let manifest = b"{\"status\":\"completed\"}\n";
    std::fs::write(result.join("manifest.json"), manifest).unwrap();
    let record = fixture.root.join("terminal.json");
    std::fs::write(&record, b"keep").unwrap();
    assert!(finish(&result, &record, summary(), evidence(manifest)).is_err());
    assert_eq!(std::fs::read(&record).unwrap(), b"keep");
}
#[test]
fn final_integrity_scan_rejects_truncation() {
    let fixture = common::Fixture::new();
    let result = fixture.root.join("result");
    std::fs::create_dir(&result).unwrap();
    let manifest = b"{\"status\":\"completed\"}\n";
    std::fs::write(result.join("manifest.json"), manifest).unwrap();
    let bytes = b"{\"event_id\":\"p0\"}\n";
    std::fs::write(result.join("events.ndjson"), bytes).unwrap();
    let mut runtime = evidence(manifest);
    runtime.expected_sha256.insert(
        "events.ndjson".into(),
        format!("{:x}", Sha256::digest(bytes)),
    );
    std::fs::OpenOptions::new()
        .write(true)
        .open(result.join("events.ndjson"))
        .unwrap()
        .set_len(1)
        .unwrap();
    let record = fixture.root.join("terminal.json");
    let error = finish(&result, &record, summary(), runtime).unwrap_err();
    assert!(error.message.contains("inventory or digest mismatch"));
    assert!(!record.exists());
}

#[test]
fn final_integrity_scan_rejects_modified_sealed_artifact() {
    let fixture = common::Fixture::new();
    let result = fixture.root.join("result");
    std::fs::create_dir(&result).unwrap();
    std::fs::write(result.join("manifest.json"), b"corrupt").unwrap();
    let record = fixture.root.join("terminal.json");
    let mut evidence = RuntimeEvidence::default();
    evidence.nonce = "test".into();
    evidence.input_sha256 = Some(json!({}));
    evidence
        .expected_sha256
        .insert("manifest.json".into(), "0".repeat(64));
    assert!(finish(&result, &record, summary(), evidence).is_err());
    assert!(!record.exists());
}

#[test]
fn terminal_record_parent_symlink_is_rejected() {
    let fixture = common::Fixture::new();
    let result = fixture.root.join("result");
    std::fs::create_dir(&result).unwrap();
    let manifest = b"{\"status\":\"completed\"}\n";
    std::fs::write(result.join("manifest.json"), manifest).unwrap();
    let actual = fixture.root.join("actual");
    std::fs::create_dir(&actual).unwrap();
    let alias = fixture.root.join("alias");
    std::os::unix::fs::symlink(&actual, &alias).unwrap();
    assert!(finish(
        &result,
        &alias.join("terminal.json"),
        summary(),
        evidence(manifest)
    )
    .is_err());
    assert!(!actual.join("terminal.json").exists());
}

#[test]
fn non_utf8_terminal_name_preserves_path_identity() {
    use std::os::unix::ffi::OsStringExt;
    let fixture = common::Fixture::new();
    let result = fixture.root.join("result");
    std::fs::create_dir(&result).unwrap();
    let manifest = b"{\"status\":\"completed\"}\n";
    std::fs::write(result.join("manifest.json"), manifest).unwrap();
    let record = fixture
        .root
        .join(std::ffi::OsString::from_vec(b"terminal-\xff.json".to_vec()));
    let lossy_temporary = format!("{}.tmp", record.display());
    std::fs::write(&lossy_temporary, b"keep").unwrap();
    finish(&result, &record, summary(), evidence(manifest)).unwrap();
    assert!(record.exists());
    assert_eq!(std::fs::read(&lossy_temporary).unwrap(), b"keep");
}

#[test]
fn cancel_after_seal_prevents_success() {
    let fixture = common::Fixture::new();
    let result = fixture.root.join("result");
    std::fs::create_dir(&result).unwrap();
    let manifest = b"{\"status\":\"completed\"}\n";
    std::fs::write(result.join("manifest.json"), manifest).unwrap();
    let mut pipes = [-1; 2];
    assert_eq!(unsafe { libc::pipe(pipes.as_mut_ptr()) }, 0);
    unsafe {
        libc::close(pipes[1]);
    }
    let mut runtime = evidence(manifest);
    runtime.supervisor_fd = Some(pipes[0]);
    let record = fixture.root.join("terminal.json");
    let outcome = finish(&result, &record, summary(), runtime);
    unsafe {
        libc::close(pipes[0]);
    }
    assert!(outcome.is_err());
    assert!(!record.exists());
    assert!(!record.with_file_name("terminal.json.tmp").exists());
}

#[test]
fn symlinked_result_or_artifact_cannot_publish_success() {
    let fixture = common::Fixture::new();
    let actual = fixture.root.join("actual");
    std::fs::create_dir(&actual).unwrap();
    let manifest = b"{\"status\":\"completed\"}\n";
    std::fs::write(actual.join("manifest.json"), manifest).unwrap();
    let result = fixture.root.join("result");
    std::os::unix::fs::symlink(&actual, &result).unwrap();
    let record = fixture.root.join("terminal.json");
    assert!(finish(&result, &record, summary(), evidence(manifest)).is_err());
    std::fs::remove_file(&result).unwrap();
    std::fs::rename(&actual, &result).unwrap();
    std::os::unix::fs::symlink("manifest.json", result.join("alias.json")).unwrap();
    assert!(finish(&result, &record, summary(), evidence(manifest)).is_err());
    assert!(!record.exists());
}

#[test]
#[ignore = "requires directory-fsync failure injection"]
fn failed_terminal_directory_sync_leaves_no_success_record() {
    let fixture = common::Fixture::new();
    let result = fixture.root.join("result");
    std::fs::create_dir(&result).unwrap();
    let manifest = b"{\"status\":\"completed\"}\n";
    std::fs::write(result.join("manifest.json"), manifest).unwrap();
    let record = fixture.root.join("terminal.json");
    assert!(finish(&result, &record, summary(), evidence(manifest)).is_err());
    assert!(!record.exists());
    assert!(!record.with_file_name("terminal.json.tmp").exists());
}

#[test]
#[ignore = "requires result-directory fsync failure injection"]
fn failed_result_directory_sync_leaves_no_success_record() {
    let fixture = common::Fixture::new();
    let result = fixture.root.join("result");
    std::fs::create_dir_all(result.join("inputs/sources")).unwrap();
    let manifest = b"{\"status\":\"completed\"}\n";
    std::fs::write(result.join("manifest.json"), manifest).unwrap();
    let record = fixture.root.join("terminal.json");
    assert!(finish(&result, &record, summary(), evidence(manifest)).is_err());
    assert!(!record.exists());
}

#[test]
fn expired_budget_after_sealing_cannot_publish_success() {
    let fixture = common::Fixture::new();
    let result = fixture.root.join("result");
    std::fs::create_dir(&result).unwrap();
    let manifest = b"{\"status\":\"completed\"}\n";
    std::fs::write(result.join("manifest.json"), manifest).unwrap();
    let mut runtime = evidence(manifest);
    runtime.deadline = Some(std::time::Instant::now());
    let record = fixture.root.join("terminal.json");
    assert!(finish(&result, &record, summary(), runtime).is_err());
    assert!(!record.exists());
}

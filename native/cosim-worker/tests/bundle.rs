// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
mod common;
use amsforge_cosim_worker::bundle::PreparedBundle;
use common::Fixture;
use serde_json::json;

#[test]
fn captured_bundle_reads_without_original_sources() {
    let fixture = Fixture::new();
    let bundle = PreparedBundle::read(&fixture.descriptor()).unwrap();
    assert_eq!(bundle.nonce, "native-fixture-1");
    assert_eq!(
        bundle.runtime.tick_period_seconds.to_wire(),
        ["1", "3b9aca00"]
    );
    assert_eq!(bundle.runtime.until_seconds.to_wire(), ["1", "f4240"]);
    assert_eq!(bundle.requirements, vec!["mixed-v1", "sampled-real-v1"]);
}

#[test]
fn rejects_rehashed_semantic_corruption() {
    for damage in ["time", "span-count", "target", "bool-limit", "capability"] {
        let fixture = Fixture::new();
        match damage {
            "time" => fixture.edit("physical_program", |d| {
                d["program"]["physical"]["period"] = json!(["01", "3"])
            }),
            "span-count" => fixture.edit("physical_program", |d| {
                d["program"]["spans"] = json!(999999)
            }),
            "target" => fixture.edit("physical_program", |d| {
                d["program"]["blocks"][0][0]["target"] = json!(999999)
            }),
            "bool-limit" => {
                fixture.edit("runtime", |d| d["max_same_time_iterations"] = json!(true))
            }
            _ => fixture.edit("runtime", |d| {
                d["required_capabilities"] = json!(["mixed-v1", "unknown-v1"])
            }),
        }
        assert!(
            PreparedBundle::read(&fixture.descriptor()).is_err(),
            "{damage}"
        );
    }
}

#[test]
fn rejects_path_escape_and_symlink_swap() {
    let fixture = Fixture::new();
    let source = fixture.root.join("inputs/source-0.vams");
    let other = fixture.root.join("other");
    std::fs::rename(&source, &other).unwrap();
    std::os::unix::fs::symlink(&other, &source).unwrap();
    assert!(PreparedBundle::read(&fixture.descriptor()).is_err());
    let fixture = Fixture::new();
    let mut data: serde_json::Value =
        serde_json::from_slice(&std::fs::read(fixture.descriptor()).unwrap()).unwrap();
    data["prepared"]["runtime"] = json!("../outside");
    std::fs::write(fixture.descriptor(), serde_json::to_vec(&data).unwrap()).unwrap();
    assert!(PreparedBundle::read(&fixture.descriptor()).is_err());
}

#[test]
fn duplicate_nonfinite_and_oversized_descriptors_fail() {
    for bytes in [
        b"{\"nonce\":\"a\",\"nonce\":\"b\"}".as_slice(),
        b"{\"value\":NaN}",
        b"{\"value\":1e9999}",
    ] {
        let fixture = Fixture::new();
        std::fs::write(fixture.descriptor(), bytes).unwrap();
        assert!(PreparedBundle::read(&fixture.descriptor()).is_err());
    }
    let fixture = Fixture::new();
    let file = std::fs::OpenOptions::new()
        .write(true)
        .open(fixture.descriptor())
        .unwrap();
    file.set_len(1u64 << 32).unwrap();
    assert!(PreparedBundle::read(&fixture.descriptor()).is_err());
}

#[test]
fn rejects_inconsistent_captured_and_runtime_inputs() {
    let mut accepted = Vec::new();
    for damage in [
        "missing-asset-field",
        "backend-timeout",
        "backend-step",
        "binding-target",
        "omitted-binding",
        "missing-backend-option",
        "seed-source",
        "opaque-duplicate",
    ] {
        let f = Fixture::new();
        match damage {
            "missing-asset-field" => {
                let mut d: serde_json::Value =
                    serde_json::from_slice(&std::fs::read(f.descriptor()).unwrap()).unwrap();
                d["assets"]["prepared/backend.json"]
                    .as_object_mut()
                    .unwrap()
                    .remove("logical_path");
                std::fs::write(f.descriptor(), serde_json::to_vec(&d).unwrap()).unwrap();
            }
            "backend-timeout" => f.edit("backend", |d| {
                d["wall_timeout_seconds"] = json!({"$integer":"-1"})
            }),
            "backend-step" => f.edit("backend", |d| d["max_step_seconds"] = json!(["0", "1"])),
            "binding-target" => f.edit("runtime", |d| {
                d["sampled_real"][0]["target"] = json!("missing")
            }),
            "omitted-binding" => f.edit("runtime", |d| {
                d["sampled_real"] = json!([]);
                d["required_capabilities"] = json!(["mixed-v1"])
            }),
            "missing-backend-option" => f.edit("backend", |d| {
                d.as_object_mut().unwrap().remove("library_path");
            }),
            "seed-source" => f.edit("manifest_seed", |d| d["job"]["sources"] = json!([])),
            _ => {
                let path = f.root.join("prepared/module_ir.json");
                let bytes = std::fs::read_to_string(&path).unwrap();
                let bytes = bytes.replacen("{", "{\"name\":\"wrong\",", 1);
                f.replace("module_ir", bytes.as_bytes());
            }
        }
        if PreparedBundle::read(&f.descriptor()).is_ok() {
            accepted.push(damage);
        }
    }
    assert!(accepted.is_empty(), "accepted corruptions: {accepted:?}");
}

#[test]
fn rejects_symlink_ancestor_and_modified_bytes() {
    let f = Fixture::new();
    let alias = f.root.with_extension("alias");
    std::os::unix::fs::symlink(&f.root, &alias).unwrap();
    let result = PreparedBundle::read(&alias.join("prepared.json"));
    std::fs::remove_file(alias).unwrap();
    assert!(result.is_err());
    let mut bytes = std::fs::read(f.root.join("inputs/source-0.vams")).unwrap();
    bytes[0] = b'X';
    std::fs::write(f.root.join("inputs/source-0.vams"), bytes).unwrap();
    assert!(PreparedBundle::read(&f.descriptor()).is_err());
}

#[test]
fn opaque_validation_keeps_large_integers_and_rejects_nested_corruption() {
    use amsforge_cosim_worker::strict_json::validate_opaque;
    let integer = "9".repeat(2000);
    validate_opaque(format!("{{\"delay\":{integer}}}").as_bytes()).unwrap();
    for data in [
        b"{\"a\":[{\"x\":1,\"x\":2}]}".as_slice(),
        b"{\"a\":1e9999}",
        b"{\"a\":\"\\ud800\"}",
    ] {
        assert!(validate_opaque(data).is_err());
    }
}

#[test]
fn runtime_evidence_cannot_be_injected_into_static_manifest_seed() {
    for key in [
        "ngspice_solver",
        "source_cross_events",
        "execution_supervision",
        "event_engine",
        "cosim_backend",
        "probe_recording",
        "ngspice_thread_policy",
        "cdr_observations",
    ] {
        let fixture = common::Fixture::new();
        fixture.edit("manifest_seed", |seed| {
            seed["manifest"][key] = serde_json::json!({"forged":true});
        });
        assert!(
            PreparedBundle::read(&fixture.descriptor()).is_err(),
            "accepted runtime evidence: {key}"
        );
    }
}

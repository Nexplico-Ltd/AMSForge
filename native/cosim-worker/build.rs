// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use sha2::{Digest, Sha256};
use std::{path::Path, process::Command};
fn tree(root: &Path, path: &Path, hash: &mut Sha256) {
    let mut entries: Vec<_> = std::fs::read_dir(path)
        .unwrap()
        .map(|e| e.unwrap())
        .collect();
    entries.sort_by_key(|e| e.file_name());
    for entry in entries {
        if ["target", "dist", ".git"].contains(&entry.file_name().to_str().unwrap()) {
            continue;
        }
        let p = entry.path();
        assert!(
            !entry.file_type().unwrap().is_symlink(),
            "symlink build input"
        );
        if p.is_dir() {
            tree(root, &p, hash);
        } else {
            println!("cargo:rerun-if-changed={}", p.display());
            hash.update(p.strip_prefix(root).unwrap().to_str().unwrap().as_bytes());
            hash.update([0]);
            hash.update(std::fs::read(&p).unwrap());
            hash.update([0]);
        }
    }
}
fn output(command: &str, args: &[&str]) -> String {
    let out = Command::new(command)
        .args(args)
        .output()
        .expect("build tool unavailable");
    assert!(out.status.success());
    String::from_utf8(out.stdout).unwrap().trim().into()
}
fn digest(path: &Path) -> String {
    format!("{:x}", Sha256::digest(std::fs::read(path).unwrap()))
}
fn main() {
    let root = std::path::PathBuf::from(std::env::var("CARGO_MANIFEST_DIR").unwrap());
    let core = root.join("../event-runtime");
    let mut h = Sha256::new();
    tree(&core, &core, &mut h);
    let core_hash = format!("{:x}", h.finalize());
    let mut h = Sha256::new();
    tree(&root, &root, &mut h);
    let worker_hash = format!("{:x}", h.finalize());
    let rustc = output(&std::env::var("RUSTC").unwrap(), &["--version"]);
    let cargo = output(&std::env::var("CARGO").unwrap(), &["--version"]);
    let identity = serde_json::json!({
        "implementation":"native-worker", "distribution_version":env!("CARGO_PKG_VERSION"),
        "core_source_sha256":core_hash, "worker_source_sha256":worker_hash,
        "worker_cargo_lock_sha256":digest(&root.join("Cargo.lock")),
        "core_cargo_lock_sha256":digest(&core.join("Cargo.lock")),
        "dependency_inventory_sha256":digest(&root.join("dependencies.json")),
        "rustc":rustc, "cargo":cargo, "target":std::env::var("TARGET").unwrap(),
        "profile":std::env::var("PROFILE").unwrap(),
        "rustflags":std::env::var("CARGO_ENCODED_RUSTFLAGS").unwrap_or_default(),
        "rustc_verbose":output(&std::env::var("RUSTC").unwrap(), &["-vV"]),
        "compiler_pin_matches":rustc.split_whitespace().nth(1)==Some("1.75.0") && cargo.split_whitespace().nth(1)==Some("1.75.0"),
        "runtime_qualified":false
    });
    std::fs::write(
        Path::new(&std::env::var("OUT_DIR").unwrap()).join("identity.json"),
        serde_json::to_vec(&identity).unwrap(),
    )
    .unwrap();
}

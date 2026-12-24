// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
static NEXT: AtomicU64 = AtomicU64::new(0);
pub struct Fixture {
    pub root: PathBuf,
}
impl Fixture {
    pub fn new() -> Self {
        let root = std::env::temp_dir().join(format!(
            "amsforge-native-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::SeqCst)
        ));
        std::fs::create_dir(&root).unwrap();
        copy(
            &Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/prepared"),
            &root,
        );
        Self { root }
    }
    pub fn descriptor(&self) -> PathBuf {
        self.root.join("prepared.json")
    }
    pub fn edit(&self, name: &str, change: impl FnOnce(&mut Value)) {
        let d: Value = serde_json::from_slice(&std::fs::read(self.descriptor()).unwrap()).unwrap();
        let path = d["prepared"][name].as_str().unwrap();
        let mut data: Value =
            serde_json::from_slice(&std::fs::read(self.root.join(path)).unwrap()).unwrap();
        change(&mut data);
        self.replace(name, &serde_json::to_vec(&data).unwrap());
    }
    pub fn replace(&self, name: &str, bytes: &[u8]) {
        let mut d: Value =
            serde_json::from_slice(&std::fs::read(self.descriptor()).unwrap()).unwrap();
        let relative = d["prepared"][name].as_str().unwrap().to_string();
        std::fs::write(self.root.join(&relative), bytes).unwrap();
        d["assets"][&relative]["sha256"] = json!(format!("{:x}", Sha256::digest(bytes)));
        d["assets"][&relative]["size"] = json!(bytes.len());
        std::fs::write(self.descriptor(), serde_json::to_vec(&d).unwrap()).unwrap();
    }
}
fn copy(from: &Path, to: &Path) {
    for entry in std::fs::read_dir(from).unwrap() {
        let entry = entry.unwrap();
        let target = to.join(entry.file_name());
        if entry.file_type().unwrap().is_dir() {
            std::fs::create_dir(&target).unwrap();
            copy(&entry.path(), &target);
        } else {
            std::fs::copy(entry.path(), target).unwrap();
        }
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.root);
    }
}

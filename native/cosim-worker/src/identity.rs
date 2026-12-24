// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Actual build-time metadata, not an assertion of runtime qualification.
pub type BuildIdentity = serde_json::Value;
pub fn read() -> BuildIdentity {
    serde_json::from_str(include_str!(concat!(env!("OUT_DIR"), "/identity.json")))
        .expect("embedded build identity")
}

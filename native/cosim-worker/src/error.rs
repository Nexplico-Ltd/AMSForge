// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use crate::policy::SourceSpan;
use amsforge_rust_runtime::physical_time::PhysicalTime;
#[derive(Debug, Clone)]
pub struct WorkerError {
    pub category: String,
    pub message: String,
    pub span: Option<SourceSpan>,
    pub time: Option<PhysicalTime>,
    pub iteration: Option<num_bigint::BigUint>,
    pub bridge_ids: Vec<String>,
}
impl WorkerError {
    pub fn new(category: &str, message: impl Into<String>) -> Self {
        Self {
            category: category.into(),
            message: message.into(),
            span: None,
            time: None,
            iteration: None,
            bridge_ids: vec![],
        }
    }
    pub fn input(message: impl Into<String>) -> Self {
        Self::new("prepared-input", message)
    }
}
impl std::fmt::Display for WorkerError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}: {}", self.category, self.message)
    }
}
impl std::error::Error for WorkerError {}
impl From<std::io::Error> for WorkerError {
    fn from(error: std::io::Error) -> Self {
        Self::new("io", error.to_string())
    }
}
impl From<serde_json::Error> for WorkerError {
    fn from(error: serde_json::Error) -> Self {
        Self::input(error.to_string())
    }
}
impl From<amsforge_rust_runtime::values::RuntimeError> for WorkerError {
    fn from(error: amsforge_rust_runtime::values::RuntimeError) -> Self {
        Self::new(&error.category, error.message)
    }
}

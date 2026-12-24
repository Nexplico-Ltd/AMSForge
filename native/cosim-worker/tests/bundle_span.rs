// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
// Reproduction: a context-free runtime error (no source span) raised while
// validating the physical program must not be attributed to a source span.
mod common;
use amsforge_cosim_worker::bundle::PreparedBundle;
use common::Fixture;
use serde_json::json;

#[test]
fn context_free_physical_input_error_has_no_source_span() {
    let fixture = Fixture::new();
    // Unknown field: rejected by `create_session` through `input_error`, which
    // sets `has_source_span: false` and `span_index: 0`.
    fixture.edit("physical_program", |d| {
        d["program"]["physical"]["unexpected_field"] = json!(1)
    });
    let error = match PreparedBundle::read(&fixture.descriptor()) {
        Ok(_) => panic!("bundle with unknown physical field must be rejected"),
        Err(e) => e,
    };
    eprintln!("category={} message={} span={:?}", error.category, error.message, error.span);
    assert_eq!(error.category, "physical-input");
    assert!(
        error.span.is_none(),
        "context-free error was attributed to a source span: {:?}",
        error.span
    );
}

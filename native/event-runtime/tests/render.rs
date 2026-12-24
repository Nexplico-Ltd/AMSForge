// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use amsforge_rust_runtime::render::{push_biguint, push_float, push_int};
use num_bigint::BigUint;

fn float_text(v: f64) -> String {
    let mut out = Vec::new();
    push_float(&mut out, v);
    String::from_utf8(out).unwrap()
}

#[test]
fn floats_render_exactly_like_python_repr() {
    // Vectors were generated with CPython `repr(float)`; see tests/py_float_vectors.json.
    let rows: Vec<(String, String)> =
        serde_json::from_str(include_str!("py_float_vectors.json")).unwrap();
    assert!(rows.len() > 20);
    for (hex, expected) in rows {
        let bits = u64::from_str_radix(&hex, 16).unwrap();
        assert_eq!(float_text(f64::from_bits(bits)), expected, "bits {hex}");
    }
}

#[test]
fn integers_render_as_signed_decimal() {
    let mut out = Vec::new();
    push_int(&mut out, i32::MIN);
    out.push(b' ');
    push_int(&mut out, 0);
    out.push(b' ');
    push_int(&mut out, i32::MAX);
    assert_eq!(String::from_utf8(out).unwrap(), "-2147483648 0 2147483647");
}

#[test]
fn arbitrary_precision_naturals_render_without_truncation() {
    let big = BigUint::parse_bytes(b"18446744073709551617123456789", 10).unwrap();
    let mut out = Vec::new();
    push_biguint(&mut out, &big);
    out.push(b' ');
    push_biguint(&mut out, &BigUint::from(0u32));
    assert_eq!(String::from_utf8(out).unwrap(), "18446744073709551617123456789 0");
}

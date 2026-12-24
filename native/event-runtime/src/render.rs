// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Byte-exact numeric text matching Python's `json` encoder for ints and `repr(float)`.
use num_bigint::BigUint;
use num_traits::ToPrimitive;

pub fn push_int(out: &mut Vec<u8>, value: i32) {
    push_i64(out, i64::from(value));
}

fn push_i64(out: &mut Vec<u8>, value: i64) {
    let mut digits = [0u8; 20];
    let mut n = value.unsigned_abs();
    let mut at = digits.len();
    loop {
        at -= 1;
        digits[at] = b'0' + (n % 10) as u8;
        n /= 10;
        if n == 0 {
            break;
        }
    }
    if value < 0 {
        out.push(b'-');
    }
    out.extend_from_slice(&digits[at..]);
}

/// Arbitrary-precision natural in decimal; machine-word fast path, never truncating.
pub fn push_biguint(out: &mut Vec<u8>, value: &BigUint) {
    match value.to_i64() {
        Some(small) => push_i64(out, small),
        None => out.extend_from_slice(value.to_string().as_bytes()),
    }
}

/// Finite binary64 as Python `repr(float)`: shortest round-trip digits, exponent form
/// below 1e-4 and from 1e16, two-digit signed exponent, `-0.0`, and `.0` on integers.
pub fn push_float(out: &mut Vec<u8>, value: f64) {
    debug_assert!(value.is_finite());
    if value == 0.0 {
        out.extend_from_slice(if value.is_sign_negative() { b"-0.0" } else { b"0.0" });
        return;
    }
    if value < 0.0 {
        out.push(b'-');
    }
    let magnitude = value.abs();
    let mut text = format!("{:e}", magnitude);
    // The shortest-digits algorithm resolves exact ties upward, while CPython rounds
    // the exact value half to even. Ties need 15 or more digits, so re-render those
    // with the same digit count in exact mode, which is correctly rounded.
    let shortest = text.split_once('e').map_or(0, |(m, _)| m.bytes().filter(u8::is_ascii_digit).count());
    if shortest >= 15 {
        text = format!("{:.*e}", shortest - 1, magnitude);
    }
    let (mantissa, exponent) = text.split_once('e').expect("LowerExp always has an exponent");
    let exp: i32 = exponent.parse().expect("integer exponent");
    let digits: Vec<u8> = mantissa.bytes().filter(|b| *b != b'.').collect();
    let count = digits.len() as i32;
    let decimal_point = exp + 1;
    if !(-4..16).contains(&exp) {
        out.push(digits[0]);
        if count > 1 {
            out.push(b'.');
            out.extend_from_slice(&digits[1..]);
        }
        out.push(b'e');
        out.push(if exp < 0 { b'-' } else { b'+' });
        let magnitude = exp.unsigned_abs();
        if magnitude < 10 {
            out.push(b'0');
        }
        push_i64(out, i64::from(magnitude));
    } else if decimal_point <= 0 {
        out.extend_from_slice(b"0.");
        out.extend(std::iter::repeat(b'0').take((-decimal_point) as usize));
        out.extend_from_slice(&digits);
    } else if decimal_point >= count {
        out.extend_from_slice(&digits);
        out.extend(std::iter::repeat(b'0').take((decimal_point - count) as usize));
        out.extend_from_slice(b".0");
    } else {
        out.extend_from_slice(&digits[..decimal_point as usize]);
        out.push(b'.');
        out.extend_from_slice(&digits[decimal_point as usize..]);
    }
}

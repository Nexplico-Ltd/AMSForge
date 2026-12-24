// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Decode a protocol 3 frame: `[u32 LE header length][header JSON][events][assignments]`.
use serde_json::Value;

pub struct Frame {
    pub header: Value,
    pub events: Vec<Value>,
    pub assignments: Vec<Value>,
}

fn lines(blob: &[u8]) -> Vec<Value> {
    blob.split(|b| *b == b'\n')
        .filter(|l| !l.is_empty())
        .map(|l| serde_json::from_slice(l).unwrap())
        .collect()
}

pub fn decode(bytes: &[u8]) -> Frame {
    let header_len = u32::from_le_bytes(bytes[..4].try_into().unwrap()) as usize;
    let header: Value = serde_json::from_slice(&bytes[4..4 + header_len]).unwrap();
    let events_end = 4 + header_len + header["event_bytes"].as_u64().unwrap() as usize;
    let assignments_end = events_end + header["assignment_bytes"].as_u64().unwrap() as usize;
    assert_eq!(assignments_end, bytes.len());
    Frame {
        events: lines(&bytes[4 + header_len..events_end]),
        assignments: lines(&bytes[events_end..assignments_end]),
        header,
    }
}

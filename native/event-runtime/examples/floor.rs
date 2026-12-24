// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Native cost floor: engine plus record construction, with and without serialization.
use amsforge_rust_runtime::{program::Program, session::Session};
use num_bigint::BigUint;
use std::time::Instant;

fn main() {
    render_bench();
    let args: Vec<String> = std::env::args().collect();
    let bytes = std::fs::read(&args[1]).unwrap();
    let horizon: u32 = args[2].parse().unwrap();
    let new = || {
        Session::new(
            Program::parse(&bytes).unwrap(),
            BigUint::from(10000u32),
        )
        .unwrap()
    };
    let mut s = new();
    let t = Instant::now();
    let (dispatches, records) = s.bench_discard(BigUint::from(horizon)).unwrap();
    println!(
        "discard   : {:8.3} s  dispatches={} records={}",
        t.elapsed().as_secs_f64(),
        dispatches,
        records
    );
    let mut s = new();
    s.quiet = true;
    let t = Instant::now();
    let (dispatches, records) = s.bench_discard(BigUint::from(horizon)).unwrap();
    println!(
        "engine    : {:8.3} s  dispatches={} records={} (no record construction)",
        t.elapsed().as_secs_f64(),
        dispatches,
        records
    );
    let mut s = new();
    let (mut total, mut calls) = (0usize, 0usize);
    let t = Instant::now();
    loop {
        let b = s.advance(BigUint::from(horizon), 4096, 1024, 1_048_576).unwrap();
        total += b.bytes.len();
        calls += 1;
        if b.status != "batch" {
            break;
        }
    }
    println!(
        "serialized: {:8.3} s  calls={} payload_bytes={}",
        t.elapsed().as_secs_f64(),
        calls,
        total
    );
}

/// Synthetic rendering cost: template prefix/suffix plus decimal numbers, which is the
/// per-line work planned for the revision 2 writer (680k event lines, 1.28M assignment lines).
#[allow(dead_code)]
pub fn render_bench() {
    use std::io::Write;
    let t = Instant::now();
    let mut out: Vec<u8> = Vec::with_capacity(1 << 20);
    let mut total = 0usize;
    let (mut tick, mut seq) = (0u64, 0u64);
    for i in 0..680_034u64 {
        tick = i / 34;
        seq = i;
        out.extend_from_slice(br#"{"delta":0,"event_id":"top.p0","insertion_sequence":"#);
        write!(out, "{}", seq).unwrap();
        out.extend_from_slice(br#","phase":"active","tick":"#);
        write!(out, "{}", tick).unwrap();
        out.extend_from_slice(b"}\n");
        for k in 0..2u64 {
            out.extend_from_slice(br#"{"delta":0,"process_id":"top.p0","statement_id":"top.p0.s"#);
            write!(out, "{}", k).unwrap();
            out.extend_from_slice(br#"","target":"x"#);
            write!(out, "{}", k).unwrap();
            out.extend_from_slice(br#"","tick":"#);
            write!(out, "{}", tick).unwrap();
            out.extend_from_slice(br#","value":"#);
            write!(out, "{}", seq).unwrap();
            out.extend_from_slice(b"}\n");
        }
        if out.len() > (1 << 20) {
            total += out.len();
            out.clear();
        }
    }
    total += out.len();
    println!(
        "render    : {:8.3} s  bytes={} (synthetic, {} {} )",
        t.elapsed().as_secs_f64(),
        total,
        tick,
        seq
    );
}

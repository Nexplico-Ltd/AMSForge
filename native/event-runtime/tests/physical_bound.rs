// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Preserve serialized bounds while eliminating per-check allocation.
use amsforge_rust_runtime::{physical_inputs::ExternalRecord, physical_output::PhysicalBatch,
    physical_queue::PhysicalEvent, physical_time::PhysicalTime, queue::Phase,
    values::{RuntimeError, Value}};
use num_bigint::BigUint;
use std::alloc::{GlobalAlloc, Layout, System};
use std::cell::Cell;

struct CountingAllocator;
thread_local! {
    static TRACK: Cell<bool> = const { Cell::new(false) };
    static ALLOCATIONS: Cell<usize> = const { Cell::new(0) };
}
fn allocation() {
    if TRACK.try_with(Cell::get).unwrap_or(false) {
        let _ = ALLOCATIONS.try_with(|count| count.set(count.get() + 1));
    }
}
unsafe impl GlobalAlloc for CountingAllocator {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 { allocation(); System.alloc(layout) }
    unsafe fn alloc_zeroed(&self, layout: Layout) -> *mut u8 { allocation(); System.alloc_zeroed(layout) }
    unsafe fn realloc(&self, ptr: *mut u8, layout: Layout, size: usize) -> *mut u8 {
        allocation(); System.realloc(ptr, layout, size)
    }
    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) { System.dealloc(ptr, layout) }
}
#[global_allocator]
static ALLOCATOR: CountingAllocator = CountingAllocator;

fn matches_serialized_bound(batch: &PhysicalBatch) {
    // The actual serializer is an independent oracle for size accounting.
    let expected = batch.frame("horizon", usize::MAX).len();
    assert_eq!(batch.bytes_bound(), expected);
    for status in ["batch", "empty", "error", "horizon"] {
        assert!(batch.bytes_bound() >= batch.frame(status, 0).len());
    }
}

fn event(width: usize) -> PhysicalEvent {
    PhysicalEvent {
        nominal_time: PhysicalTime::new((BigUint::from(1u8) << width) + 1u8,
                                      BigUint::from(3u8)).unwrap(),
        effective_time: Some(PhysicalTime::new(BigUint::from(1u8) << (width + 1),
                                               BigUint::from(7u8)).unwrap()),
        delta: BigUint::from(1u8) << width, phase: Phase::Nba,
        sequence: (BigUint::from(1u8) << width) + 1u8,
        id: "quoted\" slash\\ newline\n λ".into(),
    }
}

#[test]
fn repeated_ordinary_bound_checks_do_not_allocate() {
    let mut batch = PhysicalBatch::new(BigUint::from(0u8));
    let e = event(32);
    batch.event(&e);
    batch.assignment("x", Value::Integer(1), "p", "s", None, &e, &0u8.into(), true);
    let expected = batch.bytes_bound(); // Initialize shared fixed-size metadata.
    ALLOCATIONS.with(|count| count.set(0));
    TRACK.with(|track| track.set(true));
    let mut observed = 0;
    for _ in 0..1024 { observed = std::hint::black_box(&batch).bytes_bound(); }
    TRACK.with(|track| track.set(false));
    assert_eq!(observed, expected);
    assert_eq!(ALLOCATIONS.with(Cell::get), 0, "ordinary checks must reuse header metadata");
}

#[test]
fn counter_and_sequence_width_changes_keep_the_exact_bound() {
    let mut batch = PhysicalBatch::default();
    for count in [0usize, 1, 9, 10, 99, 100, 999, 1000, usize::MAX] {
        batch.event_lines = count;
        batch.assignment_lines = count;
        for sequence in [0u64, 15, 16, 255, 256, u64::MAX] {
            batch.sequence_start = sequence.into();
            matches_serialized_bound(&batch);
        }
    }
    batch.sequence_start = BigUint::from(1u8) << 4096usize;
    matches_serialized_bound(&batch);
}

#[test]
fn trace_byte_width_changes_keep_the_exact_bound() {
    let mut batch = PhysicalBatch::new(1u8.into());
    for length in [0, 1, 9, 10, 99, 100, 999, 1000, 10000] {
        batch.events.resize(length, b'e');
        batch.assignments.resize(length + 1, b'a');
        matches_serialized_bound(&batch);
    }
}

#[test]
fn changing_first_last_coordinates_and_commit_growth_keep_the_bound() {
    let mut batch = PhysicalBatch::default();
    matches_serialized_bound(&batch);
    for (index, width) in [0, 1, 4, 8, 64, 256, 4096, 8, 0].into_iter().enumerate() {
        let e = event(width);
        batch.event(&e);
        batch.assignment("xλ\"", Value::Real(-0.0), "p\\", "s\n", Some("bridgeλ"),
                         &e, &BigUint::from(index), true);
        matches_serialized_bound(&batch);
    }
}

#[test]
fn replacing_and_clearing_error_payload_keeps_the_bound() {
    let mut batch = PhysicalBatch::new(16u8.into());
    batch.event(&event(256));
    matches_serialized_bound(&batch);
    for message in ["short", "quote\" slash\\ newline\n λ", "a considerably longer error payload"] {
        batch.error = Some(RuntimeError::new(message, usize::MAX));
        matches_serialized_bound(&batch);
    }
    batch.error = None;
    matches_serialized_bound(&batch);
}

#[test]
fn external_baselines_and_held_real_records_keep_the_bound() {
    let mut batch = PhysicalBatch::default();
    for (index, baseline) in [true, false, false, true].into_iter().enumerate() {
        ExternalRecord {
            target: "externalλ\"".into(), value: Value::Real(-0.0),
            pid: "bridge:sample".into(), sid: "sample\n".into(), bridge: "sample\\λ".into(),
            event: None, time: event(index * 64).nominal_time,
            sequence: BigUint::from(index), baseline, watched: true,
        }.emit(&mut batch);
        matches_serialized_bound(&batch);
    }
}

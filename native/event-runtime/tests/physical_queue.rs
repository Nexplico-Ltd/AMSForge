// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use amsforge_rust_runtime::{physical_time::PhysicalTime, physical_queue::PhysicalQueue, queue::Phase};
fn t(n: u32, d: u32) -> PhysicalTime { PhysicalTime::new(n.into(), d.into()).unwrap() }
#[test]
fn grouped_nba_keeps_nominal_bucket() {
    let mut q = PhysicalQueue::new(10u32.into()).unwrap();
    q.schedule("first".into(), t(11, 10), Phase::Active).unwrap();
    q.schedule("second".into(), t(6, 5), Phase::Active).unwrap();
    let e = q.pop_at(&t(1, 1), &t(1, 4), &t(2, 1)).unwrap().unwrap();
    assert_eq!(e.nominal_time, t(11, 10));
    assert_eq!(e.effective_time, Some(t(1, 1)));
    q.schedule_current_bucket("nba".into(), Phase::Nba).unwrap();
    q.schedule_next_delta("zero".into(), Phase::Active).unwrap();
    let mut ids = Vec::new();
    while let Some(e) = q.pop_at(&t(1, 1), &t(1, 4), &t(2, 1)).unwrap() {
        ids.push((e.id, e.delta, e.phase, e.nominal_time));
    }
    assert_eq!(ids, vec![("nba".into(), 0u32.into(), Phase::Nba, t(11,10)),
        ("zero".into(), 1u32.into(), Phase::Active, t(11,10)),
        ("second".into(), 0u32.into(), Phase::Active, t(6,5))]);
}
#[test]
fn repeated_boundary_keeps_dispatch_limit() {
    let mut q = PhysicalQueue::new(1u32.into()).unwrap();
    q.schedule("first".into(), t(1, 1), Phase::Active).unwrap();
    q.pop_at(&t(1,1), &t(0,1), &t(3,1)).unwrap();
    q.prepare_external_commit(t(1,1)).unwrap();
    q.schedule("again".into(), t(1,1), Phase::Active).unwrap();
    assert!(q.pop_at(&t(1,1), &t(0,1), &t(3,1)).unwrap_err().message.contains("dispatch limit"));
    assert_eq!(q.peek_next_time(), Some(&t(1,1)));
}
#[test]
fn inclusive_horizon_does_not_group_later_event() {
    let mut q = PhysicalQueue::new(10u32.into()).unwrap();
    q.schedule("at".into(), t(1,1), Phase::Active).unwrap();
    q.schedule("past".into(), t(11,10), Phase::Active).unwrap();
    assert_eq!(q.pop_at(&t(1,1), &t(1,1), &t(1,1)).unwrap().unwrap().id, "at");
    assert!(q.pop_at(&t(1,1), &t(1,1), &t(1,1)).unwrap().is_none());
    assert_eq!(q.peek_next_time(), Some(&t(11,10)));
}
#[test]
fn external_commit_keeps_delta_and_sequence_context() {
    let mut q = PhysicalQueue::new(10u32.into()).unwrap();
    let first = q.prepare_external_commit(t(0,1)).unwrap();
    assert_eq!(first.delta, 0u32.into());
    let event = q.schedule("edge".into(), t(0,1), Phase::Active).unwrap();
    assert_eq!(event.sequence, 1u32.into());
    q.pop_at(&t(0,1), &t(0,1), &t(3,1)).unwrap();
    let again = q.prepare_external_commit(t(0,1)).unwrap();
    assert_eq!(again.delta, 1u32.into());
    assert_eq!(again.sequence, 2u32.into());
    assert_eq!(q.prepare_external_commit(t(1,1)).unwrap().delta, 0u32.into());
}
#[test]
fn phase_promotion_and_invalid_operations() {
    assert!(PhysicalQueue::new(0u32.into()).is_err());
    let mut q = PhysicalQueue::new(10u32.into()).unwrap();
    assert!(q.schedule_next_delta("x".into(), Phase::Active).is_err());
    assert!(q.schedule("".into(), t(1,1), Phase::Active).is_err());
    q.schedule("nba".into(), t(1,1), Phase::Nba).unwrap();
    q.pop_at(&t(1,1), &t(0,1), &t(3,1)).unwrap();
    assert_eq!(q.schedule("edge".into(), t(1,1), Phase::Active).unwrap().delta, 1u32.into());
    assert!(q.schedule("past".into(), t(0,1), Phase::Active).is_err());
}

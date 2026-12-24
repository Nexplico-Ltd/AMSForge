use amsforge_rust_runtime::queue::{Phase, Queue};
use num_bigint::BigUint;
#[test]
fn stable_exact_order_and_phase_promotion() {
    let huge = BigUint::from(1u32) << 100usize;
    let mut q = Queue::new(BigUint::from(10u32));
    q.schedule("same".into(), huge.clone(), Phase::Nba).unwrap();
    q.schedule("same".into(), huge.clone(), Phase::Active)
        .unwrap();
    assert_eq!(q.pop().unwrap().unwrap().sequence, BigUint::from(1u32));
    assert_eq!(q.pop().unwrap().unwrap().phase, Phase::Nba);
    let next = q
        .schedule("next".into(), huge.clone(), Phase::Active)
        .unwrap();
    assert_eq!(next.delta, BigUint::from(1u32));
    assert!(q
        .schedule("past".into(), BigUint::from(0u32), Phase::Active)
        .is_err());
    assert_eq!(q.pop().unwrap().unwrap().id, "next");
    assert!(q.pop().unwrap().is_none());
    assert_eq!(
        q.schedule_next_delta("later".into(), Phase::Active)
            .unwrap()
            .delta,
        BigUint::from(2u32)
    );
}
#[test]
fn dispatch_limit_preserves_pending() {
    let mut q = Queue::new(BigUint::from(1u32));
    q.schedule("first".into(), BigUint::from(4u32), Phase::Active)
        .unwrap();
    q.schedule("next".into(), BigUint::from(4u32), Phase::Active)
        .unwrap();
    q.pop().unwrap();
    let error = q.pop().unwrap_err();
    assert_eq!(
        error.message,
        "dispatch limit exceeded at tick 4; last event first"
    );
    assert_eq!(q.peek().unwrap().id, "next");
}
#[test]
fn huge_tick_orders_by_delta_then_phase_then_insertion() {
    let huge = (BigUint::from(1u32) << 130usize) + 7u32;
    let mut q = Queue::new(BigUint::from(100u32));
    q.schedule("a".into(), huge.clone(), Phase::Nba).unwrap();
    q.schedule("b".into(), huge.clone(), Phase::Active).unwrap();
    q.schedule("c".into(), huge.clone(), Phase::Active).unwrap();
    assert_eq!(q.pop().unwrap().unwrap().id, "b");
    let next = q.schedule_next_delta("d".into(), Phase::Active).unwrap();
    assert_eq!(next.delta, BigUint::from(1u32));
    q.schedule_next_delta("e".into(), Phase::Active).unwrap();
    let order: Vec<(String, BigUint, BigUint)> = std::iter::from_fn(|| q.pop().unwrap())
        .map(|e| (e.id, e.delta, e.sequence))
        .collect();
    let ids: Vec<&str> = order.iter().map(|(id, _, _)| id.as_str()).collect();
    assert_eq!(ids, ["c", "a", "d", "e"]);
    let sequences: Vec<u32> = order
        .iter()
        .map(|(_, _, s)| u32::try_from(s.clone()).unwrap())
        .collect();
    assert_eq!(sequences, [2, 0, 3, 4]);
}

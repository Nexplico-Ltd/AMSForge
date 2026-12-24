mod common;
use amsforge_rust_runtime::{program::Program, session::Session};
use num_bigint::BigUint;
#[test]
fn tiny_budget_on_empty_queue_finishes_without_spinning() {
    let p=Program::parse(br#"{"protocol":4,"schema":"1.2","name":"m","spans":1,"declarations":[],"expressions":[],"blocks":[],"processes":[]}"#).unwrap();
    let mut session = Session::new(p, BigUint::from(10u32)).unwrap();
    let batch = session.advance(BigUint::from(0u32), 1, 1, 1).unwrap();
    assert_eq!(batch.status, "empty");
    let frame = common::decode(&batch.bytes);
    assert!(frame.events.is_empty() && frame.assignments.is_empty());
    assert_eq!(frame.header["commit_count"], 0);
    assert_eq!(frame.header["status"], "empty");
}

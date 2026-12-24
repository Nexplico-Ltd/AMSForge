mod common;
use amsforge_rust_runtime::{program::Program, session::Session, values::Value};
use num_bigint::BigUint;
#[test]
fn assignment_advances_and_retains_state() {
    let p = serde_json::json!({"protocol":4,"schema":"1.2","name":"m","spans":1,
      "declarations":[{"id":"d","name":"x","kind":"variable","value_type":"integer","span":0,"initializer":null,"origin":null}],
      "expressions":[{"id":"e","kind":"literal","value_type":"integer","span":0,"operands":[],"literal":{"$integer":"7"},"symbol":null,"operator":null,"origin":null}],
      "blocks":[[{"id":"s","op":"assign","span":0,"origin":null,"target":0,"value":0,"ticks":null,"ticks_expr":null,"then_block":null,"else_block":null,"items":null}]],
      "processes":[{"id":"p","kind":"initial","block":0,"span":0,"triggers":[],"origin":null}]});
    let mut s = Session::new(
        Program::parse(&serde_json::to_vec(&p).unwrap()).unwrap(),
        BigUint::from(100u32),
    )
    .unwrap();
    let batch = s.advance(BigUint::from(0u32), 4096, 1024, 1048576).unwrap();
    assert_eq!(batch.status, "empty");
    assert_eq!(batch.completed_dispatches, 1);
    assert_eq!(s.state, vec![Value::Integer(7)]);
    let frame = common::decode(&batch.bytes);
    assert_eq!(frame.header["protocol"], 4);
    assert_eq!(frame.header["commit_count"], 1);
    assert_eq!(frame.header["sequence_start"], "0");
    assert_eq!(frame.events.len(), 1);
    assert_eq!(frame.events[0]["event_id"], "p");
    assert_eq!(frame.events[0]["phase"], "active");
    assert_eq!(frame.assignments.len(), 1);
    assert_eq!(frame.assignments[0]["target"], "x");
    assert_eq!(frame.assignments[0]["value"], 7);
    assert_eq!(frame.header["commits"][0][0], "x");
}

#[test]
fn panic_protection_closes_session_terminally() {
    use amsforge_rust_runtime::session::protected;
    let p=Program::parse(br#"{"protocol":4,"schema":"1.2","name":"m","spans":1,"declarations":[],"expressions":[],"blocks":[],"processes":[]}"#).unwrap();
    let mut s = Session::new(p, BigUint::from(100u32)).unwrap();
    let result: Result<(), _> = protected(&mut s, |_| panic!("injected internal fault"));
    assert_eq!(result.unwrap_err().category, "engine");
    assert!(s.terminal);
    assert!(s.advance(BigUint::from(0u32), 1, 1, 1).is_err());
}

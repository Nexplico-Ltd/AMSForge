// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
mod common;
use amsforge_rust_runtime::{program::Program, session::Session, physical_time::PhysicalTime, session_queue::PhysicalConfig};
use serde_json::json;
fn t(n:u32,d:u32)->PhysicalTime { PhysicalTime::new(n.into(),d.into()).unwrap() }
fn program() -> Program {
    let assignment = |id:&str, value:usize| json!({"id":id,"op":"assign","span":0,"origin":null,"target":0,"value":value,"ticks":null,"ticks_expr":null,"then_block":null,"else_block":null,"items":null});
    let delay = |id:&str| json!({"id":id,"op":"delay","span":0,"origin":null,"target":null,"value":null,"ticks":"1","ticks_expr":null,"then_block":null,"else_block":null,"items":null});
    let expressions:Vec<_> = (0..4).map(|i|json!({"id":format!("e{i}"),"kind":"literal","value_type":"integer","span":0,"operands":[],"literal":{"$integer":format!("{i:x}")},"symbol":null,"operator":null,"origin":null})).collect();
    Program::parse(&serde_json::to_vec(&json!({"protocol":4,"schema":"1.7","name":"m","spans":1,
        "declarations":[{"id":"d","name":"x","kind":"variable","value_type":"integer","span":0,"initializer":null,"origin":null}],
        "expressions":expressions,"blocks":[[assignment("s0",0),delay("d0"),assignment("s1",1),delay("d1"),assignment("s2",2),delay("d2"),assignment("s3",3)]],
        "processes":[{"id":"p","kind":"initial","block":0,"span":0,"triggers":[],"origin":null}]})).unwrap()).unwrap()
}
#[test]
fn exact_physical_delay_and_inclusive_horizon() {
    let mut session = Session::with_physical(program(),PhysicalConfig { period:t(1,3),horizon:t(2,3),tolerance:t(0,1),limit:100u32.into() },None).unwrap();
    let mut times=Vec::new();
    for boundary in [t(0,1),t(1,3),t(2,3)] {
        let output=session.drain_at(boundary,4096,1024,1048576).unwrap();
        let frame=common::decode(&output.bytes);
        times.extend(frame.assignments.iter().map(|a|a["time"].clone()));
        assert_eq!(frame.header["protocol"],4);
    }
    assert_eq!(times,vec![json!({"numerator":0,"denominator":1}),json!({"numerator":1,"denominator":3}),json!({"numerator":2,"denominator":3})]);
    assert_eq!(session.next_physical_time(),Some(t(1,1)));
    assert!(session.drain_at(t(1,1),4096,1024,1048576).is_err());
}
#[test]
fn grouped_positive_delay_starts_at_effective_boundary() {
    let mut session = Session::with_physical(program(),PhysicalConfig { period:t(1,3),horizon:t(2,1),tolerance:t(1,6),limit:100u32.into() },None).unwrap();
    session.drain_at(t(0,1),4096,1024,1048576).unwrap();
    session.drain_at(t(1,6),4096,1024,1048576).unwrap();
    assert_eq!(session.next_physical_time(),Some(t(1,2)));
}

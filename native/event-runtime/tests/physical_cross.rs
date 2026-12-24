// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use amsforge_rust_runtime::{physical_inputs::{CrossMonitor,CrossOwned,ElectricalProof},program::Program,session::Session,session_queue::PhysicalConfig,physical_time::PhysicalTime};
use serde_json::json;
fn t(n:u32)->PhysicalTime{PhysicalTime::new(n.into(),1u32.into()).unwrap()}
#[test]
fn cross_ownership_activation_and_duplicate_identity() {
    let p=Program::parse(&serde_json::to_vec(&json!({"protocol":4,"schema":"1.12","name":"m","spans":1,
      "declarations":[{"id":"d","name":"count","kind":"variable","value_type":"integer","span":0,"initializer":null,"origin":null}],
      "expressions":[{"id":"e","kind":"literal","value_type":"integer","span":0,"operands":[],"literal":{"$integer":"1"},"symbol":null,"operator":null,"origin":null}],
      "blocks":[[{"id":"s","op":"assign","span":0,"origin":null,"target":0,"value":0,"ticks":null,"ticks_expr":null,"then_block":null,"else_block":null,"items":null}]],
      "processes":[{"id":"body","kind":"cross","block":0,"span":0,"origin":null,"triggers":[]}]})).unwrap()).unwrap();
    let mut s=Session::with_physical(p,PhysicalConfig{period:t(1),horizon:t(3),tolerance:t(0),limit:100u32.into()},None).unwrap();
    let monitors:Vec<CrossMonitor>=serde_json::from_value(json!([{"id":"c0","body_id":"body","direction":1,"span":0,"node":"v","threshold":{"$real":"0000000000000000"},"origin":null,"aliases":[]}])).unwrap();
    let owned:Vec<CrossOwned>=serde_json::from_value(json!([{"symbol":"count","body_id":"body","initial":{"$integer":"0"},"span":0,"origin":null}])).unwrap();
    let proof:Vec<ElectricalProof>=serde_json::from_value(json!([{"id":"electrical","name":"v","kind":"port","value_type":"real","domain":"analog","span":0,"origin":null}])).unwrap();
    s.configure_inputs(&[],monitors,owned,proof).unwrap();
    assert_eq!(s.snapshot()["state"]["count"],json!({"$integer":"0"}));assert_eq!(s.next_physical_time(),None);
    assert!(s.activate_cross("body",t(0),"c0",1u32.into()).is_err());
    assert!(s.activate_cross("wrong",t(1),"c0",1u32.into()).is_err());
    s.activate_cross("body",t(1),"c0",1u32.into()).unwrap();
    assert!(s.activate_cross("body",t(1),"c0",1u32.into()).is_err());
    s.drain_at(t(1),4096,1024,1048576).unwrap();assert_eq!(s.snapshot()["state"]["count"],json!({"$integer":"1"}));
}

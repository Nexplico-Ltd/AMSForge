// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use amsforge_rust_runtime::{physical_program::create_session, physical_time::PhysicalTime, values::Value};
use serde_json::json;

fn input() -> Vec<u8> {
    let assign=|id:&str,value:usize|json!({"id":id,"op":"assign","span":0,"origin":null,"target":0,"value":value,"ticks":null,"ticks_expr":null,"then_block":null,"else_block":null,"items":null});
    serde_json::to_vec(&json!({"protocol":4,"schema":"1.7","name":"m","spans":1,
      "declarations":[{"id":"d","name":"x","kind":"variable","value_type":"integer","span":0,"initializer":null,"origin":null}],
      "expressions":[
        {"id":"e1","kind":"literal","value_type":"integer","span":0,"operands":[],"literal":{"$integer":"1"},"symbol":null,"operator":null,"origin":null},
        {"id":"e2","kind":"literal","value_type":"integer","span":0,"operands":[],"literal":{"$integer":"2"},"symbol":null,"operator":null,"origin":null}],
      "blocks":[[assign("s1",0),{"id":"delay","op":"delay","span":0,"origin":null,"target":null,"value":null,"ticks":"1","ticks_expr":null,"then_block":null,"else_block":null,"items":null},assign("s2",1)]],
      "processes":[{"id":"p","kind":"initial","block":0,"span":0,"triggers":[],"origin":null}],
      "physical":{"period":["1","3"],"horizon":["2","3"],"tolerance":["0","1"],"limit":"64","external_symbols":[]}
    })).unwrap()
}

#[test]
fn physical_core_links_without_python() {
    let mut session=create_session(&input(),None).unwrap();
    assert_eq!(session.next_physical_time(),Some(PhysicalTime::zero()));
    session.drain_at(PhysicalTime::zero(),4096,1024,1048576).unwrap();
    assert!(matches!(session.state[0],Value::Integer(1)));
    let next=PhysicalTime::new(1u32.into(),3u32.into()).unwrap();
    assert_eq!(session.next_physical_time(),Some(next.clone()));
    session.drain_at(next,4096,1024,1048576).unwrap();
    assert!(matches!(session.state[0],Value::Integer(2)));
    assert_eq!(session.next_physical_time(),None);
}

#[test]
fn physical_constructor_rejects_bad_configuration() {
    let original:serde_json::Value=serde_json::from_slice(&input()).unwrap();
    for bad in [json!(["2","6"]),json!(["1","0"]),json!([true,"3"])] {
        let mut data=original.clone();data["physical"]["period"]=bad;
        assert!(create_session(&serde_json::to_vec(&data).unwrap(),None).is_err());
    }
    let mut data=original;data["physical"]["unknown"]=json!(1);
    assert!(create_session(&serde_json::to_vec(&data).unwrap(),None).is_err());
}

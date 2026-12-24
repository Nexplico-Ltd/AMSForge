// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
mod common;
use amsforge_rust_runtime::{program::Program,session::Session,session_queue::PhysicalConfig,physical_time::PhysicalTime,physical_inputs::ExternalUpdate};
use serde_json::json;
fn t(n:u32)->PhysicalTime {PhysicalTime::new(n.into(),1u32.into()).unwrap()}
fn session()->Session {
    let p=Program::parse(&serde_json::to_vec(&json!({"protocol":4,"schema":"1.10","name":"m","spans":1,
      "declarations":[{"id":"d0","name":"clk","kind":"variable","value_type":"integer","span":0,"initializer":null,"origin":null},
        {"id":"d1","name":"out","kind":"variable","value_type":"integer","span":0,"initializer":null,"origin":null},
        {"id":"d2","name":"held","kind":"variable","value_type":"real","span":0,"initializer":null,"origin":null}],
      "expressions":[{"id":"e","kind":"literal","value_type":"integer","span":0,"operands":[],"literal":{"$integer":"1"},"symbol":null,"operator":null,"origin":null}],
      "blocks":[[{"id":"s","op":"assign","span":0,"origin":null,"target":1,"value":0,"ticks":null,"ticks_expr":null,"then_block":null,"else_block":null,"items":null}]],
      "processes":[{"id":"p","kind":"always","block":0,"span":0,"origin":null,"triggers":[{"edge":"posedge","symbol":0,"span":0}]}]})).unwrap()).unwrap();
    let mut s=Session::with_physical(p,PhysicalConfig{period:t(1),horizon:t(3),tolerance:t(0),limit:100u32.into()},None).unwrap();
    s.configure_inputs(&["clk".into(),"held".into()],vec![],vec![],vec![]).unwrap();s
}
fn update(name:&str,value:serde_json::Value)->ExternalUpdate {ExternalUpdate{symbol:name.into(),value,bridge_id:"b".into(),span:0}}
#[test]
fn invalid_last_external_value_is_atomic() {
    let mut s=session();
    s.initialize_external(update("clk",json!({"$integer":"0"}))).unwrap();s.read_output(1024,1048576).unwrap();
    assert!(s.commit_external_batch(vec![update("clk",json!({"$integer":"1"})),update("clk",json!({"$integer":"2"}))],t(1)).is_err());
    assert_eq!(s.snapshot()["state"]["clk"],json!({"$integer":"0"}));
    assert_eq!(s.next_physical_time(),None);
    let output=s.read_output(1024,1048576).unwrap();assert_eq!(common::decode(&output.bytes).header["commit_count"],0);
}
#[test]
fn baseline_does_not_fire_but_binary_transition_does() {
    let mut s=session();s.initialize_external(update("clk",json!({"$integer":"0"}))).unwrap();
    assert!(s.drain_at(t(0),4096,1024,1048576).is_err());
    let baseline=common::decode(&s.read_output(1024,1048576).unwrap().bytes);
    assert_eq!(baseline.assignments[0]["statement_id"],"baseline");assert_eq!(s.next_physical_time(),None);
    s.commit_external_batch(vec![update("clk",json!({"$integer":"1"}))],t(1)).unwrap();s.read_output(1024,1048576).unwrap();
    let output=s.drain_at(t(1),4096,1024,1048576).unwrap();assert_eq!(common::decode(&output.bytes).assignments[0]["value"],1);
    assert!(s.initialize_external(update("clk",json!({"$integer":"0"}))).is_err());
}
#[test]
fn sampled_real_never_notifies_edges_and_checks_type() {
    let mut s=session();s.commit_sampled_real(vec![update("held",json!({"$real":"3fe0000000000000"}))],t(1)).unwrap();
    let frame=common::decode(&s.read_output(1024,1048576).unwrap().bytes);
    assert_eq!(frame.assignments[0]["value"],0.5);assert_eq!(s.next_physical_time(),None);
    assert!(s.commit_sampled_real(vec![update("held",json!({"$integer":"1"}))],t(2)).is_err());
    assert!(s.commit_sampled_real(vec![update("held",json!({"$real":"7ff0000000000000"}))],t(2)).is_err());
}
#[test]
fn external_output_splits_without_losing_sequence() {
    let mut s=session();let updates=(0..1500).map(|i|update("clk",json!({"$integer":if i%2==0 {"0"} else {"1"}}))).collect();
    s.commit_external_batch(updates,t(1)).unwrap();
    let mut count=0;
    loop {let batch=s.read_output(32,1048576).unwrap();let f=common::decode(&batch.bytes);
        assert!(f.header["commit_count"].as_u64().unwrap()<=16);
        for commit in f.header["commits"].as_array().unwrap(){assert_eq!(commit["sequence"],format!("{count:x}"));count+=1;}
        if batch.status!="batch" {break;}
    }
    assert_eq!(count,1500);
}

#[test]
fn baseline_and_sample_output_obey_byte_limits_and_commit_order() {
    let mut s=session();
    let bridge="long-bridge-".repeat(40);
    let mut baseline=update("clk",json!({"$integer":"0"}));baseline.bridge_id=bridge.clone();
    s.initialize_external(baseline).unwrap();
    let first=s.read_output(1024,4096).unwrap();
    assert!(first.bytes.len()<=4096);
    assert_eq!(common::decode(&first.bytes).header["commits"][0]["sequence"],"0");
    let updates=(0..20).map(|_|{
        let mut sample=update("held",json!({"$real":"8000000000000000"}));
        sample.bridge_id=bridge.clone();sample
    }).collect();
    s.commit_sampled_real(updates,t(1)).unwrap();
    let mut count=1;let mut batches=0;
    loop {
        let batch=s.read_output(1024,4096).unwrap();batches+=1;
        assert!(batch.bytes.len()<=4096,"{} bytes",batch.bytes.len());
        let decoded=common::decode(&batch.bytes);
        for commit in decoded.header["commits"].as_array().unwrap() {
            assert_eq!(commit["sequence"],format!("{count:x}"));
            assert_eq!(commit["value"],json!({"$real":"8000000000000000"}));
            assert_eq!(commit["bridge_id"],bridge);count+=1;
        }
        if batch.status!="batch" {break;}
    }
    assert_eq!(count,21);assert!(batches>1);
}

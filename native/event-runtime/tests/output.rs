// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
mod common;
use amsforge_rust_runtime::{
    output::{TemplateSet, Templates},
    program::Program,
    session::Session,
};
use num_bigint::BigUint;
use serde_json::{json, Value};

/// x=7; r=0.1; x<=x+1 inside one initial process (schema 1.4: blocking and nonblocking).
fn program(overflow: bool) -> Program {
    let seven = if overflow { "7fffffff" } else { "7" };
    let p = json!({"protocol":4,"schema":"1.4","name":"m","spans":1,
      "declarations":[
        {"id":"dx","name":"x","kind":"variable","value_type":"integer","span":0,"initializer":null,"origin":null},
        {"id":"dr","name":"r","kind":"variable","value_type":"real","span":0,"initializer":null,"origin":null}],
      "expressions":[
        {"id":"e0","kind":"literal","value_type":"integer","span":0,"operands":[],"literal":{"$integer":seven},"symbol":null,"operator":null,"origin":null},
        {"id":"e1","kind":"literal","value_type":"real","span":0,"operands":[],"literal":{"$real":"3fb999999999999a"},"symbol":null,"operator":null,"origin":null},
        {"id":"e2","kind":"reference","value_type":"integer","span":0,"operands":[],"literal":null,"symbol":0,"operator":null,"origin":null},
        {"id":"e3","kind":"literal","value_type":"integer","span":0,"operands":[],"literal":{"$integer":"1"},"symbol":null,"operator":null,"origin":null},
        {"id":"e4","kind":"binary","value_type":"integer","span":0,"operands":[2,3],"literal":null,"symbol":null,"operator":"+","origin":null}],
      "blocks":[[
        {"id":"s0","op":"assign","span":0,"origin":null,"target":0,"value":0,"ticks":null,"ticks_expr":null,"then_block":null,"else_block":null,"items":null},
        {"id":"s1","op":"assign","span":0,"origin":null,"target":1,"value":1,"ticks":null,"ticks_expr":null,"then_block":null,"else_block":null,"items":null},
        {"id":"s2","op":"nba","span":0,"origin":null,"target":0,"value":4,"ticks":null,"ticks_expr":null,"then_block":null,"else_block":null,"items":null}]],
      "processes":[{"id":"p","kind":"initial","block":0,"span":0,"triggers":[],"origin":null}]});
    Program::parse(&serde_json::to_vec(&p).unwrap()).unwrap()
}

fn drain(session: &mut Session, max_records: usize) -> (Vec<Value>, Vec<Value>, Vec<Value>, Value) {
    let (mut events, mut assignments, mut commits) = (vec![], vec![], vec![]);
    loop {
        let batch = session
            .advance(BigUint::from(10u32), 4096, max_records, 1 << 20)
            .unwrap();
        let frame = common::decode(&batch.bytes);
        assert!(frame.header["commit_count"].as_u64().unwrap() as usize + frame.events.len()
            + frame.assignments.len() <= max_records.max(2));
        events.extend(frame.events);
        assignments.extend(frame.assignments);
        commits.extend(frame.header["commits"].as_array().unwrap().clone());
        if batch.status != "batch" {
            return (events, assignments, commits, frame.header);
        }
    }
}

#[test]
fn canonical_lines_use_sorted_keys_and_python_number_text() {
    let mut s = Session::new(program(false), BigUint::from(100u32)).unwrap();
    let batch = s.advance(BigUint::from(10u32), 4096, 1024, 1 << 20).unwrap();
    let text = String::from_utf8_lossy(&batch.bytes).into_owned();
    assert!(text.contains(
        "{\"delta\":0,\"event_id\":\"p\",\"insertion_sequence\":0,\"phase\":\"active\",\"tick\":0}\n"
    ));
    assert!(text.contains(
        "{\"delta\":0,\"process_id\":\"p\",\"statement_id\":\"s1\",\"target\":\"r\",\"tick\":0,\"value\":0.1}\n"
    ));
    assert!(text.contains("\"event_id\":\"s2\",\"insertion_sequence\":1,\"phase\":\"nonblocking-update\""));
}

#[test]
fn forced_batch_splits_never_change_the_output() {
    let mut whole = Session::new(program(false), BigUint::from(100u32)).unwrap();
    let expected = drain(&mut whole, 1024);
    for limit in [1usize, 2, 3, 4, 5, 7] {
        let mut split = Session::new(program(false), BigUint::from(100u32)).unwrap();
        let got = drain(&mut split, limit);
        assert_eq!((&got.0, &got.1, &got.2), (&expected.0, &expected.1, &expected.2), "limit {limit}");
    }
    assert_eq!(expected.2.len(), 3);
}

#[test]
fn only_watched_commits_are_delivered_but_all_are_counted_and_numbered() {
    let p = program(false);
    let templates = Templates::canonical(&p);
    let watched = vec!["r".to_string()];
    let mut s = Session::with_output(p, BigUint::from(100u32), templates, Some(&watched)).unwrap();
    let batch = s.advance(BigUint::from(10u32), 4096, 1024, 1 << 20).unwrap();
    let frame = common::decode(&batch.bytes);
    assert_eq!(frame.header["commit_count"], 3);
    let commits = frame.header["commits"].as_array().unwrap();
    assert_eq!(commits.len(), 1);
    assert_eq!(commits[0][0], "r");
    assert_eq!(commits[0][1], "r");
    assert_eq!(commits[0][2], "3fb999999999999a");
    assert_eq!(commits[0][4], "1", "global commit sequence is preserved");
}

#[test]
fn unknown_watched_target_is_rejected() {
    let p = program(false);
    let templates = Templates::canonical(&p);
    let watched = vec!["missing".to_string()];
    assert!(Session::with_output(p, BigUint::from(100u32), templates, Some(&watched)).is_err());
}

#[test]
fn runtime_error_follows_the_valid_prefix_and_ends_the_session() {
    let mut s = Session::new(program(true), BigUint::from(100u32)).unwrap();
    let batch = s.advance(BigUint::from(10u32), 4096, 1024, 1 << 20).unwrap();
    let frame = common::decode(&batch.bytes);
    assert_eq!(batch.status, "error");
    assert_eq!(frame.header["error"]["category"], "execution");
    assert!(!frame.events.is_empty() && !frame.assignments.is_empty());
    assert!(s.advance(BigUint::from(10u32), 4096, 1024, 1 << 20).is_err());
}

fn bad_set(edit: impl FnOnce(&mut Value)) -> Result<(), String> {
    let p = program(false);
    let base = Templates::canonical(&p);
    drop(base);
    let mut value = json!({
      "events":[{"id":"p","phase":"active","segments":["a","b","c","d"],"fields":["delta","insertion_sequence","tick"]},
                {"id":"s2","phase":"nonblocking-update","segments":["a","b","c","d"],"fields":["delta","insertion_sequence","tick"]}],
      "assignments":[
        {"process_id":"p","statement_id":"s0","target":"x","segments":["a","b","c","d"],"fields":["delta","tick","value"]},
        {"process_id":"p","statement_id":"s1","target":"r","segments":["a","b","c","d"],"fields":["delta","tick","value"]},
        {"process_id":"p","statement_id":"s2","target":"x","segments":["a","b","c","d"],"fields":["delta","tick","value"]}]});
    edit(&mut value);
    let set: TemplateSet = serde_json::from_value(value).map_err(|e| e.to_string())?;
    Templates::build(&p, &set).map(|_| ()).map_err(|e| e.message)
}

#[test]
fn template_sets_are_validated_before_execution() {
    assert!(bad_set(|_| {}).is_ok());
    assert!(bad_set(|v| v["events"][0]["segments"] = json!(["a", "b"])).is_err(), "segment count");
    assert!(bad_set(|v| v["events"][0]["fields"] = json!(["delta", "delta", "tick"])).is_err(), "repeated field");
    assert!(bad_set(|v| v["events"][0]["fields"] = json!(["delta", "value", "tick"])).is_err(), "wrong field");
    assert!(bad_set(|v| { v["events"].as_array_mut().unwrap().pop(); }).is_err(), "missing update template");
    assert!(bad_set(|v| { v["assignments"].as_array_mut().unwrap().pop(); }).is_err(), "missing assignment");
    assert!(bad_set(|v| v["assignments"][0]["target"] = json!("r")).is_err(), "identity mismatch");
    assert!(bad_set(|v| v["events"][0]["phase"] = json!("later")).is_err(), "unknown phase");
}

#[test]
fn captured_template_bound_includes_id_digits() {
    use amsforge_rust_runtime::{queue::{Event,Phase}, output::Batch};
    let mut p=program(false);
    // Exercise rendering independently before the interpreter admits delayed_update.
    p.blocks[0][2].op="delayed_update".into();
    let templates=Templates::canonical(&p);
    for number in ["0","9","10","99","100","1000000000000000000000000000000"] {
        let sequence=BigUint::parse_bytes(number.as_bytes(),10).unwrap();
        let event=Event{tick:7u32.into(),delta:2u32.into(),phase:Phase::Nba,sequence:3u32.into(),id:format!("captured:{number}")};
        let mut line=Vec::new();
        templates.write_captured_event(&mut line,&event,&sequence).unwrap();
        let expected=format!("{{\"delta\":2,\"event_id\":\"captured:{number}\",\"insertion_sequence\":3,\"phase\":\"nonblocking-update\",\"tick\":7}}\n");
        assert_eq!(line,expected.as_bytes());
        assert!(templates.step_bytes_bound(&event,&0u32.into(),false)>=line.len());
        let mut batch=Batch::new(0u32.into());
        batch.event(&templates,&event).unwrap();
        assert_eq!(batch.events,line);
        assert!(batch.frame_bytes_bound()>=batch.frame("empty",1).len());
    }
}

#[test]
fn captured_template_rejects_missing_or_repeated_fields() {
    use amsforge_rust_runtime::output::CapturedSpec;
    let mut p=program(false);
    p.blocks[0][2].op="delayed_update".into();
    for fields in [vec!["delta","tick","insertion_sequence"],vec!["delta","tick","insertion_sequence","tick"]] {
        let spec: CapturedSpec=serde_json::from_value(json!({"segments":["a","b","c","d","e"],"fields":fields})).unwrap();
        let set=TemplateSet{events:vec![],assignments:vec![],captured_event:Some(spec)};
        assert!(Templates::build(&p,&set).err().unwrap().message.contains("captured event"));
    }
}

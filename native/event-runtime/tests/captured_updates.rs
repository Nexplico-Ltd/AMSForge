mod common;
use amsforge_rust_runtime::{program::Program,session::Session,values::Value};
use serde_json::json;
#[test]
fn delayed_updates_commit_after_active_work_without_suspending() {
    let p=json!({"protocol":4,"schema":"1.10","name":"m","spans":1,
        "declarations":[{"id":"d","name":"x","kind":"variable","value_type":"integer","span":0,"initializer":null,"origin":null}],
        "expressions":[{"id":"v","kind":"literal","value_type":"integer","span":0,"operands":[],"literal":{"$integer":"7"},"symbol":null,"operator":null,"origin":null},
        {"id":"t","kind":"literal","value_type":"integer","span":0,"operands":[],"literal":{"$integer":"0"},"symbol":null,"operator":null,"origin":null}],
        "blocks":[[{"id":"s","op":"delayed_update","span":0,"origin":null,"target":0,"value":0,"ticks":null,"ticks_expr":1,"then_block":null,"else_block":null,"items":null}]],
        "processes":[{"id":"p","kind":"initial","block":0,"span":0,"triggers":[],"origin":null}]});
    let mut session=Session::new(Program::parse(&serde_json::to_vec(&p).unwrap()).unwrap(),100u32.into()).unwrap();
    let batch=session.advance(0u32.into(),4096,1024,1048576).unwrap();
    assert_eq!(session.state,vec![Value::Integer(7)]);
    let decoded=common::decode(&batch.bytes);
    assert_eq!(decoded.events[1]["event_id"],"captured:0");
    assert_eq!(decoded.events[1]["phase"],"nonblocking-update");
    for field in ["target","value","ticks_expr"] {
        let mut bad=p.clone();bad["blocks"][0][0][field]=json!(999);
        assert!(Program::parse(&serde_json::to_vec(&bad).unwrap()).is_err());
    }
}

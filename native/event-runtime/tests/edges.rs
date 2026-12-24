use amsforge_rust_runtime::{edges::Edges, program::Program, values::Value};
#[test]
fn coalesces_and_rearms_pending_project_edges() {
    let p=Program::parse(br#"{"protocol":4,"schema":"1.10","name":"m","spans":1,
      "declarations":[{"id":"d","name":"clk","kind":"variable","value_type":"integer","span":0,"initializer":null,"origin":null}],
      "expressions":[],"blocks":[[]],"processes":[{"id":"p","kind":"always","span":0,"block":0,"origin":null,"triggers":[{"edge":"posedge","symbol":0,"span":0}]}]}"#).unwrap();
    let mut edges = Edges::new(&p, &[Value::Integer(0)]).unwrap();
    assert_eq!(
        edges.commit(0, Value::Integer(0), Value::Integer(1), &p),
        vec![0]
    );
    assert!(edges
        .commit(0, Value::Integer(0), Value::Integer(1), &p)
        .is_empty());
    assert!(edges.start(0));
    assert!(edges
        .commit(0, Value::Integer(0), Value::Integer(1), &p)
        .is_empty());
    assert!(edges.finish(0));
    assert!(edges.start(0));
    assert!(!edges.finish(0));
    assert!(edges.validate_value(0, Value::Integer(2), 0, &p).is_err());
}

#[test]
fn trigger_lists_subscribe_once_per_symbol_and_reject_duplicates() {
    let mut value=serde_json::json!({"protocol":4,"schema":"1.10","name":"m","spans":1,
      "declarations":[{"id":"d","name":"clk","kind":"variable","value_type":"integer","span":0,"initializer":null,"origin":null}],
      "expressions":[],"blocks":[[]],"processes":[{"id":"p","kind":"always","span":0,"block":0,"origin":null,"triggers":[
       {"edge":"posedge","symbol":0,"span":0},{"edge":"negedge","symbol":0,"span":0},{"edge":"change","symbol":0,"span":0}]}]});
    let p=Program::parse(&serde_json::to_vec(&value).unwrap()).unwrap();
    let mut edges=Edges::new(&p,&[Value::Integer(0)]).unwrap();
    assert_eq!(edges.commit(0,Value::Integer(0),Value::Integer(1),&p),vec![0]);
    assert!(edges.start(0));assert!(!edges.finish(0));
    assert_eq!(edges.commit(0,Value::Integer(1),Value::Integer(0),&p),vec![0]);
    value["processes"][0]["triggers"][1]=value["processes"][0]["triggers"][0].clone();
    assert!(Program::parse(&serde_json::to_vec(&value).unwrap()).is_err());
    value["schema"]=serde_json::json!("1.7");
    assert!(Program::parse(&serde_json::to_vec(&value).unwrap()).is_err());
}

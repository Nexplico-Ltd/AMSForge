use amsforge_rust_runtime::program::Program;
#[test]
fn rejects_malformed_programs() {
    for input in ["{}", "[]", "null", "{\"protocol\":true}"] {
        assert!(Program::parse(input.as_bytes()).is_err());
    }
}

fn literal_program() -> serde_json::Value {
    serde_json::json!({"protocol":4,"schema":"1.2","name":"m","spans":1,
        "declarations":[],"blocks":[],"processes":[],"expressions":[{
        "id":"e0","kind":"literal","value_type":"integer","span":0,"operands":[],
        "literal":{"$integer":"1"},"symbol":null,"operator":null,"origin":null}]})
}
#[test]
fn rejects_cycles_bad_indices_and_unknown_operators() {
    assert!(Program::parse(&serde_json::to_vec(&literal_program()).unwrap()).is_ok());
    for bad in [
        serde_json::json!([0]),
        serde_json::json!([99]),
        serde_json::json!([true]),
    ] {
        let mut p = literal_program();
        p["expressions"][0]["operands"] = bad;
        assert!(Program::parse(&serde_json::to_vec(&p).unwrap()).is_err());
    }
    let mut p = literal_program();
    p["expressions"][0]["literal"] = serde_json::json!({"$integer":"00"});
    assert!(Program::parse(&serde_json::to_vec(&p).unwrap()).is_err());
    let mut p = literal_program();
    p["expressions"][0]["unexpected"] = serde_json::json!(0);
    assert!(Program::parse(&serde_json::to_vec(&p).unwrap()).is_err());
}

#[test]
fn rejects_inconsistent_operand_types() {
    let mut p = literal_program();
    p["expressions"].as_array_mut().unwrap().push(
        serde_json::json!({"id":"e1","kind":"unary","value_type":"boolean","span":0,
        "operands":[0],"literal":null,"symbol":null,"operator":"-","origin":null}),
    );
    assert!(Program::parse(&serde_json::to_vec(&p).unwrap()).is_err());
}

#[test]
fn protocol4_rejects_bad_indices_and_inactive_fields() {
    let mut p = literal_program();
    p["protocol"] = serde_json::json!(4);
    p["declarations"] = serde_json::json!([{"id":"d0","name":"x","kind":"variable","value_type":"integer","span":0,"initializer":null,"origin":null}]);
    p["blocks"] = serde_json::json!([[{"id":"s0","op":"assign","span":0,"origin":null,"target":0,"value":0,"ticks":null,"ticks_expr":null,"then_block":null,"else_block":null,"items":null}]]);
    p["processes"] = serde_json::json!([{"id":"p0","kind":"initial","span":0,"block":0,"triggers":[],"origin":null}]);
    assert!(Program::parse(&serde_json::to_vec(&p).unwrap()).is_ok());
    for field in ["ticks_expr", "target", "value"] {
        let mut bad = p.clone();
        bad["blocks"][0][0][field] = serde_json::json!(99);
        assert!(Program::parse(&serde_json::to_vec(&bad).unwrap()).is_err(), "{field}");
    }
}

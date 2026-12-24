use amsforge_rust_runtime::{
    program::Program,
    values::{evaluate, initialize, Value},
};
fn program(expressions: serde_json::Value) -> Program {
    Program::parse(
        &serde_json::to_vec(
            &serde_json::json!({"protocol":4,"schema":"1.2","name":"m","spans":1,
        "declarations":[],"blocks":[],"processes":[],"expressions":expressions}),
        )
        .unwrap(),
    )
    .unwrap()
}
fn literal(id: &str, n: &str) -> serde_json::Value {
    serde_json::json!({"id":id,"kind":"literal","value_type":"integer","span":0,
    "operands":[],"literal":{"$integer":n},"symbol":null,"operator":null,"origin":null})
}
fn unary(id: &str, op: &str, n: usize) -> serde_json::Value {
    serde_json::json!({"id":id,"kind":"unary","value_type":"integer","span":0,
    "operands":[n],"literal":null,"symbol":null,"operator":op,"origin":null})
}
#[test]
fn minimum_integer_and_each_operation_checked() {
    let p = program(serde_json::json!([
        literal("a", "80000000"),
        unary("b", "-", 0),
        unary("c", "-", 1)
    ]));
    assert_eq!(evaluate(1, &[], &p).unwrap(), Value::Integer(i32::MIN));
    assert_eq!(
        evaluate(0, &[], &p).unwrap_err().message,
        "integer result is outside signed 32-bit range"
    );
    assert!(evaluate(2, &[], &p).is_err());
    assert!(initialize(&p).unwrap().is_empty());
}
#[test]
fn negative_zero_is_not_lost() {
    let p = program(
        serde_json::json!([{"id":"a","kind":"literal","value_type":"real","span":0,"operands":[],
       "literal":{"$real":"8000000000000000"},"symbol":null,"operator":null,"origin":null}]),
    );
    match evaluate(0, &[], &p).unwrap() {
        Value::Real(v) => assert_eq!(v.to_bits(), 1u64 << 63),
        _ => panic!("real required"),
    }
}

fn extended(expressions: serde_json::Value, schema: &str) -> Result<Program, amsforge_rust_runtime::values::RuntimeError> {
    Program::parse(&serde_json::to_vec(&serde_json::json!({"protocol":4,"schema":schema,"name":"m","spans":1,
        "declarations":[],"blocks":[],"processes":[],"expressions":expressions})).unwrap())
}

#[test]
fn project_division_truncates_and_checks_overflow() {
    for (a,b,want) in [("-7","2",Some(-3)), ("7","-2",Some(-3)), ("-80000000","-1",None)] {
        let expressions=serde_json::json!([literal("a",a),literal("b",b),
            {"id":"c","kind":"binary","value_type":"integer","span":0,"operands":[0,1],"literal":null,"symbol":null,"operator":"/","origin":null}]);
        assert!(extended(expressions.clone(), "1.2").is_err());
        let p=extended(expressions,"1.10").unwrap();
        let result=evaluate(2,&[],&p);
        if let Some(want)=want { assert_eq!(result.unwrap(),Value::Integer(want)); }
        else { assert!(result.is_err()); }
    }
}

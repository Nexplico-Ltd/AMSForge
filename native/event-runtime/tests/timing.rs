use amsforge_rust_runtime::{program::Program, timing::evaluate_ticks};
use num_bigint::BigUint;
#[test]
fn computed_ticks_are_nonnegative_checked_integer_values() {
    for (text,want) in [("0",Some(0)),("7fffffff",Some(2147483647)),("-1",None)] {
        let p=Program::parse(&serde_json::to_vec(&serde_json::json!({"protocol":4,"schema":"1.10","name":"m","spans":1,
            "declarations":[],"blocks":[],"processes":[],"expressions":[{"id":"e","kind":"literal","value_type":"integer","span":0,"operands":[],"literal":{"$integer":text},"symbol":null,"operator":null,"origin":null}]})).unwrap()).unwrap();
        let result=evaluate_ticks(0,&[],&p);
        if let Some(want)=want { assert_eq!(result.unwrap(),BigUint::from(want as u32)); }
        else { let error=result.unwrap_err(); assert_eq!(error.message,"computed delay must be a nonnegative integer"); assert_eq!(error.span_index,0); }
    }
}

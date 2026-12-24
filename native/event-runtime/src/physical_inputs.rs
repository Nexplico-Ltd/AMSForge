// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Strict physical input and cross metadata at the native boundary.
use crate::{values::{Value,RuntimeError},program::natural_hex,physical_time::PhysicalTime,physical_queue::PhysicalEvent,physical_output::PhysicalBatch};
use serde::Deserialize;
use serde_json::{json,Value as Json};
use num_bigint::{BigUint,BigInt};
use num_traits::ToPrimitive;
#[derive(Clone,Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExternalUpdate {pub symbol:String,pub value:Json,pub bridge_id:String,pub span:usize}
#[derive(Clone,Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CrossMonitor {pub id:String,pub body_id:String,pub direction:i8,pub span:usize,pub node:String,pub threshold:Json,pub origin:Option<String>,pub aliases:Vec<String>}
#[derive(Clone,Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CrossOwned {pub symbol:String,pub body_id:String,pub initial:Json,pub span:usize,pub origin:Option<String>}
#[derive(Clone,Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ElectricalProof {pub id:String,pub name:String,pub kind:String,pub value_type:String,pub domain:String,pub span:usize,pub origin:Option<String>}
pub fn value(raw:&Json,span:usize)->Result<Value,RuntimeError> {
    let fail=||RuntimeError::new("invalid external value",span);
    let obj=raw.as_object().filter(|o|o.len()==1).ok_or_else(fail)?;
    if let Some(text)=obj.get("$integer").and_then(Json::as_str) {
        let unsigned=text.strip_prefix('-').unwrap_or(text);natural_hex(unsigned).map_err(|_|fail())?;
        if text=="-0" {return Err(fail());}
        return BigInt::parse_bytes(text.as_bytes(),16).and_then(|v|v.to_i32()).map(Value::Integer).ok_or_else(fail);
    }
    if let Some(text)=obj.get("$real").and_then(Json::as_str) {
        if text.len()!=16 || !text.bytes().all(|b|b.is_ascii_digit()||(b'a'..=b'f').contains(&b)){return Err(fail());}
        let v=f64::from_bits(u64::from_str_radix(text,16).map_err(|_|fail())?);
        if v.is_finite(){return Ok(Value::Real(v));}
    }
    Err(fail())
}
pub struct ExternalRecord {
    pub target:String,pub value:Value,pub pid:String,pub sid:String,pub bridge:String,
    pub event:Option<PhysicalEvent>,pub time:PhysicalTime,pub sequence:BigUint,pub baseline:bool,pub watched:bool,
}
impl ExternalRecord {
    pub fn emit(&self,batch:&mut PhysicalBatch) {
        if let Some(e)=&self.event {batch.assignment(&self.target,self.value,&self.pid,&self.sid,Some(&self.bridge),e,&self.sequence,self.watched);return;}
        let mut bytes=Vec::new();
        match self.value {Value::Integer(v)=>crate::render::push_int(&mut bytes,v),Value::Real(v)=>crate::render::push_float(&mut bytes,v),_=>unreachable!()}
        let q=|s:&str|serde_json::to_string(s).unwrap();
        let line=format!("{{\"bridge_id\":{},\"process_id\":{},\"statement_id\":{},\"target\":{},\"time\":{},\"value\":{}}}\n",q(&self.bridge),q(&self.pid),q(&self.sid),q(&self.target),crate::physical_output::time_json(&self.time),String::from_utf8(bytes).unwrap());
        batch.assignments.extend(line.as_bytes());batch.assignment_lines+=1;
        if self.watched {batch.push_commit(json!({"target":self.target,"value":self.value.wire(),"time":self.time.to_wire(),"nominal_time":null,
            "sequence":self.sequence.to_str_radix(16),"delta":null,"phase":null,
            "process_id":self.pid,"statement_id":self.sid,"bridge_id":self.bridge,"insertion_sequence":null}));}
    }
}

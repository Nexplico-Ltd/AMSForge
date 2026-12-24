// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Shared validated constructor independent of language bindings.
use crate::{physical_inputs,physical_time,program,session,session_queue,values::RuntimeError};

#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
struct PhysicalSpec {
    period: [String;2], horizon: [String;2], tolerance: [String;2],
    limit: String, external_symbols: Vec<String>,
    #[serde(default)] monitors:Vec<physical_inputs::CrossMonitor>,
    #[serde(default)] owned:Vec<physical_inputs::CrossOwned>,
    #[serde(default)] electrical:Vec<physical_inputs::ElectricalProof>,
}

fn input_error(message:impl Into<String>)->RuntimeError {
    RuntimeError{category:"physical-input".into(),message:message.into(),span_index:0,has_source_span:false}
}

pub fn create_session(program:&[u8],watched:Option<&[String]>)->Result<session::Session,RuntimeError> {
    let mut data:serde_json::Value=serde_json::from_slice(program).map_err(|e|input_error(e.to_string()))?;
    let physical=data.as_object_mut().and_then(|d|d.remove("physical")).ok_or_else(||input_error("physical configuration is required"))?;
    let spec:PhysicalSpec=serde_json::from_value(physical).map_err(|e|input_error(e.to_string()))?;
    let config=session_queue::PhysicalConfig {
        period:physical_time::PhysicalTime::from_wire(spec.period)?,
        horizon:physical_time::PhysicalTime::from_wire(spec.horizon)?,
        tolerance:physical_time::PhysicalTime::from_wire(spec.tolerance)?,
        limit:program::natural_hex(&spec.limit).map_err(input_error)?,
    };
    let program=program::Program::parse(&serde_json::to_vec(&data).map_err(|e|input_error(e.to_string()))?)?;
    if !["1.7","1.10","1.11","1.12"].contains(&program.schema.as_str()) {
        return Err(input_error("co-simulation requires event IR schema 1.7"));
    }
    let mut session=session::Session::with_physical(program,config,watched)?;
    session.configure_inputs(&spec.external_symbols,spec.monitors,spec.owned,spec.electrical)?;
    Ok(session)
}

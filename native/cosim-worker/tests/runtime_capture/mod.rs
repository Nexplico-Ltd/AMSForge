// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use amsforge_cosim_worker::contracts::{BridgeTransfer, RuntimeObserver, SyncRecord};
use amsforge_rust_runtime::{
    physical_delivery::{PhysicalCommit, PhysicalObserver},
    physical_queue::PhysicalEvent,
    physical_time::PhysicalTime,
    values::RuntimeError,
};
use serde_json::{json, Value};
#[derive(Default)]
pub struct Capture {
    pub events: Vec<Value>,
    pub commits: Vec<Value>,
    pub transfers: Vec<Value>,
    pub sync: Vec<Value>,
    pub captures: Vec<Value>,
}
pub fn scalar(s: &amsforge_cosim_worker::policy::Scalar) -> Value {
    use amsforge_cosim_worker::policy::Scalar;
    match s {
        Scalar::Integer(n) => json!({"$integer":n.to_str_radix(16)}),
        Scalar::Real(v) => json!({"$real":format!("{:016x}",v.to_bits())}),
    }
}
impl PhysicalObserver for Capture {
    fn event(&mut self, e: &PhysicalEvent) -> Result<(), RuntimeError> {
        self.events.push(json!({"delta":{"$integer":e.delta.to_str_radix(16)},"effective_time":e.time().to_wire(),"event_id":e.id,"insertion_sequence":{"$integer":e.sequence.to_str_radix(16)},"nominal_time":e.nominal_time.to_wire(),"phase":e.phase.name()}));
        Ok(())
    }
    fn commit(&mut self, c: &PhysicalCommit) -> Result<(), RuntimeError> {
        self.commits.push(json!({"target":c.target,"value":c.value.wire(),"time":c.effective_time.to_wire(),"nominal_time":c.nominal_time.as_ref().map(PhysicalTime::to_wire),"sequence":{"$integer":c.sequence.to_str_radix(16)},"delta":c.delta.as_ref().map(|v|json!({"$integer":v.to_str_radix(16)})),"phase":c.phase.map(|p|p.name()),"process_id":c.process_id,"statement_id":c.statement_id,"bridge_id":c.bridge_id,"insertion_sequence":c.insertion_sequence.as_ref().map(|v|json!({"$integer":v.to_str_radix(16)}))}));
        Ok(())
    }
}
impl RuntimeObserver for Capture {
    fn sync(&mut self, r: &SyncRecord) -> Result<(), RuntimeError> {
        let mut v = json!({"time":r.time.to_wire(),"iteration":{"$integer":r.iteration.to_str_radix(16)},"operation":r.operation});
        if let Some(b) = &r.bridge_id {
            v["bridge_id"] = json!(b);
        }
        if let Some(n) = &r.value {
            v["value"] = scalar(n);
        }
        if let Some(c) = &r.source {
            v["monitor_id"] = json!(c.monitor_id);
            v["body_id"] = json!(c.body_id);
            v["direction"] = json!({"$integer":format!("{}{:x}",if c.direction<0{"-"}else{""},c.direction.unsigned_abs())});
            v["observation_id"] = json!({"$integer":c.observation_id.to_str_radix(16)});
        }
        self.sync.push(v);
        Ok(())
    }
    fn transfer(&mut self, r: &BridgeTransfer) -> Result<(), RuntimeError> {
        self.transfers.push(json!({"bridge_id":r.bridge_id,"direction":r.direction,"value":scalar(&r.value),"time":r.time.to_wire(),"iteration":{"$integer":r.iteration.to_str_radix(16)},"sequence":{"$integer":r.sequence.to_str_radix(16)}}));
        Ok(())
    }
    fn requested(
        &mut self,
        t: &PhysicalTime,
        state: &[(String, amsforge_rust_runtime::values::Value)],
    ) -> Result<(), RuntimeError> {
        self.captures.push(json!({"time":t.to_wire(),"state":state.iter().map(|(s,v)|(s.clone(),v.wire())).collect::<serde_json::Map<_,_>>()}));
        Ok(())
    }
}

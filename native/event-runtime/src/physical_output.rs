// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Canonical physical traces and bounded native transfer frames.
use crate::{physical_time::PhysicalTime,physical_queue::PhysicalEvent,render,values::{Value,RuntimeError}};
use num_bigint::BigUint;
use serde_json::{json,Value as Json};
use std::sync::OnceLock;
#[cfg(test)]
thread_local! {static RENDER_CALLS:std::cell::Cell<[usize;3]>=std::cell::Cell::new([0;3]);}
#[cfg(test)]
fn renderer_called(index:usize){RENDER_CALLS.with(|c|{let mut counts=c.get();counts[index]+=1;c.set(counts);});}
#[cfg(test)]
pub(crate) fn reset_renderer_calls(){RENDER_CALLS.with(|c|c.set([0;3]));}
#[cfg(test)]
pub(crate) fn renderer_calls()->[usize;3]{RENDER_CALLS.with(std::cell::Cell::get)}
fn quoted(s:&str)->String { serde_json::to_string(s).expect("UTF-8 string") }
pub fn time_json(t:&PhysicalTime)->String {
    format!("{{\"denominator\":{},\"numerator\":{}}}",t.denominator(),t.numerator())
}
fn number(value:Value)->String {
    let mut bytes=Vec::new();
    match value { Value::Integer(v)=>render::push_int(&mut bytes,v),Value::Real(v)=>render::push_float(&mut bytes,v),Value::Uninitialized=>bytes.extend(b"null") }
    String::from_utf8(bytes).expect("ASCII number")
}
fn decimal_bytes(value:usize)->usize {
    if value==0 {1} else {value.ilog10() as usize+1}
}
#[derive(Default)]
pub struct PhysicalBatch {
    pub events:Vec<u8>,pub assignments:Vec<u8>,pub event_lines:usize,pub assignment_lines:usize,
    pub sequence_start:BigUint,commits:Vec<Json>,pub error:Option<RuntimeError>,
    commit_items_bytes:usize,
    first:Option<Json>,last:Option<Json>,
    first_bytes:usize,last_bytes:usize,
}
impl PhysicalBatch {
    pub fn new(sequence_start:BigUint)->Self { Self{sequence_start,..Self::default()} }
    pub fn records(&self)->usize { self.event_lines+self.assignment_lines*2 }
    pub fn bytes_bound(&self)->usize {
        // Error payloads are uncommon and publicly mutable; retain their full calculation.
        let header_bytes=if self.error.is_some() {
            serde_json::to_vec(&self.header("horizon",usize::MAX,&[])).expect("physical frame header").len()
        } else {
            static EMPTY_HEADER_BYTES:OnceLock<usize>=OnceLock::new();
            let empty=*EMPTY_HEADER_BYTES.get_or_init(|| {
                serde_json::to_vec(&Self::default().header("horizon",usize::MAX,&[])).expect("physical frame header").len()
            });
            // Replace five one-digit counters, one hex digit and two four-byte nulls.
            let fixed=empty-14;
            let sequence_bytes=usize::try_from(self.sequence_start.bits().saturating_add(3)/4).unwrap_or(usize::MAX).max(1);
            let first_bytes=if self.first.is_some() {self.first_bytes} else {4};
            let last_bytes=if self.last.is_some() {self.last_bytes} else {4};
            fixed.saturating_add(decimal_bytes(self.event_lines))
                .saturating_add(decimal_bytes(self.events.len()))
                .saturating_add(decimal_bytes(self.assignment_lines).saturating_mul(2))
                .saturating_add(decimal_bytes(self.assignments.len()))
                .saturating_add(sequence_bytes).saturating_add(first_bytes).saturating_add(last_bytes)
        };
        4usize.saturating_add(header_bytes).saturating_add(self.commit_items_bytes)
            .saturating_add(self.events.len()).saturating_add(self.assignments.len())
    }
    /// One interpreter step emits at most one event or assignment/commit pair.
    /// Reserve both coordinate widths also for changes to first/last header keys.
    pub fn step_coordinate_bytes(nominal:&PhysicalTime,effective:&PhysicalTime,id:&str)->usize {
        let decimal=time_json(nominal).len().saturating_add(time_json(effective).len());
        let wire=serde_json::to_vec(&[nominal.to_wire(),effective.to_wire()]).unwrap().len();
        decimal.saturating_add(wire).saturating_mul(8)
            .saturating_add(quoted(id).len().saturating_mul(4))
    }
    pub fn event(&mut self,e:&PhysicalEvent) {
        #[cfg(test)] renderer_called(1);
        let line=format!("{{\"delta\":{},\"effective_time\":{},\"event_id\":{},\"insertion_sequence\":{},\"nominal_time\":{},\"phase\":{}}}\n",
            e.delta,time_json(e.time()),quoted(&e.id),e.sequence,time_json(&e.nominal_time),quoted(e.phase.name()));
        self.events.extend(line.as_bytes());self.event_lines+=1;
        let coordinate=json!([e.nominal_time.to_wire(),e.time().to_wire(),e.delta.to_str_radix(16),e.phase.name(),e.sequence.to_str_radix(16)]);
        let coordinate_bytes=serde_json::to_vec(&coordinate).expect("physical coordinates").len();
        if self.first.is_none(){self.first=Some(coordinate.clone());self.first_bytes=coordinate_bytes;}
        self.last=Some(coordinate);self.last_bytes=coordinate_bytes;
    }
    #[allow(clippy::too_many_arguments)]
    pub fn assignment(&mut self,target:&str,value:Value,pid:&str,sid:&str,bridge:Option<&str>,e:&PhysicalEvent,sequence:&BigUint,watched:bool) {
        #[cfg(test)] renderer_called(2);
        let mut line=String::from("{");
        if let Some(id)=bridge {line.push_str(&format!("\"bridge_id\":{},",quoted(id)));}
        line.push_str(&format!("\"delta\":{},\"effective_time\":{},\"nominal_time\":{},\"process_id\":{},\"statement_id\":{},\"target\":{},\"time\":{},\"value\":{}}}\n",
            e.delta,time_json(e.time()),time_json(&e.nominal_time),quoted(pid),quoted(sid),quoted(target),time_json(e.time()),number(value)));
        self.assignments.extend(line.as_bytes());self.assignment_lines+=1;
        if watched { self.push_commit(json!({"target":target,"value":value.wire(),"time":e.time().to_wire(),"nominal_time":e.nominal_time.to_wire(),"sequence":sequence.to_str_radix(16),"delta":e.delta.to_str_radix(16),"phase":e.phase.name(),"process_id":pid,"statement_id":sid,"bridge_id":bridge,"insertion_sequence":e.sequence.to_str_radix(16)})); }
    }
    pub(super) fn push_commit(&mut self,commit:Json) {
        let bytes=serde_json::to_vec(&commit).expect("physical commit JSON").len();
        if !self.commits.is_empty() { self.commit_items_bytes=self.commit_items_bytes.saturating_add(1); }
        self.commit_items_bytes=self.commit_items_bytes.saturating_add(bytes);
        self.commits.push(commit);
    }
    fn header(&self,status:&str,completed:usize,commits:&[Json])->Json {
        json!({"protocol":4,"status":status,"completed_dispatches":completed,
            "event_lines":self.event_lines,"event_bytes":self.events.len(),"assignment_lines":self.assignment_lines,
            "assignment_bytes":self.assignments.len(),"commit_count":self.assignment_lines,"sequence_start":self.sequence_start.to_str_radix(16),
            "first_event":self.first,"last_event":self.last,"commits":commits,
            "error":self.error.as_ref().map(|e|json!({"category":e.category,"message":e.message,"span_index":e.span_index}))})
    }
    pub fn frame(&self,status:&str,completed:usize)->Vec<u8> {
        #[cfg(test)] renderer_called(0);
        let header=self.header(status,completed,&self.commits);
        let header=serde_json::to_vec(&header).unwrap();
        let mut bytes=(header.len() as u32).to_le_bytes().to_vec();bytes.extend(header);bytes.extend(&self.events);bytes.extend(&self.assignments);bytes
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn incremental_commit_size_matches_the_complete_json_array() {
        let mut batch=PhysicalBatch::new(BigUint::from(123u32));
        let mut expected=2usize;
        for index in 0..4096usize {
            let commit=json!({"index":index,"escaped":"quote\\\" and λ","value":[index,index+1]});
            let size=serde_json::to_vec(&commit).unwrap().len();
            expected=expected.saturating_add(size+usize::from(index>0));
            batch.push_commit(commit);
            assert_eq!(batch.commit_items_bytes.saturating_add(2),expected,"commit {index}");
        }
    }

    #[test]
    fn incremental_frame_bound_matches_the_existing_conservative_frame_size() {
        let mut batch=PhysicalBatch::new(BigUint::from(123u32));
        for index in 0..512usize {
            batch.events.extend_from_slice(format!("event-{index}\n").as_bytes());
            batch.event_lines+=1;
            batch.assignments.extend_from_slice(format!("assignment-{index}\n").as_bytes());
            batch.assignment_lines+=1;
            batch.push_commit(json!({"index":index,"physical_time":{"numerator":index,"denominator":1000000000}}));
        }
        assert_eq!(batch.bytes_bound(),batch.frame("horizon",usize::MAX).len());
        assert!(batch.bytes_bound()>=batch.frame("empty",1).len());
    }
}

#[cfg(test)]
mod external_bound_tests {
    use super::*;
    use crate::physical_inputs::ExternalRecord;

    #[test]
    fn external_records_keep_the_full_frame_within_the_reported_bound() {
        let mut batch=PhysicalBatch::new(BigUint::from(0u32));
        for index in 0..32u32 {
            let record=ExternalRecord {
                target:format!("input_{index}"),value:Value::Integer(1),
                pid:"bridge:sample".into(),sid:"sampled-real".into(),bridge:"sample".into(),
                event:None,time:PhysicalTime::zero(),sequence:BigUint::from(index),baseline:false,watched:true,
            };
            record.emit(&mut batch);
            assert_eq!(batch.bytes_bound(),batch.frame("horizon",usize::MAX).len());
        }
    }
}

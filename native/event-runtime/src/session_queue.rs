// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Queue facade used by the single integer/physical process interpreter.
use crate::{physical_time::PhysicalTime, physical_queue::{PhysicalQueue, PhysicalEvent}, queue::{Queue, Event, Phase}, values::RuntimeError};
use num_bigint::BigUint;
use num_traits::Zero;

#[derive(Clone)]
pub struct PhysicalConfig {
    pub period: PhysicalTime,
    pub horizon: PhysicalTime,
    pub tolerance: PhysicalTime,
    pub limit: BigUint,
}
pub enum SessionQueue {
    Integer(Queue),
    Physical { queue: PhysicalQueue, config: PhysicalConfig, boundary: PhysicalTime },
}
// Physical metadata stays on the physical queue; integer coordinates never define its order.
fn event(e: &PhysicalEvent) -> Event {
    Event { tick: BigUint::zero(), delta:e.delta.clone(), phase:e.phase,
        sequence:e.sequence.clone(), id:e.id.clone() }
}
impl SessionQueue {
    pub fn peek(&self) -> Option<Event> {
        match self { Self::Integer(q)=>q.peek().cloned(), Self::Physical{queue,..}=>queue.peek().map(event) }
    }
    pub fn physical_event(&self) -> Option<&PhysicalEvent> {
        match self { Self::Integer(_)=>None, Self::Physical{queue,..}=>queue.current.as_ref() }
    }
    pub fn physical_step_coordinate_bytes(&self,running:bool)->usize {
        match self {
            Self::Integer(_)=>0,
            Self::Physical{queue,boundary,..}=>{
                let event=if running {queue.current.as_ref()} else {queue.peek()};
                event.map_or(0,|e|crate::physical_output::PhysicalBatch::step_coordinate_bytes(
                    &e.nominal_time,boundary,&e.id))
            }
        }
    }
    pub fn physical_config(&self) -> Option<&PhysicalConfig> {
        match self { Self::Integer(_)=>None, Self::Physical{config,..}=>Some(config) }
    }
    pub fn next_physical_time(&self) -> Option<PhysicalTime> {
        match self { Self::Integer(_)=>None, Self::Physical{queue,..}=>queue.peek_next_time().cloned() }
    }
    pub fn pop(&mut self) -> Result<Option<Event>,RuntimeError> {
        match self { Self::Integer(q)=>q.pop(), Self::Physical{queue,config,boundary}=>
            Ok(queue.pop_at(boundary,&config.tolerance,&config.horizon)?.as_ref().map(event)) }
    }
    pub fn schedule_next_delta(&mut self,id:String,phase:Phase) -> Result<(),RuntimeError> {
        match self { Self::Integer(q)=>{q.schedule_next_delta(id,phase)?;}, Self::Physical{queue,..}=>{queue.schedule_next_delta(id,phase)?;} }
        Ok(())
    }
    pub fn schedule_delay(&mut self,id:String,base:&Event,ticks:BigUint,phase:Phase,bucket:bool) -> Result<(),RuntimeError> {
        match self {
            Self::Integer(q)=>{q.schedule(id,&base.tick+ticks,phase)?;},
            Self::Physical{queue,config,..}=>{
                if bucket && ticks.is_zero() { queue.schedule_current_bucket(id,phase)?; }
                else {
                    let time=queue.current.as_ref().ok_or_else(||RuntimeError::new("missing physical execution context",0))?.time().add(&config.period.mul_ticks(&ticks));
                    queue.schedule(id,time,phase)?;
                }
            }
        }
        Ok(())
    }
    pub fn is_due(&self,horizon:&BigUint) -> bool {
        match self {
            Self::Integer(q)=>q.peek().is_some_and(|e| &e.tick<=horizon),
            Self::Physical{queue,config,boundary}=>queue.peek_next_time().is_some_and(|t| t<=&config.horizon && t<=&boundary.add(&config.tolerance)),
        }
    }
    pub fn set_boundary(&mut self,time:PhysicalTime) -> Result<(),RuntimeError> {
        match self {
            Self::Physical{config,boundary,..} if time>=*boundary && time<=config.horizon => {*boundary=time;Ok(())},
            _=>Err(RuntimeError::new("physical boundary is invalid or outside horizon",0))
        }
    }
}

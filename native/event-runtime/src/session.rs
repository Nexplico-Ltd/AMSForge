// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use crate::edges::Edges;
use crate::physical_delivery::{PhysicalCommit,PhysicalObserver,NativeUpdate,DrainState};
use crate::{session_queue::{SessionQueue, PhysicalConfig}, physical_queue::PhysicalQueue, physical_time::PhysicalTime, physical_output::PhysicalBatch};
use crate::{
    program::{natural_hex, Program},
    output::{Batch, Templates},
    queue::{Event, Phase, Queue},
    transfer::NativeBatch,
    values::{self, wire_int, RuntimeError, Value},
};
use num_bigint::BigUint;
use num_traits::Zero;
use serde_json::{json, Value as Json};
use std::collections::{HashMap, HashSet, VecDeque};
use crate::physical_inputs::{self,ExternalUpdate,ExternalRecord,CrossMonitor,CrossOwned,ElectricalProof};

#[derive(Clone)]
struct Frame {
    block: usize,
    index: usize,
}
#[derive(Clone)]
struct Pending {
    process: String,
    statement: String,
    target: usize,
    value: Value,
    span: usize,
}
/// Most records one `step` can add (an assignment line and its commit).
const MAX_STEP_RECORDS: usize = 2;
struct Execution {
    event: Event,
    process: Option<usize>,
    update: Option<Pending>,
}
pub struct Session {
    pub program: Program,
    pub state: Vec<Value>,
    pub terminal: bool,
    queue: SessionQueue,
    physical_batch: PhysicalBatch,
    physical_loop_start: Vec<PhysicalTime>,
    external: HashSet<usize>,
    monitors: HashMap<String,CrossMonitor>,
    cross_pending: HashMap<String,String>,
    cross_seen: HashSet<(String,BigUint)>,
    external_output: VecDeque<ExternalRecord>,
    defer_external: bool,
    current_physical_time: PhysicalTime,
    baselines_closed: bool,
    frames: Vec<Vec<Frame>>,
    pending: HashMap<String, Pending>,
    processes: HashMap<String, usize>,
    case_labels: HashMap<String, Vec<Option<Vec<i32>>>>,
    running: Option<Execution>,
    batch: Batch,
    templates: Templates,
    /// Declarations whose commits are delivered as tuples; `None` delivers every commit.
    watched: Option<Vec<bool>>,
    has_watched: bool,
    last_tick: BigUint,
    horizon: Option<BigUint>,
    loop_start: Vec<BigUint>,
    commit_sequence: BigUint,
    update_sequence: BigUint,
    edges: Edges,
    #[cfg(feature = "bench")]
    pub quiet: bool,
}
/// Evaluates case labels depth-first in source order, matching the Python reference.
fn prepare_case_labels(
    block: usize,
    program: &Program,
    state: &[Value],
    out: &mut HashMap<String, Vec<Option<Vec<i32>>>>,
) -> Result<(), RuntimeError> {
    for s in &program.blocks[block] {
        if let Some(b) = s.then_block {
            prepare_case_labels(b, program, state, out)?;
        }
        if let Some(b) = s.else_block {
            prepare_case_labels(b, program, state, out)?;
        }
        if let Some(items) = &s.items {
            let mut seen = HashSet::new();
            let mut prepared = Vec::new();
            for item in items {
                if let Some(labels) = &item.labels {
                    let mut values = Vec::new();
                    for e in labels {
                        let n = match values::evaluate(*e, state, program)? {
                            Value::Integer(n) => n,
                            _ => {
                                return Err(RuntimeError::new(
                                    "case label must be integer",
                                    program.expressions[*e].span,
                                ))
                            }
                        };
                        if !seen.insert(n) {
                            return Err(RuntimeError::new(
                                "duplicate case label",
                                program.expressions[*e].span,
                            ));
                        }
                        values.push(n);
                    }
                    prepared.push(Some(values));
                } else {
                    prepared.push(None);
                }
                prepare_case_labels(item.block, program, state, out)?;
            }
            out.insert(s.id.clone(), prepared);
        }
    }
    Ok(())
}
impl Session {
    pub fn new(program: Program, limit: BigUint) -> Result<Self, RuntimeError> {
        let templates = Templates::canonical(&program);
        Self::with_output(program, limit, templates, None)
    }
    pub fn with_output(
        program: Program,
        limit: BigUint,
        templates: Templates,
        watched: Option<&[String]>,
    ) -> Result<Self, RuntimeError> {
        let watched = match watched {
            None => None,
            Some(names) => {
                let mut flags = vec![false; program.declarations.len()];
                for name in names {
                    match program.declarations.iter().position(|d| &d.name == name) {
                        Some(i) => flags[i] = true,
                        None => {
                            return Err(RuntimeError {
                                category: "program".into(),
                                message: format!("unknown watched target {name}"),
                                span_index: 0,
                                has_source_span:false,
                            })
                        }
                    }
                }
                Some(flags)
            }
        };
        if limit.is_zero() {
            return Err(RuntimeError::new(
                "max_events_per_tick must be a positive integer",
                0,
            ));
        }
        let state = values::initialize(&program)?;
        let mut queue = Queue::new(limit);
        let mut frames = Vec::new();
        let mut processes = HashMap::new();
        for (i, p) in program.processes.iter().enumerate() {
            frames.push(if !p.triggers.is_empty() || p.kind=="cross" {
                Vec::new()
            } else {
                vec![Frame {
                    block: p.block,
                    index: 0,
                }]
            });
            processes.insert(p.id.clone(), i);
            if p.triggers.is_empty() && p.kind!="cross" {
                queue.schedule(p.id.clone(), BigUint::zero(), Phase::Active)?;
            }
        }
        let mut case_labels = HashMap::new();
        for process in &program.processes {
            prepare_case_labels(process.block, &program, &state, &mut case_labels)?;
        }
        let edges = Edges::new(&program, &state)?;
        let n = program.processes.len();
        Ok(Self {
            program,
            state,
            queue: SessionQueue::Integer(queue),
            physical_batch: PhysicalBatch::default(),
            physical_loop_start: vec![PhysicalTime::zero(); n],
            external:HashSet::new(),monitors:HashMap::new(),cross_pending:HashMap::new(),cross_seen:HashSet::new(),
            external_output:VecDeque::new(),defer_external:false,current_physical_time:PhysicalTime::zero(),baselines_closed:false,
            frames,
            pending: HashMap::new(),
            processes,
            case_labels,
            running: None,
            batch: Batch::default(),
            templates,
            has_watched: watched.as_ref().map_or(true, |flags| flags.iter().any(|v| *v)),
            watched,
            terminal: false,
            last_tick: BigUint::zero(),
            horizon: None,
            loop_start: vec![BigUint::zero(); n],
            commit_sequence: BigUint::zero(),
            update_sequence: BigUint::zero(),
            edges,
            #[cfg(feature = "bench")]
            quiet: false,
        })
    }
    /// Benchmark helper: run to the horizon and discard all output records.
    /// Returns (completed dispatches, discarded records).
    #[cfg(feature = "bench")]
    pub fn bench_discard(&mut self, horizon: BigUint) -> Result<(usize, usize), RuntimeError> {
        let (mut completed, mut records) = (0usize, 0usize);
        loop {
            match self.step(&horizon)? {
                None => return Ok((completed, records)),
                Some(done) => completed += usize::from(done),
            }
            records += self.batch.records();
            self.batch = Batch::default();
        }
    }
    pub fn with_physical(program: Program, config: PhysicalConfig, watched: Option<&[String]>) -> Result<Self,RuntimeError> {
        if config.period.is_zero() {return Err(RuntimeError::new("tick period must be positive",0));}
        let templates=Templates::canonical(&program);
        let mut session=Self::with_output(program,config.limit.clone(),templates,watched)?;
        let mut queue=PhysicalQueue::new(config.limit.clone())?;
        for p in &session.program.processes {
            if p.triggers.is_empty() && p.kind!="cross" {queue.schedule(p.id.clone(),PhysicalTime::zero(),Phase::Active)?;}
        }
        session.queue=SessionQueue::Physical{queue,config,boundary:PhysicalTime::zero()};
        Ok(session)
    }
    pub fn next_physical_time(&self)->Option<PhysicalTime> {
        if self.running.is_some() {self.queue.physical_event().map(|e|e.nominal_time.clone())}
        else {self.queue.next_physical_time()}
    }
    pub fn drain_at(&mut self,time:PhysicalTime,max_dispatches:usize,max_records:usize,max_bytes:usize)->Result<NativeBatch,RuntimeError> {
        self.check_boundary(&time)?;
        if !self.external_output.is_empty() || self.running.is_some() && time!=self.current_physical_time {
            return Err(RuntimeError::new("physical output has not been drained",0));
        }
        self.queue.set_boundary(time.clone())?;
        self.current_physical_time=time;
        self.baselines_closed=true;
        self.advance(BigUint::zero(),max_dispatches,max_records,max_bytes)
    }

    fn check_boundary(&self,time:&PhysicalTime)->Result<(),RuntimeError> {
        if self.terminal{return Err(RuntimeError::new("event session is terminal",0));}
        match self.queue.physical_config() {
            Some(c) if time>=&self.current_physical_time && time<=&c.horizon=>Ok(()),
            _=>Err(RuntimeError::new("physical boundary is invalid or outside horizon",0))
        }
    }
    fn check_output_drained(&self)->Result<(),RuntimeError> {
        if self.running.is_some() || !self.external_output.is_empty() {Err(RuntimeError::new("physical output has not been drained",0))}else{Ok(())}
    }
    pub fn physical_cross_monitors(&self)->Vec<&CrossMonitor> {self.monitors.values().collect()}
    pub fn physical_external_symbols(&self)->Vec<&str> {self.program.declarations.iter().enumerate().filter(|(i,_)|self.external.contains(i)).map(|(_,d)|d.name.as_str()).collect()}
    pub fn physical_policy(&self)->Option<&PhysicalConfig> {self.queue.physical_config()}
    pub fn physical_time(&self)->PhysicalTime {self.current_physical_time.clone()}
    pub fn configure_inputs(&mut self,external:&[String],monitors:Vec<CrossMonitor>,owned:Vec<CrossOwned>,proofs:Vec<ElectricalProof>)->Result<(),RuntimeError> {
        let fail=|message:&str,span|RuntimeError::new(message,span);
        let mut indices=HashSet::new();
        for name in external {
            let i=self.program.declarations.iter().position(|d|&d.name==name).ok_or_else(||fail("unregistered external input",0))?;
            let d=&self.program.declarations[i];
            if !indices.insert(i)||d.kind!="variable"||d.initializer.is_some()||self.program.schema=="1.7"&&d.value_type!="integer" {
                return Err(fail("invalid external input ownership",d.span));
            }
            if self.program.blocks.iter().flatten().any(|s|s.target==Some(i)){return Err(fail("external input has a source-process writer",d.span));}
        }
        let mut electrical=HashSet::new();let mut electrical_ids=HashSet::new();
        for p in &proofs {
            if p.name.is_empty()||p.id.is_empty()||!electrical.insert(p.name.clone())||!electrical_ids.insert(p.id.clone())||p.value_type!="real"||p.domain!="analog"||!matches!(p.kind.as_str(),"port"|"electrical")||p.span>=self.program.spans||self.program.declarations.iter().any(|d|d.name==p.name||d.id==p.id) {
                return Err(fail("invalid cross electrical proof",p.span));
            }
        }
        let mut checked=HashMap::new();let mut bodies=HashSet::new();
        for m in monitors {
            let p=self.program.processes.iter().find(|p|p.id==m.body_id).ok_or_else(||fail("invalid source cross body",m.span))?;
            if m.id.is_empty()||checked.contains_key(&m.id)||!bodies.insert(m.body_id.clone())||p.kind!="cross"||m.span>=self.program.spans||!(-1..=1).contains(&m.direction)||!electrical.contains(&m.node)||!matches!(physical_inputs::value(&m.threshold,m.span)?,Value::Real(_))||m.aliases.iter().collect::<HashSet<_>>().len()!=m.aliases.len() {
                return Err(fail("invalid source cross descriptor",m.span));
            }
            checked.insert(m.id.clone(),m);
        }
        if self.program.schema=="1.12" && checked.is_empty() || self.program.schema!="1.12" && (!checked.is_empty()||!owned.is_empty()||!proofs.is_empty()) {
            return Err(fail("invalid source cross schema",0));
        }
        for p in &self.program.processes {
            if p.kind=="cross"&&!bodies.contains(&p.id){return Err(fail("missing source cross descriptor",p.span));}
        }
        let mut states=Vec::new();let mut names=HashSet::new();let mut owners=HashMap::new();
        for s in owned {
            let i=self.program.declarations.iter().position(|d|d.name==s.symbol).ok_or_else(||fail("invalid source cross state",s.span))?;
            let d=&self.program.declarations[i];let value=physical_inputs::value(&s.initial,s.span)?;
            if !names.insert(i)||indices.contains(&i)||!bodies.contains(&s.body_id)||s.span>=self.program.spans||d.kind!="variable"||!matches!((d.value_type.as_str(),value),("integer",Value::Integer(_))|("real",Value::Real(_))) {
                return Err(fail("invalid source cross state ownership",s.span));
            }
            if d.initializer.is_some() {if self.state[i]!=value{return Err(fail("cross initialization mismatch",s.span));}}
            else if !match value {Value::Integer(v)=>v==0,Value::Real(v)=>v==0.0,_=>false}{return Err(fail("cross default initialization mismatch",s.span));}
            owners.insert(i,s.body_id.clone());
            states.push((i,value));
        }
        // Validate every cross body recursively: no timing control or NBA can enter it.
        fn body(program:&Program,block:usize)->bool {
            program.blocks[block].iter().all(|s|match s.op.as_str(){"assign"=>true,"if"=>body(program,s.then_block.unwrap())&&body(program,s.else_block.unwrap()),"case"=>s.items.as_ref().unwrap().iter().all(|i|body(program,i.block)),_=>false})
        }
        if self.program.processes.iter().any(|p|p.kind=="cross"&&!body(&self.program,p.block)){return Err(fail("invalid source cross body",0));}
        fn writes(program:&Program,block:usize,out:&mut Vec<usize>) {
            for s in &program.blocks[block] {
                if let Some(target)=s.target {out.push(target);}
                for b in [s.then_block,s.else_block].into_iter().flatten(){writes(program,b,out);}
                for item in s.items.as_deref().unwrap_or(&[]){writes(program,item.block,out);}
            }
        }
        for process in &self.program.processes {
            let mut targets=Vec::new();writes(&self.program,process.block,&mut targets);
            for target in targets {
                if (process.kind=="cross"||owners.contains_key(&target))&&owners.get(&target)!=Some(&process.id) {
                    return Err(fail("invalid source cross state writer",process.span));
                }
            }
        }
        if !checked.is_empty()&&!self.queue.physical_config().unwrap().tolerance.is_zero(){return Err(fail("source cross requires zero grouping",0));}
        self.external=indices;self.monitors=checked;
        for (i,value) in states {self.state[i]=value;}
        self.edges=Edges::new(&self.program,&self.state)?;
        Ok(())
    }
    fn validated_update(&self,target:&str,span:usize,real:bool,value:impl FnOnce()->Result<Value,RuntimeError>)->Result<(usize,Value),RuntimeError> {
        if span>=self.program.spans {return Err(RuntimeError::new("invalid external source span",0));}
        let i=self.program.declarations.iter().position(|d|d.name==target).ok_or_else(||RuntimeError::new("unregistered external input",span))?;
        if !self.external.contains(&i){return Err(RuntimeError::new("unregistered external input",span));}
        let value=value()?;
        if real {
            if self.program.declarations[i].value_type!="real" || !matches!(value,Value::Real(v) if v.is_finite()) {return Err(RuntimeError::new("unregistered or invalid real sample",span));}
        } else if !matches!(value,Value::Integer(0|1)) {return Err(RuntimeError::new(format!("external input {target} must be binary 0 or 1"),span));}
        Ok((i,value))
    }
    fn validated_updates(&self,updates:&[ExternalUpdate],real:bool)->Result<Vec<(usize,Value)>,RuntimeError> {
        updates.iter().map(|u|self.validated_update(&u.symbol,u.span,real,||physical_inputs::value(&u.value,u.span))).collect()
    }
    fn validated_native_updates(&self,updates:&[NativeUpdate],real:bool)->Result<Vec<(usize,Value)>,RuntimeError> {
        updates.iter().map(|u|self.validated_update(&u.target,u.span_index,real,||Ok(u.value))).collect()
    }
    fn native_result<T>(&mut self,result:Result<T,RuntimeError>)->Result<T,RuntimeError> {
        if result.is_err(){self.terminal=true;self.running=None;}
        result
    }
    pub fn initialize_native(&mut self,update:NativeUpdate,observer:&mut dyn PhysicalObserver)->Result<(),RuntimeError> {
        self.check_boundary(&PhysicalTime::zero())?;self.check_output_drained()?;
        if self.baselines_closed{return Err(RuntimeError::new("external baseline must precede physical dispatch",update.span_index));}
        let values=self.validated_native_updates(std::slice::from_ref(&update),false)?;
        let (i,value)=values[0];self.state[i]=value;
        let commit=PhysicalCommit::external(&update,PhysicalTime::zero(),self.commit_sequence.clone(),true);
        self.commit_sequence+=1u32;
        let result=observer.commit(&commit);self.native_result(result)
    }
    pub fn sample_native_batch(&mut self,updates:Vec<NativeUpdate>,time:PhysicalTime,observer:&mut dyn PhysicalObserver)->Result<(),RuntimeError> {
        self.check_boundary(&time)?;self.check_output_drained()?;
        let values=self.validated_native_updates(&updates,true)?;
        let result=(||{
            for (u,(i,value)) in updates.iter().zip(values) {
                self.state[i]=value;
                let commit=PhysicalCommit::external(u,time.clone(),self.commit_sequence.clone(),false);
                self.commit_sequence+=1u32;observer.commit(&commit)?;
            }
            self.current_physical_time=time;Ok(())
        })();self.native_result(result)
    }
    pub fn commit_native_batch(&mut self,updates:Vec<NativeUpdate>,time:PhysicalTime,observer:&mut dyn PhysicalObserver)->Result<(),RuntimeError> {
        self.check_boundary(&time)?;self.check_output_drained()?;
        let values=self.validated_native_updates(&updates,false)?;
        let result=(|| {
            self.current_physical_time=time.clone();self.baselines_closed=true;
            let event=match &mut self.queue {SessionQueue::Physical{queue,..} if !updates.is_empty()=>Some(queue.prepare_external_commit(time)?),_=>None};
            let mut sink=Some(observer);
            for (u,(i,value)) in updates.iter().zip(values) {
                let e=event.as_ref().unwrap();let proxy=Event{tick:BigUint::zero(),delta:e.delta.clone(),phase:e.phase,sequence:e.sequence.clone(),id:e.id.clone()};
                let id=format!("bridge:{}",u.bridge_id);
                self.commit(i,value,&id,&id,u.span_index,&proxy,Some(&u.bridge_id),&mut sink)?;
            }
            Ok(())
        })();self.native_result(result)
    }
    pub fn drain_native_at(&mut self,time:PhysicalTime,max_dispatches:usize,observer:&mut dyn PhysicalObserver)->Result<DrainState,RuntimeError> {
        self.check_boundary(&time)?;
        if max_dispatches==0{return Err(RuntimeError::new("batch limits must be positive",0));}
        if !self.external_output.is_empty() || self.running.is_some() && time!=self.current_physical_time {return Err(RuntimeError::new("physical output has not been drained",0));}
        self.queue.set_boundary(time.clone())?;self.current_physical_time=time.clone();self.baselines_closed=true;
        let result=(||{
            let mut sink=Some(observer);let mut completed=0;
            while completed<max_dispatches {
                match self.step(&BigUint::zero(),&mut sink)? {None=>break,Some(true)=>completed+=1,Some(false)=>()}
            }
            let at_horizon=self.queue.physical_config().is_some_and(|c|c.horizon==time) && self.running.is_none() && !self.queue.is_due(&BigUint::zero());
            Ok(DrainState{completed_dispatches:completed,at_horizon,empty:self.running.is_none()&&self.queue.peek().is_none()})
        })();self.native_result(result)
    }
    pub fn initialize_external(&mut self,u:ExternalUpdate)->Result<(),RuntimeError> {
        self.check_boundary(&PhysicalTime::zero())?;self.check_output_drained()?;
        if self.baselines_closed{return Err(RuntimeError::new("external baseline must precede physical dispatch",u.span));}
        let values=self.validated_updates(std::slice::from_ref(&u),false)?;
        let (i,value)=values[0];self.state[i]=value;
        self.external_output.push_back(ExternalRecord{target:u.symbol,value,pid:format!("bridge:{}",u.bridge_id),sid:"baseline".into(),bridge:u.bridge_id,event:None,time:PhysicalTime::zero(),sequence:self.commit_sequence.clone(),baseline:true,watched:self.watched.as_ref().map_or(true,|w|w[i])});
        self.commit_sequence+=1u32;Ok(())
    }
    pub fn commit_external_batch(&mut self,updates:Vec<ExternalUpdate>,time:PhysicalTime)->Result<(),RuntimeError> {
        self.check_boundary(&time)?;self.check_output_drained()?;
        let values=self.validated_updates(&updates,false)?;
        self.current_physical_time=time.clone();self.baselines_closed=true;
        let event=match &mut self.queue {SessionQueue::Physical{queue,..} if !updates.is_empty()=>Some(queue.prepare_external_commit(time)?),_=>None};
        self.defer_external=true;
        let result=(||{for (u,(i,value)) in updates.into_iter().zip(values) {
            let e=event.as_ref().unwrap();let proxy=Event{tick:BigUint::zero(),delta:e.delta.clone(),phase:e.phase,sequence:e.sequence.clone(),id:e.id.clone()};
            let id=format!("bridge:{}",u.bridge_id);self.commit(i,value,&id,&id,u.span,&proxy,Some(&u.bridge_id),&mut None)?;
        } Ok(())})();
        self.defer_external=false;if result.is_err(){self.terminal=true;}result
    }
    pub fn commit_sampled_real(&mut self,updates:Vec<ExternalUpdate>,time:PhysicalTime)->Result<(),RuntimeError> {
        self.check_boundary(&time)?;self.check_output_drained()?;let values=self.validated_updates(&updates,true)?;
        for (u,(i,value)) in updates.into_iter().zip(values){self.state[i]=value;
            self.external_output.push_back(ExternalRecord{target:u.symbol,value,pid:format!("bridge:{}",u.bridge_id),sid:"sampled-real".into(),bridge:u.bridge_id,event:None,time:time.clone(),sequence:self.commit_sequence.clone(),baseline:false,watched:self.watched.as_ref().map_or(true,|w|w[i])});self.commit_sequence+=1u32;
        }
        self.current_physical_time=time;Ok(())
    }
    pub fn activate_cross(&mut self,body:&str,time:PhysicalTime,monitor:&str,observation:BigUint)->Result<(),RuntimeError> {
        self.check_boundary(&time)?;self.check_output_drained()?;
        let span=self.monitors.get(monitor).map_or(0,|m|m.span);
        if time.is_zero()||observation.is_zero()||!self.monitors.get(monitor).is_some_and(|m|m.body_id==body){return Err(RuntimeError::new("invalid source cross activation",span));}
        let key=(monitor.into(),observation.clone());if self.cross_seen.contains(&key){return Err(RuntimeError::new("duplicate source cross activation",span));}
        let id=format!("cross:{}:{}:{}",monitor.chars().count(),monitor,observation);
        match &mut self.queue {SessionQueue::Physical{queue,..}=>{queue.schedule(id.clone(),time,Phase::Active)?;},_=>unreachable!()}
        self.cross_pending.insert(id,body.into());self.cross_seen.insert(key);Ok(())
    }
    pub fn read_output(&mut self,max_records:usize,max_bytes:usize)->Result<NativeBatch,RuntimeError> {
        if self.terminal{return Err(RuntimeError::new("event session is terminal",0));}
        if max_records==0||max_bytes==0{return Err(RuntimeError::new("batch limits must be positive",0));}
        let sequence=self.external_output.front().map_or_else(||self.commit_sequence.clone(),|r|r.sequence.clone());
        let mut batch=PhysicalBatch::new(sequence);
        while let Some(record)=self.external_output.front() {
            let mut next=PhysicalBatch::new(record.sequence.clone());record.emit(&mut next);
            if batch.records()>0&&(batch.records()+next.records()>max_records||batch.bytes_bound()+next.bytes_bound()>max_bytes){break;}
            self.external_output.pop_front().unwrap().emit(&mut batch);
        }
        let status=if self.external_output.is_empty(){"empty"}else{"batch"};
        Ok(NativeBatch{bytes:batch.frame(status,0),status:status.into(),completed_dispatches:0})
    }

    pub fn next_time(&self) -> Option<BigUint> {
        self.running
            .as_ref()
            .map(|e| e.event.tick.clone())
            .or_else(|| self.queue.peek().map(|e| e.tick.clone()))
    }
    pub fn snapshot(&self) -> Json {
        json!({"module":self.program.name,"tick":wire_int(&self.last_tick),"horizon":self.horizon.as_ref().map(wire_int),"terminal":self.terminal,"state":values::state_wire(&self.program,&self.state)})
    }
    pub fn close(&mut self) {
        self.terminal = true;
        self.batch = Batch::default();
        self.running = None;
    }
    #[inline(always)]
    fn quiet_output(&self) -> bool {
        #[cfg(feature = "bench")]
        {
            self.quiet
        }
        #[cfg(not(feature = "bench"))]
        {
            false
        }
    }
    fn event_record(&mut self, e: &Event, observer:&mut Option<&mut dyn PhysicalObserver>) -> Result<(), RuntimeError> {
        if self.quiet_output() {
            return Ok(());
        }
        if let Some(physical)=self.queue.physical_event() {if let Some(sink)=observer.as_mut(){sink.event(physical)}else{self.physical_batch.event(physical);Ok(())}}
        else { self.batch.event(&self.templates, e) }
    }
    fn commit(
        &mut self,
        target: usize,
        value: Value,
        pid: &str,
        sid: &str,
        span: usize,
        event: &Event,
        bridge: Option<&str>,
        observer:&mut Option<&mut dyn PhysicalObserver>,
    ) -> Result<(), RuntimeError> {
        self.edges
            .validate_value(target, value, span, &self.program)?;
        let old = self.state[target];
        self.state[target] = value;
        if !self.quiet_output() {
            if let Some(physical)=self.queue.physical_event() {
                let watched=self.watched.as_ref().map_or(true,|flags|flags[target]);
                if let Some(sink)=observer.as_mut() {
                    sink.commit(&PhysicalCommit::dispatched(&self.program.declarations[target].name,value,pid,sid,bridge,physical,&self.commit_sequence,span))?;
                } else if self.defer_external {
                    self.external_output.push_back(ExternalRecord{target:self.program.declarations[target].name.clone(),value,pid:pid.into(),sid:sid.into(),bridge:bridge.unwrap_or("").into(),event:Some(physical.clone()),time:physical.time().clone(),sequence:self.commit_sequence.clone(),baseline:false,watched});
                } else {self.physical_batch.assignment(&self.program.declarations[target].name,value,pid,sid,bridge,physical,&self.commit_sequence,watched);}
            } else {
            self.batch
                .assignment(&self.templates, sid, pid, target, value, event)?;
            let watched = match &self.watched {
                Some(flags) if !flags[target] => None,
                _ => Some(self.program.declarations[target].name.as_str()),
            };
            self.batch
                .commit(watched, self.templates.commit_static_bytes(sid), value, &self.commit_sequence, pid, sid, event);
            }
        }
        self.commit_sequence += 1u32;
        for i in self.edges.commit(target, old, value, &self.program) {
            if event.phase == Phase::Nba && self.queue.physical_config().is_some() {
                self.queue.schedule_next_delta(self.program.processes[i].id.clone(),Phase::Active)?;
            } else {
                self.queue.schedule_delay(self.program.processes[i].id.clone(),event,BigUint::zero(),Phase::Active,true)?;
            }
        }
        Ok(())
    }
    fn pending_span(&self, e: &Event) -> usize {
        if let Some(p) = self.pending.get(&e.id) {
            return p.span;
        }
        let body=self.cross_pending.get(&e.id).unwrap_or(&e.id);
        let i = self.processes[body];
        if matches!(self.program.schema.as_str(), "1.3" | "1.4" | "1.5" | "1.6" | "1.7") {
            for f in self.frames[i].iter().rev() {
                if let Some(s) = self.program.blocks[f.block].get(f.index) {
                    return s.span;
                }
            }
        }
        self.program.processes[i].span
    }
    fn step(&mut self, horizon: &BigUint, observer:&mut Option<&mut dyn PhysicalObserver>) -> Result<Option<bool>, RuntimeError> {
        if self.running.is_none() {
            if !self.queue.is_due(horizon) { return Ok(None); }
            let next = self.queue.peek().expect("due event");
            let e = self
                .queue
                .pop()
                .map_err(|mut error| {
                    error.span_index = self.pending_span(&next);
                    error
                })?
                .unwrap();
            self.last_tick = e.tick.clone();
            self.event_record(&e,observer)?;
            let update = self.pending.remove(&e.id);
            let process = if update.is_none() {
                let body=self.cross_pending.remove(&e.id);
                let i=self.processes[body.as_ref().unwrap_or(&e.id)];
                if body.is_some() {self.frames[i]=vec![Frame{block:self.program.processes[i].block,index:0}];}
                Some(i)
            } else {
                None
            };
            if let Some(i) = process {
                if !self.program.processes[i].triggers.is_empty()
                    && self.edges.start(i)
                    && self.frames[i].is_empty()
                {
                    self.frames[i].push(Frame {
                        block: self.program.processes[i].block,
                        index: 0,
                    });
                }
            }
            self.running = Some(Execution {
                event: e,
                process,
                update,
            });
            return Ok(Some(false));
        }
        let execution = self.running.take().unwrap();
        let e = &execution.event;
        if let Some(update) = execution.update {
            self.commit(
                update.target,
                update.value,
                &update.process,
                &update.statement,
                update.span,
                e,
                None,
                observer,
            )?;
            return Ok(Some(true));
        }
        let i = execution.process.unwrap();
        loop {
            while self.frames[i]
                .last()
                .is_some_and(|f| f.index >= self.program.blocks[f.block].len())
            {
                self.frames[i].pop();
            }
            if self.frames[i].is_empty() {
                if self.program.processes[i].kind != "always" {
                    return Ok(Some(true));
                }
                if !self.program.processes[i].triggers.is_empty() {
                    if self.edges.finish(i) {
                        self.queue.schedule_next_delta(
                            self.program.processes[i].id.clone(),
                            Phase::Active,
                        )?;
                    }
                    return Ok(Some(true));
                }
                if matches!(self.program.schema.as_str(), "1.10" | "1.11" | "1.12") {
                    let no_progress = if let Some(physical)=self.queue.physical_event() {
                        physical.time() <= &self.physical_loop_start[i]
                    } else {e.tick <= self.loop_start[i]};
                    if no_progress {
                        return Err(RuntimeError::new(
                            "always iteration requires positive time progress",
                            self.program.processes[i].span,
                        ));
                    }
                    self.loop_start[i] = e.tick.clone();
                    if let Some(physical)=self.queue.physical_event() {self.physical_loop_start[i]=physical.time().clone();}
                }
                self.frames[i].push(Frame {
                    block: self.program.processes[i].block,
                    index: 0,
                });
            }
            let f = self.frames[i].last_mut().unwrap();
            let s = self.program.blocks[f.block][f.index].clone();
            f.index += 1;
            match s.op.as_str() {
                "delay" | "computed_delay" => {
                    let ticks = if s.op == "computed_delay" {
                        crate::timing::evaluate_ticks(s.ticks_expr.unwrap(), &self.state, &self.program)?
                    } else { natural_hex(s.ticks.as_ref().unwrap()).unwrap() };
                    if ticks.is_zero() {
                        self.queue.schedule_next_delta(
                            self.program.processes[i].id.clone(),
                            Phase::Active,
                        )?;
                    } else {
                        self.queue.schedule_delay(self.program.processes[i].id.clone(),e,ticks,Phase::Active,false)?;
                    }
                    return Ok(Some(true));
                }
                "if" => {
                    let b = if values::condition(s.value.unwrap(), &self.state, &self.program)? {
                        s.then_block.unwrap()
                    } else {
                        s.else_block.unwrap()
                    };
                    self.frames[i].push(Frame { block: b, index: 0 });
                }
                "case" => {
                    let v =
                        values::evaluate(s.value.unwrap(), &self.state, &self.program)?.number();
                    let items = s.items.as_ref().unwrap();
                    let mut selected = None;
                    let mut default = None;
                    for (item, labels) in items.iter().zip(&self.case_labels[&s.id]) {
                        match labels {
                            None => default = Some(item.block),
                            Some(labels) if labels.iter().any(|n| *n as f64 == v) => {
                                selected = Some(item.block);
                                break;
                            }
                            _ => {}
                        }
                    }
                    if let Some(b) = selected.or(default) {
                        self.frames[i].push(Frame { block: b, index: 0 });
                    }
                }
                "assign" | "nba" | "delayed_update" => {
                    let expr = s.value.unwrap();
                    let target = s.target.unwrap();
                    let value = values::convert(
                        values::evaluate(expr, &self.state, &self.program)?,
                        &self.program.declarations[target].value_type,
                        self.program.expressions[expr].span,
                    )?;
                    if s.op == "delayed_update" {
                        let ticks = crate::timing::evaluate_ticks(s.ticks_expr.unwrap(), &self.state, &self.program)?;
                        let id = format!("captured:{}", self.update_sequence);
                        self.update_sequence += 1u32;
                        self.queue.schedule_delay(id.clone(),e,ticks,Phase::Nba,true)?;
                        self.pending.insert(id, Pending {
                            process: self.program.processes[i].id.clone(), statement: s.id,
                            target, value, span: s.span,
                        });
                    } else if s.op == "nba" {
                        self.queue.schedule_delay(s.id.clone(),e,BigUint::zero(),Phase::Nba,true)?;
                        self.pending.insert(
                            s.id.clone(),
                            Pending {
                                process: self.program.processes[i].id.clone(),
                                statement: s.id,
                                target,
                                value,
                                span: s.span,
                            },
                        );
                    } else {
                        self.commit(target, value, &e.id, &s.id, s.span, e, None, observer)?;
                    }
                    self.running = Some(execution);
                    return Ok(Some(false));
                }
                _ => unreachable!(),
            }
        }
    }
    pub fn advance(
        &mut self,
        horizon: BigUint,
        max_dispatches: usize,
        max_records: usize,
        max_bytes: usize,
    ) -> Result<NativeBatch, RuntimeError> {
        if self.terminal {
            return Err(RuntimeError::new("event session is terminal", 0));
        }
        if max_dispatches == 0 || max_records == 0 || max_bytes == 0 {
            return Err(RuntimeError::new("batch limits must be positive", 0));
        }
        let physical=self.queue.physical_config().is_some();
        if !physical && self.horizon.as_ref().is_some_and(|old| &horizon < old) {
            return Err(RuntimeError::new(
                "event session horizon cannot move backwards",
                0,
            ));
        }
        if !physical {self.horizon = Some(horizon.clone());}
        self.batch = Batch::new(self.commit_sequence.clone());
        self.physical_batch=PhysicalBatch::new(self.commit_sequence.clone());
        let mut completed = 0;
        let status;
        loop {
            let pending=self.queue.peek();
            let next_step_bytes = self.running.as_ref().map(|r| &r.event)
                .or(pending.as_ref())
                .map_or(0, |event| self.templates.step_bytes_bound(event, &self.commit_sequence, self.has_watched))
                .saturating_add(self.queue.physical_step_coordinate_bytes(self.running.is_some()));
            let records=if physical {self.physical_batch.records()} else {self.batch.records()};
            let bytes=if physical {self.physical_batch.bytes_bound()} else {self.batch.frame_bytes_bound()};
            if completed >= max_dispatches
                || (records > 0
                    && (records + MAX_STEP_RECORDS > max_records
                        || bytes.saturating_add(next_step_bytes) > max_bytes))
            {
                status = "batch";
                break;
            }
            match self.step(&horizon,&mut None) {
                Ok(None) => {
                    status = if self.queue.peek().is_none() {
                        "empty"
                    } else {
                        "horizon"
                    };
                    break;
                }
                Ok(Some(true)) => completed += 1,
                Ok(Some(false)) => {}
                Err(error) => {
                    if physical {self.physical_batch.error=Some(error);} else {self.batch.error = Some(error);}
                    self.terminal = true;
                    self.running = None;
                    status = "error";
                    break;
                }
            }
        }
        let bytes = if physical {self.physical_batch.frame(status,completed)} else {self.batch.frame(status, completed)};
        Ok(NativeBatch {
            bytes,
            status: status.into(),
            completed_dispatches: completed,
        })
    }
}

pub fn protected<T>(
    session: &mut Session,
    operation: impl FnOnce(&mut Session) -> Result<T, RuntimeError>,
) -> Result<T, RuntimeError> {
    match std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| operation(session))) {
        Ok(result) => result,
        Err(_) => {
            session.close();
            Err(RuntimeError {
                category: "engine".into(),
                message: "Rust event engine panicked".into(),
                span_index: 0,
                has_source_span:false,
            })
        }
    }
}

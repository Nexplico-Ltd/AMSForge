// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
mod common;
use amsforge_rust_runtime::{
    physical_delivery::{NativeUpdate, PhysicalCommit, PhysicalObserver},
    physical_inputs::ExternalUpdate,
    physical_queue::PhysicalEvent,
    physical_time::PhysicalTime,
    program::Program,
    session::Session,
    session_queue::PhysicalConfig,
    values::{RuntimeError, Value},
};
use num_bigint::BigUint;
use serde_json::{json, Value as Json};
fn t(n: u32) -> PhysicalTime {
    PhysicalTime::new(n.into(), 1u32.into()).unwrap()
}
fn session(period: PhysicalTime) -> Session {
    let stmt = |id: &str,
                op: &str,
                target: Option<usize>,
                value: Option<usize>,
                ticks: Option<&str>| json!({"id":id,"op":op,"span":0,"origin":null,"target":target,"value":value,"ticks":ticks,"ticks_expr":null,"then_block":null,"else_block":null,"items":null});
    let declarations:Vec<_>=[("clk","integer"),("out","integer"),("held","real")].iter().enumerate().map(|(i,(n,v))|json!({"id":format!("d{i}"),"name":n,"kind":"variable","value_type":v,"span":0,"initializer":null,"origin":null})).collect();
    let expressions:Vec<_>=(1..=3).map(|i|json!({"id":format!("e{i}"),"kind":"literal","value_type":"integer","span":0,"operands":[],"literal":{"$integer":format!("{i:x}")},"symbol":null,"operator":null,"origin":null})).collect();
    let p=Program::parse(&serde_json::to_vec(&json!({"protocol":4,"schema":"1.10","name":"m","spans":1,"declarations":declarations,"expressions":expressions,
        "blocks":[[stmt("a","assign",Some(1),Some(0),None),stmt("b","nba",Some(1),Some(1),None),stmt("d","delay",None,None,Some("1")),stmt("c","assign",Some(1),Some(2),None)],
                  [stmt("edge-a","assign",Some(1),Some(0),None),stmt("edge-b","nba",Some(1),Some(1),None)]],
        "processes":[{"id":"initial","kind":"initial","block":0,"span":0,"origin":null,"triggers":[]},{"id":"edge","kind":"always","block":1,"span":0,"origin":null,"triggers":[{"edge":"posedge","symbol":0,"span":0}]}]})).unwrap()).unwrap();
    let mut s = Session::with_physical(
        p,
        PhysicalConfig {
            period: period.clone(),
            horizon: period.mul_ticks(&2u32.into()),
            tolerance: t(0),
            limit: 100u32.into(),
        },
        None,
    )
    .unwrap();
    s.configure_inputs(&["clk".into(), "held".into()], vec![], vec![], vec![])
        .unwrap();
    s
}
#[derive(Default)]
struct Observer {
    events: Vec<Json>,
    commits: Vec<Json>,
    order: Vec<String>,
}
fn commit_json(c: &PhysicalCommit) -> Json {
    json!({"target":c.target,"value":c.value.wire(),"time":c.effective_time.to_wire(),"nominal_time":c.nominal_time.as_ref().map(PhysicalTime::to_wire),"sequence":c.sequence.to_str_radix(16),"delta":c.delta.as_ref().map(|n|n.to_str_radix(16)),"phase":c.phase.map(|p|p.name()),"process_id":c.process_id,"statement_id":c.statement_id,"bridge_id":c.bridge_id,"insertion_sequence":c.insertion_sequence.as_ref().map(|n|n.to_str_radix(16))})
}
impl PhysicalObserver for Observer {
    fn event(&mut self, e: &PhysicalEvent) -> Result<(), RuntimeError> {
        self.order.push(format!("event:{}", e.id));
        self.events.push(json!({"delta":e.delta.to_str_radix(16),"effective_time":e.time().to_wire(),"event_id":e.id,"insertion_sequence":e.sequence.to_str_radix(16),"nominal_time":e.nominal_time.to_wire(),"phase":e.phase.name()}));
        Ok(())
    }
    fn commit(&mut self, c: &PhysicalCommit) -> Result<(), RuntimeError> {
        assert_eq!(c.span_index, 0);
        self.order.push(format!("commit:{}", c.sequence));
        self.commits.push(commit_json(c));
        Ok(())
    }
}
fn update(target: &str, value: Value) -> NativeUpdate {
    NativeUpdate {
        target: target.into(),
        value,
        bridge_id: "bridge".into(),
        span_index: 0,
    }
}
fn external(target: &str, value: Value) -> ExternalUpdate {
    ExternalUpdate {
        symbol: target.into(),
        value: value.wire(),
        bridge_id: "bridge".into(),
        span: 0,
    }
}
fn collect(s: &mut Session, time: PhysicalTime, events: &mut Vec<Json>, commits: &mut Vec<Json>) {
    loop {
        let b = s.drain_at(time.clone(), 1, 6, 8192).unwrap();
        let d = common::decode(&b.bytes);
        events.extend(d.events);
        commits.extend(d.header["commits"].as_array().unwrap().iter().cloned());
        if b.status != "batch" {
            break;
        }
    }
}
#[test]
fn typed_delivery_matches_framed_delivery() {
    let mut framed = session(t(1));
    let mut native = session(t(1));
    let mut observer = Observer::default();
    let mut events = Vec::new();
    let mut commits = Vec::new();
    framed
        .initialize_external(external("clk", Value::Integer(0)))
        .unwrap();
    native
        .initialize_native(update("clk", Value::Integer(0)), &mut observer)
        .unwrap();
    commits.extend(
        common::decode(&framed.read_output(100, 8192).unwrap().bytes).header["commits"]
            .as_array()
            .unwrap()
            .iter()
            .cloned(),
    );
    for time in [t(0), t(1), t(2)] {
        let value = Value::Real(-0.0);
        framed
            .commit_sampled_real(vec![external("held", value)], time.clone())
            .unwrap();
        native
            .sample_native_batch(vec![update("held", value)], time.clone(), &mut observer)
            .unwrap();
        commits.extend(
            common::decode(&framed.read_output(100, 8192).unwrap().bytes).header["commits"]
                .as_array()
                .unwrap()
                .iter()
                .cloned(),
        );
        if time == t(1) {
            framed
                .commit_external_batch(vec![external("clk", Value::Integer(1))], time.clone())
                .unwrap();
            native
                .commit_native_batch(
                    vec![update("clk", Value::Integer(1))],
                    time.clone(),
                    &mut observer,
                )
                .unwrap();
            commits.extend(
                common::decode(&framed.read_output(100, 8192).unwrap().bytes).header["commits"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .cloned(),
            );
        }
        collect(&mut framed, time.clone(), &mut events, &mut commits);
        loop {
            let state = native
                .drain_native_at(time.clone(), 1, &mut observer)
                .unwrap();
            assert!(state.completed_dispatches <= 1);
            if state.completed_dispatches == 0 {
                break;
            }
        }
    }
    let normalized:Vec<_>=events.iter().map(|e| {
        let time=|key:&str|PhysicalTime::new(e[key]["numerator"].as_u64().unwrap().into(),e[key]["denominator"].as_u64().unwrap().into()).unwrap().to_wire();
        json!({"delta":format!("{:x}",e["delta"].as_u64().unwrap()),"effective_time":time("effective_time"),"event_id":e["event_id"],"insertion_sequence":format!("{:x}",e["insertion_sequence"].as_u64().unwrap()),"nominal_time":time("nominal_time"),"phase":e["phase"]})
    }).collect();
    assert_eq!(observer.events, normalized);
    assert_eq!(observer.commits, commits);
    assert_eq!(native.snapshot(), framed.snapshot());
    assert!(observer
        .commits
        .iter()
        .any(|c| c["phase"] == "nonblocking-update"));
}
#[test]
fn late_invalid_typed_update_is_atomic() {
    let mut s = session(t(1));
    let mut o = Observer::default();
    s.initialize_native(update("clk", Value::Integer(0)), &mut o)
        .unwrap();
    let before = s.snapshot();
    let count = o.commits.len();
    assert!(s
        .commit_native_batch(
            vec![
                update("clk", Value::Integer(1)),
                update("clk", Value::Integer(2))
            ],
            t(0),
            &mut o
        )
        .is_err());
    assert_eq!(s.snapshot(), before);
    assert_eq!(o.commits.len(), count);
    assert!(s
        .sample_native_batch(
            vec![
                update("held", Value::Real(1.0)),
                update("held", Value::Real(f64::NAN))
            ],
            t(0),
            &mut o
        )
        .is_err());
    assert_eq!(s.snapshot(), before);
    assert_eq!(o.commits.len(), count);
}
#[test]
fn observer_failure_terminates_session() {
    struct Fail;
    impl PhysicalObserver for Fail {
        fn event(&mut self, _: &PhysicalEvent) -> Result<(), RuntimeError> {
            Err(RuntimeError::new("sink failure", 0))
        }
        fn commit(&mut self, _: &PhysicalCommit) -> Result<(), RuntimeError> {
            Err(RuntimeError::new("sink failure", 0))
        }
    }
    for baseline in [false, true] {
        let mut s = session(t(1));
        let result = if baseline {
            s.initialize_native(update("clk", Value::Integer(0)), &mut Fail)
        } else {
            s.drain_native_at(t(0), 1, &mut Fail).map(|_| ())
        };
        assert_eq!(result.unwrap_err().message, "sink failure");
        assert!(s.terminal);
        assert!(s
            .drain_native_at(t(0), 1, &mut Observer::default())
            .is_err());
    }
}
#[test]
fn native_delivery_does_not_build_physical_frames() {
    let denominator = (BigUint::from(1u32) << 4096usize) + BigUint::from(1u32);
    let period = PhysicalTime::new(1u32.into(), denominator).unwrap();
    let mut s = session(period.clone());
    let mut o = Observer::default();
    let mut state = s.drain_native_at(t(0), 100, &mut o).unwrap();
    assert!(!state.at_horizon);
    let until = period.mul_ticks(&2u32.into());
    state = s.drain_native_at(until, 100, &mut o).unwrap();
    assert!(state.at_horizon && state.empty);
    assert_eq!(o.commits.last().unwrap()["value"], json!({"$integer":"3"}));
    assert_eq!(
        o.commits.last().unwrap()["nominal_time"],
        json!(period.to_wire())
    );
}

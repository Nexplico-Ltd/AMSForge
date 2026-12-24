// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use amsforge_cosim_worker::{
    contracts::{A2DNotification, AnalogAdapter, AnalogArrival, D2AUpdate, SampledReal},
    coordinator::Coordinator,
    error::WorkerError,
};
use amsforge_rust_runtime::{physical_program::create_session, physical_time::PhysicalTime};
use serde_json::{json, Value};
use std::collections::VecDeque;
struct Adapter {
    pending: VecDeque<AnalogArrival>,
    feedback: bool,
    bit: i32,
    mode: String,
    baselines: Vec<A2DNotification>,
}
impl AnalogAdapter for Adapter {
    fn initialize(&mut self) -> Result<AnalogArrival, WorkerError> {
        if self.mode == "missing_baseline" {
            self.baselines.clear();
        }
        if self.mode == "duplicate_baseline" {
            self.baselines.extend(self.baselines.clone());
        }
        if self.mode == "nonbinary_baseline" {
            self.baselines[0].value = 2;
        }
        Ok(AnalogArrival {
            time: PhysicalTime::zero(),
            notifications: self.baselines.clone(),
            cross_notifications: vec![],
        })
    }
    fn advance(&mut self, limit: &PhysicalTime) -> Result<AnalogArrival, WorkerError> {
        if self.mode == "unchanged_same_time" {
            return Ok(AnalogArrival {
                time: PhysicalTime::zero(),
                notifications: vec![A2DNotification {
                    bridge_id: "sense".into(),
                    value: 0,
                }],
                cross_notifications: vec![],
            });
        }
        if self.pending.front().is_some_and(|a| a.time <= *limit) {
            return Ok(self.pending.pop_front().unwrap());
        }
        Ok(AnalogArrival {
            time: limit.clone(),
            notifications: vec![],
            cross_notifications: vec![],
        })
    }
    fn apply_updates(&mut self, _: &PhysicalTime, _: &[D2AUpdate]) -> Result<(), WorkerError> {
        Ok(())
    }
    fn reevaluate(&mut self, t: &PhysicalTime) -> Result<AnalogArrival, WorkerError> {
        if self.mode == "reevaluate_time" {
            return Ok(AnalogArrival {
                time: t.add(&PhysicalTime::new(1u32.into(), 1u32.into()).unwrap()),
                notifications: vec![],
                cross_notifications: vec![],
            });
        }
        let notifications = if self.feedback {
            self.bit = 1 - self.bit;
            vec![A2DNotification {
                bridge_id: "sense".into(),
                value: self.bit,
            }]
        } else {
            vec![]
        };
        Ok(AnalogArrival {
            time: t.clone(),
            notifications,
            cross_notifications: vec![],
        })
    }
    fn sample_at(&mut self, _: &PhysicalTime) -> Result<Vec<SampledReal>, WorkerError> {
        Ok(vec![])
    }
}
mod runtime_capture;
use runtime_capture::Capture;
#[test]
#[ignore = "requires the mandatory Python differential launcher"]
fn prepared_reference_scenario() {
    let v: Value = serde_json::from_slice(
        &std::fs::read(std::env::var("AMSFORGE_NATIVE_COORDINATOR_SCENARIO").unwrap()).unwrap(),
    )
    .unwrap();
    let time =
        |v: &Value| PhysicalTime::from_wire(serde_json::from_value(v.clone()).unwrap()).unwrap();
    let adapter = Adapter {
        pending: v["crossings"]
            .as_array()
            .unwrap()
            .iter()
            .map(|a| AnalogArrival {
                time: time(&a["time"]),
                notifications: a["notifications"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .map(|n| A2DNotification {
                        bridge_id: n[0].as_str().unwrap().into(),
                        value: n[1].as_i64().unwrap() as i32,
                    })
                    .collect(),
                cross_notifications: vec![],
            })
            .collect(),
        feedback: v["feedback"].as_bool().unwrap(),
        bit: 0,
        mode: v["mode"].as_str().unwrap().into(),
        baselines: v["bindings"]["a2d"]
            .as_array()
            .unwrap()
            .iter()
            .map(|b| A2DNotification {
                bridge_id: b["id"].as_str().unwrap().into(),
                value: 0,
            })
            .collect(),
    };
    let session = create_session(&serde_json::to_vec(&v["program"]).unwrap(), None).unwrap();
    let mut c = Coordinator::new(
        serde_json::from_value(v["policy"].clone()).unwrap(),
        serde_json::from_value(v["bindings"].clone()).unwrap(),
        session,
        adapter,
    )
    .unwrap()
    .with_source_spans(serde_json::from_value(v["spans"].clone()).unwrap())
    .unwrap();
    let requested: Vec<_> = v["requested"]
        .as_array()
        .unwrap()
        .iter()
        .map(time)
        .map(Ok)
        .collect();
    c.set_requested(Box::new(requested.into_iter())).unwrap();
    let mut output = Capture::default();
    let failure = c.run(&mut output).err();
    let failed = failure.is_some();
    let failure=failure.map(|e|json!({"message":e.message,"time":e.time.map(|t|t.to_wire()),"iteration":e.iteration.map(|i|json!({"$integer":format!("{i:x}")})),"bridge_ids":e.bridge_ids,"span":e.span.map(|s|json!({"path":s.path,"start":{"offset":s.start.offset,"line":s.start.line,"column":s.start.column},"end":{"offset":s.end.offset,"line":s.end.line,"column":s.end.column}}))}));
    let state = c
        .state()
        .into_iter()
        .map(|(s, v)| (s, v.wire()))
        .collect::<serde_json::Map<_, _>>();
    let result = json!({"state":state,"events":output.events,"commits":output.commits,"transfers":output.transfers,"sync":output.sync,"captures":output.captures,"failed":failed,"error":failure});
    std::fs::write(
        std::env::var("AMSFORGE_NATIVE_COORDINATOR_CAPTURE").unwrap(),
        serde_json::to_vec(&result).unwrap(),
    )
    .unwrap();
}

// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use amsforge_cosim_worker::{
    contracts::{AnalogArrival, CrossNotification},
    cross::{validate_notifications, CrossHistory},
    policy::{CrossBinding, Position, Scalar, SourceSpan},
};
use amsforge_rust_runtime::{physical_time::PhysicalTime, values::Value};
fn binding() -> CrossBinding {
    CrossBinding {
        id: "c0".into(),
        body_id: "pc".into(),
        direction: Scalar::Integer(0.into()),
        span: SourceSpan {
            path: "cross.vams".into(),
            start: Position {
                offset: 0,
                line: 1,
                column: 1,
            },
            end: Position {
                offset: 1,
                line: 1,
                column: 2,
            },
        },
    }
}
#[test]
fn zero_plateau_preserves_strict_side() {
    let mut h = CrossHistory::initialize(Value::Real(-1.0)).unwrap();
    for v in [-0.0, 0.0, -0.0] {
        assert_eq!(h.accept(Value::Real(v), 0).unwrap(), None);
    }
    assert_eq!(h.accept(Value::Real(1.0), 0).unwrap(), Some(1));
    assert_eq!(h.accept(Value::Real(0.0), 0).unwrap(), None);
    assert_eq!(h.accept(Value::Real(-1.0), 0).unwrap(), Some(-1));
}
#[test]
fn initial_zero_departure_does_not_fire() {
    let mut h = CrossHistory::initialize(Value::Real(-0.0)).unwrap();
    assert_eq!(h.accept(Value::Real(1.0), 1).unwrap(), None);
    assert_eq!(h.accept(Value::Real(-1.0), 1).unwrap(), None);
    assert_eq!(h.accept(Value::Real(1.0), 1).unwrap(), Some(1));
}
#[test]
fn invalid_observation_does_not_mutate_history() {
    for v in [
        Value::Uninitialized,
        Value::Real(f64::NAN),
        Value::Real(f64::INFINITY),
    ] {
        assert!(CrossHistory::initialize(v).is_err());
    }
    let mut h = CrossHistory::initialize(Value::Integer(-1)).unwrap();
    assert!(h.accept(Value::Real(f64::NAN), 0).is_err());
    assert!(h.accept(Value::Real(1.0), 2).is_err());
    assert_eq!(h.accept(Value::Integer(1), 0).unwrap(), Some(1));
}
#[test]
fn notification_batch_is_validated_before_source_ordering() {
    let b = binding();
    let mut second = b.clone();
    second.id = "c1".into();
    second.body_id = "pc1".into();
    let n = |id: &str, obs: u32| CrossNotification {
        monitor_id: id.into(),
        direction: 1,
        observation_id: obs.into(),
    };
    let mut a = AnalogArrival {
        time: PhysicalTime::new(1u32.into(), 1u32.into()).unwrap(),
        notifications: vec![],
        cross_notifications: vec![n("c1", 1), n("c0", 1)],
    };
    assert_eq!(
        validate_notifications(&a, &[b.clone(), second])
            .unwrap()
            .iter()
            .map(|n| n.monitor_id.as_str())
            .collect::<Vec<_>>(),
        ["c0", "c1"]
    );
    for notes in [
        vec![n("c0", 1), n("c0", 1)],
        vec![n("unknown", 1)],
        vec![n("c0", 0)],
    ] {
        a.cross_notifications = notes;
        assert!(validate_notifications(&a, &[b.clone()]).is_err());
    }
    a.time = PhysicalTime::zero();
    a.cross_notifications = vec![n("c0", 1)];
    assert!(validate_notifications(&a, &[b]).is_err());
}

mod runtime_capture;
mod tape {
    use super::runtime_capture::{scalar, Capture};
    use amsforge_cosim_worker::{
        contracts::{
            A2DNotification, AnalogAdapter, AnalogArrival, CrossNotification, D2AUpdate,
            SampledReal,
        },
        coordinator::Coordinator,
        error::WorkerError,
    };
    use amsforge_rust_runtime::{physical_program::create_session, physical_time::PhysicalTime};
    use num_bigint::BigUint;
    use serde_json::{json, Value as J};
    use std::collections::VecDeque;
    fn time(v: &J) -> PhysicalTime {
        PhysicalTime::from_wire(serde_json::from_value(v.clone()).unwrap()).unwrap()
    }
    fn arrival(v: &J) -> AnalogArrival {
        AnalogArrival {
            time: time(&v["time"]),
            notifications: v["notifications"]
                .as_array()
                .unwrap()
                .iter()
                .map(|n| A2DNotification {
                    bridge_id: n[0].as_str().unwrap().into(),
                    value: n[1].as_i64().unwrap() as i32,
                })
                .collect(),
            cross_notifications: v["cross_notifications"]
                .as_array()
                .unwrap()
                .iter()
                .map(|n| CrossNotification {
                    monitor_id: n[0].as_str().unwrap().into(),
                    direction: n[1].as_i64().unwrap() as i8,
                    observation_id: BigUint::parse_bytes(n[2].as_str().unwrap().as_bytes(), 16)
                        .unwrap(),
                })
                .collect(),
        }
    }
    struct Tape {
        rows: VecDeque<J>,
    }
    impl Tape {
        fn take(&mut self, op: &str, t: Option<&PhysicalTime>) -> J {
            let row = self
                .rows
                .pop_front()
                .expect("unexpected native adapter transaction");
            assert_eq!(row["operation"], op);
            if let Some(t) = t {
                assert_eq!(row["time"], json!(t.to_wire()));
            }
            row
        }
    }
    impl AnalogAdapter for Tape {
        fn initialize(&mut self) -> Result<AnalogArrival, WorkerError> {
            Ok(arrival(&self.take("initialize", None)["result"]))
        }
        fn advance(&mut self, t: &PhysicalTime) -> Result<AnalogArrival, WorkerError> {
            Ok(arrival(&self.take("advance", Some(t))["result"]))
        }
        fn reevaluate(&mut self, t: &PhysicalTime) -> Result<AnalogArrival, WorkerError> {
            Ok(arrival(&self.take("reevaluate", Some(t))["result"]))
        }
        fn apply_updates(
            &mut self,
            t: &PhysicalTime,
            updates: &[D2AUpdate],
        ) -> Result<(), WorkerError> {
            let row = self.take("apply", Some(t));
            assert_eq!(row["updates"],json!(updates.iter().map(|u|json!({"bridge_id":u.bridge_id,"channel":u.channel,"value":scalar(&u.value)})).collect::<Vec<_>>()));
            Ok(())
        }
        fn sample_at(&mut self, t: &PhysicalTime) -> Result<Vec<SampledReal>, WorkerError> {
            Ok(self.take("sample", Some(t))["result"]
                .as_array()
                .unwrap()
                .iter()
                .map(|s| SampledReal {
                    bridge_id: s[0].as_str().unwrap().into(),
                    value: f64::from_bits(u64::from_str_radix(s[1].as_str().unwrap(), 16).unwrap()),
                })
                .collect())
        }
    }
    pub fn run() {
        let v: J = serde_json::from_slice(
            &std::fs::read(std::env::var("AMSFORGE_NATIVE_CROSS_SCENARIO").unwrap()).unwrap(),
        )
        .unwrap();
        let session = create_session(&serde_json::to_vec(&v["program"]).unwrap(), None).unwrap();
        let adapter = Tape {
            rows: v["tape"].as_array().unwrap().clone().into(),
        };
        let mut c = Coordinator::new(
            serde_json::from_value(v["policy"].clone()).unwrap(),
            serde_json::from_value(v["bindings"].clone()).unwrap(),
            session,
            adapter,
        )
        .unwrap()
        .with_source_spans(serde_json::from_value(v["spans"].clone()).unwrap())
        .unwrap();
        let mut output = Capture::default();
        let failure = c.run(&mut output).err();
        assert!(
            c.adapter.rows.is_empty(),
            "missing native adapter transactions"
        );
        let failed = failure.is_some();
        let failure=failure.map(|e|json!({"message":e.message,"time":e.time.map(|t|t.to_wire()),"iteration":e.iteration.map(|i|json!({"$integer":format!("{i:x}")})),"bridge_ids":e.bridge_ids,"span":e.span.map(|s|json!({"path":s.path,"start":{"offset":s.start.offset,"line":s.start.line,"column":s.start.column},"end":{"offset":s.end.offset,"line":s.end.line,"column":s.end.column}}))}));
        let state = c
            .state()
            .into_iter()
            .map(|(s, v)| (s, v.wire()))
            .collect::<serde_json::Map<_, _>>();
        let result = json!({"state":state,"events":output.events,"commits":output.commits,"transfers":output.transfers,"sync":output.sync,"captures":output.captures,"failed":failed,"error":failure});
        std::fs::write(
            std::env::var("AMSFORGE_NATIVE_CROSS_CAPTURE").unwrap(),
            serde_json::to_vec(&result).unwrap(),
        )
        .unwrap();
    }
}
#[test]
#[ignore = "requires reference transactions from the mandatory Python launcher"]
fn prepared_cross_tape() {
    tape::run()
}

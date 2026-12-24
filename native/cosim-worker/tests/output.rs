// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use amsforge_cosim_worker::{
    contracts::{AcceptedObservation, AnalogObserver, RunSummary},
    output::{
        canonical::{self, CanonicalValue as C, TraceRecord},
        traces::TraceWriter,
        OutputHandle, OutputSpec, WorkerOutputs,
    },
};
use amsforge_rust_runtime::{
    physical_delivery::PhysicalCommit, physical_time::PhysicalTime, queue::Phase, values::Value,
};
use num_bigint::BigUint;
use std::{
    fs::OpenOptions,
    path::PathBuf,
    sync::atomic::{AtomicU64, Ordering},
};
static NEXT: AtomicU64 = AtomicU64::new(0);
struct Directory(PathBuf);
impl Directory {
    fn new() -> Self {
        let p = std::env::temp_dir().join(format!(
            "amsforge-output-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&p).unwrap();
        Self(p)
    }
}
impl Drop for Directory {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
fn time(n: u32, d: u32) -> PhysicalTime {
    PhysicalTime::new(n.into(), d.into()).unwrap()
}
fn commit() -> PhysicalCommit {
    PhysicalCommit {
        target: "caf\u{e9}".into(),
        value: Value::Real(-0.0),
        effective_time: time(1, 3),
        nominal_time: Some(time(1, 4)),
        sequence: 9u32.into(),
        delta: Some(2u32.into()),
        phase: Some(Phase::Nba),
        process_id: "p0".into(),
        statement_id: "s0".into(),
        bridge_id: Some("drive".into()),
        insertion_sequence: Some(7u32.into()),
        span_index: 0,
    }
}
#[test]
fn unicode_and_negative_zero_are_preserved() {
    let node = C::Object(vec![
        ("z", C::Real(-0.0)),
        ("a", C::Text("caf\u{e9}\u{1f600}\u{7f}\n\"\\")),
    ]);
    assert_eq!(
        canonical::render(&node, false).unwrap(),
        "{\"a\":\"café😀\u{7f}\\n\\\"\\\\\",\"z\":-0.0}".as_bytes()
    );
    assert_eq!(
        canonical::render(&node, true).unwrap(),
        br#"{"a":"caf\u00e9\ud83d\ude00\u007f\n\"\\","z":-0.0}"#
    );
}
#[test]
fn trace_buffers_are_bounded() {
    let d = Directory::new();
    let mut w = TraceWriter::create(&d.0.join("trace.ndjson")).unwrap();
    let message = "x".repeat(1000);
    for _ in 0..5000 {
        w.write_record(&TraceRecord::Message(&message)).unwrap();
        assert!(w.buffered_records() < 1024);
        assert!(w.buffered_bytes() <= 1048576);
    }
    w.write_record(&TraceRecord::Message(&"q".repeat(2 * 1048576)))
        .unwrap();
    assert_eq!(w.buffered_bytes(), 0);
    w.finish().unwrap();
    assert!(w.write_record(&TraceRecord::Message("late")).is_err());
}
#[test]
fn disk_full_or_fsync_failure_has_no_success_record() {
    let d = Directory::new();
    for device in ["/dev/full", "/dev/null"] {
        let f = OpenOptions::new().write(true).open(device).unwrap();
        let mut w = TraceWriter::from_file(f).unwrap();
        w.write_record(&TraceRecord::Message("staged")).unwrap();
        assert!(w.finish().is_err());
        assert!(w.finish().is_err());
        assert!(!d.0.join("terminal.json").exists());
    }
}
#[test]
fn commit_and_trace_share_one_coordinate() {
    let c = commit();
    let bytes = canonical::trace(&TraceRecord::Assignment(&c)).unwrap();
    let row: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
    assert_eq!(
        row["time"],
        serde_json::json!({"numerator":1,"denominator":3})
    );
    assert_eq!(row["effective_time"], row["time"]);
    assert_eq!(
        row["nominal_time"],
        serde_json::json!({"numerator":1,"denominator":4})
    );
    assert_eq!(row["delta"], 2);
    assert!(bytes.windows(4).any(|w| w == b"-0.0"));
}
#[test]
fn reentrant_output_borrow_is_rejected() {
    let d = Directory::new();
    let handle = OutputHandle::new(
        WorkerOutputs::create(
            &d.0,
            OutputSpec {
                module: "m".into(),
                sampled_targets: vec![],
                control_voltage_key: None,
                source_cross: false,
            },
        )
        .unwrap(),
    );
    let mut nested = handle.clone();
    assert!(handle.with(|_| nested.message("reentrant")).is_err());
}
#[test]
#[ignore = "requires the mandatory Python byte-oracle launcher"]
fn canonical_rows_match_python_bytes() {
    let root = PathBuf::from(std::env::var("AMSFORGE_NATIVE_OUTPUT_CAPTURE").unwrap());
    let mut w = TraceWriter::create(&root.join("messages.ndjson")).unwrap();
    for s in ["caf\u{e9}\u{1f600}", "\n\"\\\u{0}\u{7f}", "line\r\tend"] {
        w.write_record(&TraceRecord::Message(s)).unwrap();
    }
    w.finish().unwrap();
    let c = commit();
    let mut w = TraceWriter::create(&root.join("assignments.ndjson")).unwrap();
    w.write_record(&TraceRecord::Assignment(&c)).unwrap();
    w.finish().unwrap();
    let large = (BigUint::from(1u32) << 4096usize) + 1u32;
    let t = PhysicalTime::new(1u32.into(), large).unwrap();
    let mut w = TraceWriter::create(&root.join("voltages.ndjson")).unwrap();
    for (i, v) in [0.0, -0.0, f64::from_bits(1), 1e-5, 1e16, 1.2345678901234567]
        .into_iter()
        .enumerate()
    {
        let o = AcceptedObservation {
            native_time: v.abs(),
            native_hex: "test-only".into(),
            time: t.clone(),
            voltages: vec![("v(Ω)".into(), v), ("v(a)".into(), i as f64)],
            sequence: i.into(),
            evidence: vec![],
        };
        w.write_record(&TraceRecord::Voltages(&o)).unwrap();
    }
    w.finish().unwrap();
    let run = RunSummary {
        final_time: t,
        state: vec![
            ("Ω😀".into(), Value::Uninitialized),
            ("negative_zero".into(), Value::Real(-0.0)),
        ],
        dispatches: 0u32.into(),
        iterations: 0u32.into(),
    };
    let mut w = TraceWriter::create(&root.join("state.json")).unwrap();
    w.write_record(&TraceRecord::State {
        module: "café",
        summary: &run,
    })
    .unwrap();
    w.finish().unwrap();
}

#[test]
fn malformed_scientific_record_cannot_be_sealed() {
    use amsforge_cosim_worker::contracts::{CrossActivation, SyncRecord};
    let mut c = commit();
    c.value = Value::Uninitialized;
    assert!(canonical::trace(&TraceRecord::Assignment(&c)).is_err());
    let r = SyncRecord {
        time: time(1, 1),
        iteration: 0u32.into(),
        operation: "cross-activate",
        bridge_id: None,
        value: None,
        source: Some(CrossActivation {
            monitor_id: "c0".into(),
            body_id: "pc".into(),
            direction: 0,
            observation_id: 1u32.into(),
        }),
    };
    assert!(canonical::trace(&TraceRecord::Sync(&r)).is_err());
    let d = Directory::new();
    let path = d.0.join("bad.ndjson");
    let mut w = TraceWriter::create(&path).unwrap();
    w.write_record(&TraceRecord::Message("before")).unwrap();
    let o = AcceptedObservation {
        native_time: 0.0,
        native_hex: "0x0.0p+0".into(),
        time: time(0, 1),
        voltages: vec![("v(a)".into(), f64::NAN)],
        sequence: 0u32.into(),
        evidence: vec![],
    };
    assert!(w.write_record(&TraceRecord::Voltages(&o)).is_err());
    assert_eq!(w.buffered_records(), 1);
    assert!(w.finish().is_err());
    drop(w);
    assert!(!path.exists());
}
#[test]
#[ignore = "requires the mandatory Python observer byte-oracle launcher"]
fn shared_observers_emit_reference_streams() {
    use amsforge_cosim_worker::{
        contracts::{BridgeTransfer, CrossActivation, RuntimeObserver, SyncRecord},
        policy::Scalar,
    };
    use amsforge_rust_runtime::{
        physical_delivery::PhysicalObserver, physical_queue::PhysicalEvent,
    };
    let root = PathBuf::from(std::env::var("AMSFORGE_NATIVE_OUTPUT_CAPTURE").unwrap());
    let mut h = OutputHandle::new(
        WorkerOutputs::create(
            &root,
            OutputSpec {
                module: "café".into(),
                sampled_targets: vec![("held".into(), "Ω".into())],
                control_voltage_key: Some("v(ctl)".into()),
                source_cross: true,
            },
        )
        .unwrap(),
    );
    let t = time(1, 3);
    let c = commit();
    let event = PhysicalEvent {
        nominal_time: time(1, 4),
        effective_time: Some(t.clone()),
        delta: 2u32.into(),
        phase: Phase::Nba,
        sequence: 7u32.into(),
        id: "p0".into(),
    };
    h.event(&event).unwrap();
    h.commit(&c).unwrap();
    h.message("owned callback").unwrap();
    RuntimeObserver::sync(
        &mut h,
        &SyncRecord {
            time: t.clone(),
            iteration: 2u32.into(),
            operation: "a2d-commit",
            bridge_id: Some("sense".into()),
            value: Some(Scalar::Integer(1.into())),
            source: None,
        },
    )
    .unwrap();
    RuntimeObserver::sync(
        &mut h,
        &SyncRecord {
            time: t.clone(),
            iteration: 2u32.into(),
            operation: "cross-activate",
            bridge_id: None,
            value: None,
            source: Some(CrossActivation {
                monitor_id: "c0".into(),
                body_id: "pc".into(),
                direction: -1,
                observation_id: 17u32.into(),
            }),
        },
    )
    .unwrap();
    h.transfer(&BridgeTransfer {
        bridge_id: "held".into(),
        direction: "sampled_real",
        value: Scalar::Real(-0.0),
        time: t.clone(),
        iteration: 2u32.into(),
        sequence: 4u32.into(),
    })
    .unwrap();
    h.accepted(&AcceptedObservation {
        native_time: 1.0 / 3.0,
        native_hex: "0x1.5555555555555p-2".into(),
        time: t.clone(),
        voltages: vec![("v(ctl)".into(), -0.0)],
        sequence: 0u32.into(),
        evidence: vec![],
    })
    .unwrap();
    h.arrived(&t).unwrap();
    h.observation(&t, &[]).unwrap();
    let run = RunSummary {
        final_time: t,
        state: vec![("Ω".into(), Value::Real(-0.0))],
        dispatches: 1u32.into(),
        iterations: 1u32.into(),
    };
    let summaries = h.finish(&run).unwrap();
    assert_eq!(summaries.len(), 9);
}

#[test]
fn observation_requires_a_confirmed_native_arrival() {
    use amsforge_cosim_worker::contracts::RuntimeObserver;
    let d = Directory::new();
    let mut h = OutputHandle::new(
        WorkerOutputs::create(
            &d.0,
            OutputSpec {
                module: "m".into(),
                sampled_targets: vec![],
                control_voltage_key: Some("v(ctl)".into()),
                source_cross: false,
            },
        )
        .unwrap(),
    );
    h.accepted(&AcceptedObservation {
        native_time: 0.0,
        native_hex: "0x0.0p+0".into(),
        time: time(0, 1),
        voltages: vec![("v(ctl)".into(), 1.0)],
        sequence: 0u32.into(),
        evidence: vec![],
    })
    .unwrap();
    assert!(h.observation(&time(1, 1), &[]).is_err());
}

#[test]
fn actual_native_adapter_confirms_output_arrivals() {
    use amsforge_cosim_worker::{
        contracts::{AnalogAdapter, RuntimeObserver},
        ngspice::adapter::{BackendConfig, NativeNgspice},
        policy::BackendPolicy,
    };
    let d = Directory::new();
    let fixture: serde_json::Value = serde_json::from_str(include_str!(
        "../../../tests/backend/fixtures/native_cosim_adapter.json"
    ))
    .unwrap();
    let mut policy: BackendPolicy = serde_json::from_value(fixture["backend"].clone()).unwrap();
    policy.library_path = Some(
        std::env::var("AMSFORGE_TEST_NGSPICE_LIBRARY")
            .unwrap_or_else(|_| "/opt/amsforge/tools/ngspice-storage/lib/libngspice.so".into()),
    );
    let config = BackendConfig {
        policy,
        bindings: serde_json::from_value(fixture["bindings"].clone()).unwrap(),
        deck: fixture["deck"].as_str().unwrap().as_bytes().to_vec(),
        model_path: None,
        observation_nodes: vec!["out".into()],
        probe_bindings: vec![],
    };
    let mut h = OutputHandle::new(
        WorkerOutputs::create(
            &d.0,
            OutputSpec {
                module: "m".into(),
                sampled_targets: vec![],
                control_voltage_key: Some("v(out)".into()),
                source_cross: false,
            },
        )
        .unwrap(),
    );
    let mut adapter = NativeNgspice::open(&config, Box::new(h.clone())).unwrap();
    adapter.initialize().unwrap();
    h.observation(&time(0, 1), &[]).unwrap();
    for n in [1, 2] {
        let t = time(n, 1_000_000_000);
        assert_eq!(adapter.advance(&t).unwrap().time, t);
        h.observation(&t, &[]).unwrap();
    }
    adapter.close().unwrap();
    h.finish(&RunSummary {
        final_time: time(2, 1_000_000_000),
        state: vec![],
        dispatches: 0u32.into(),
        iterations: 0u32.into(),
    })
    .unwrap();
    let rows: Vec<serde_json::Value> = std::fs::read_to_string(d.0.join("cdr-grid-raw.ndjson"))
        .unwrap()
        .lines()
        .map(|s| serde_json::from_str(s).unwrap())
        .collect();
    assert_eq!(rows.len(), 3);
    assert!(rows.iter().all(|r| r["voltage"] == 0.0));
    assert_eq!(
        rows[2]["time"],
        serde_json::json!({"numerator":1,"denominator":500000000})
    );
}

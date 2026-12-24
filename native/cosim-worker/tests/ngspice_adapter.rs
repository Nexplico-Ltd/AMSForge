// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use amsforge_cosim_worker::{
    boundary,
    contracts::{
        AcceptedObservation, AnalogAdapter, AnalogArrival, AnalogObserver, BindingSet, D2AUpdate,
    },
    error::WorkerError,
    ngspice::{
        adapter::{BackendConfig, NativeNgspice},
        capability::{parse_thread_readback, verify_library, CapabilityRequirements},
        monitors::MonitorSet,
    },
    policy::{BackendPolicy, Scalar},
};
use amsforge_rust_runtime::physical_time::PhysicalTime;
use serde_json::{json, Value};
use std::sync::{Arc, Mutex};
static SERIAL: Mutex<()> = Mutex::new(());
fn t(n: u32, d: u64) -> PhysicalTime {
    PhysicalTime::new(n.into(), d.into()).unwrap()
}
fn config() -> BackendConfig {
    let value: Value = serde_json::from_str(include_str!(
        "../../../tests/backend/fixtures/native_cosim_adapter.json"
    ))
    .unwrap();
    let mut policy: BackendPolicy = serde_json::from_value(value["backend"].clone()).unwrap();
    policy.library_path = Some(
        std::env::var("AMSFORGE_TEST_NGSPICE_LIBRARY")
            .unwrap_or_else(|_| "/opt/amsforge/tools/ngspice-storage/lib/libngspice.so".into()),
    );
    BackendConfig {
        policy,
        bindings: serde_json::from_value::<BindingSet>(value["bindings"].clone()).unwrap(),
        deck: value["deck"].as_str().unwrap().as_bytes().to_vec(),
        model_path: None,
        observation_nodes: vec!["out".into()],
        probe_bindings: vec![],
    }
}
struct Capture(Arc<Mutex<Vec<Value>>>);
impl AnalogObserver for Capture {
    fn accepted(&mut self, o: &AcceptedObservation) -> Result<(), WorkerError> {
        self.0.lock().unwrap().push(json!({"time":o.time.to_wire(),"native_hex":o.native_hex,"voltages":o.voltages.iter().map(|(k,v)|(k,format!("{:016x}",v.to_bits()))).collect::<Vec<_>>(),"sequence":o.sequence.to_str_radix(16)}));
        Ok(())
    }
}
fn arrival(a: &AnalogArrival) -> Value {
    json!({"time":a.time.to_wire(),"notifications":a.notifications.iter().map(|n|(&n.bridge_id,n.value)).collect::<Vec<_>>()})
}
fn update(value: i32) -> D2AUpdate {
    D2AUpdate {
        bridge_id: "stim".into(),
        channel: "drive".into(),
        value: Scalar::Integer(value.into()),
    }
}
fn run_rc() -> (Vec<Value>, Vec<Value>, f64) {
    let capture = Arc::new(Mutex::new(Vec::new()));
    let cfg = config();
    let mut adapter = NativeNgspice::open(&cfg, Box::new(Capture(capture.clone()))).unwrap();
    let mut arrivals = vec![arrival(&adapter.initialize().unwrap())];
    adapter.apply_updates(&t(0, 1), &[update(1)]).unwrap();
    arrivals.push(arrival(&adapter.reevaluate(&t(0, 1)).unwrap()));
    for (limit, drive) in [(t(1, 1_000_000_000), Some(0)), (t(3, 1_000_000_000), None)] {
        for _ in 0..8 {
            let a = adapter.advance(&limit).unwrap();
            arrivals.push(arrival(&a));
            if a.time == limit {
                break;
            }
        }
        if let Some(v) = drive {
            adapter.apply_updates(&limit, &[update(v)]).unwrap();
            arrivals.push(arrival(&adapter.reevaluate(&limit).unwrap()));
        }
    }
    let voltage = adapter.voltage_at("out", &t(3, 1_000_000_000)).unwrap();
    adapter.close().unwrap();
    let observations = capture.lock().unwrap().clone();
    (arrivals, observations, voltage)
}
#[test]
fn native_rc_matches_reference_adapter() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let (arrivals, observations, v) = run_rc();
    // The first resume recomputes the time-zero operating point with drive=1.
    // Both adapters therefore decay from one volt after the 1 ns update.
    let expected = (-2.0f64).exp();
    assert!(
        (v - expected).abs() < 1e-3,
        "voltage={v:?}, expected={expected:?}, arrivals={arrivals:?}, tail={:?}",
        observations.last()
    );
    assert!(arrivals
        .iter()
        .any(|a| a["notifications"] == json!([["sense", 1]])));
    assert!(arrivals
        .iter()
        .any(|a| a["notifications"] == json!([["sense", 0]])));
    if let Ok(path) = std::env::var("AMSFORGE_NATIVE_ADAPTER_CAPTURE") {
        std::fs::write(path,serde_json::to_vec(&json!({"arrivals":arrivals,"observations":observations,"voltage_bits":format!("{:016x}",v.to_bits())})).unwrap()).unwrap();
    }
}
#[test]
fn native_thread_readback_requires_exactly_one() {
    for lines in [vec!["stdout num_threads 1"], vec!["NUM_THREADS 1"]] {
        assert_eq!(
            parse_thread_readback(&lines.iter().map(|s| s.to_string()).collect::<Vec<_>>())
                .unwrap(),
            1
        );
    }
    for lines in [
        vec![],
        vec!["num_threads 2"],
        vec!["num_threads 01"],
        vec!["num_threads 1", "num_threads 1"],
        vec!["num_threads yes"],
    ] {
        assert!(
            parse_thread_readback(&lines.iter().map(|s| s.to_string()).collect::<Vec<_>>())
                .is_err()
        );
    }
}
#[test]
fn same_time_external_discontinuity_matches_reference() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let (a, _, _) = run_rc();
    let final_a = a.last().unwrap();
    assert_eq!(final_a["time"], json!(t(3, 1_000_000_000).to_wire()));
}
#[test]
fn native_horizon_and_requested_stop_are_resumable() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let cfg = config();
    let mut adapter = NativeNgspice::open(&cfg, Box::new(Capture(Arc::default()))).unwrap();
    adapter.initialize().unwrap();
    for n in [1, 2, 3] {
        assert_eq!(
            adapter.advance(&t(n, 1_000_000_000)).unwrap().time,
            t(n, 1_000_000_000)
        );
    }
    adapter.close().unwrap();
}
#[test]
fn missing_capability_is_not_silently_ignored() {
    let cfg = config();
    let directory =
        std::env::temp_dir().join(format!("amsforge-missing-cap-{}", std::process::id()));
    std::fs::create_dir(&directory).unwrap();
    let path = directory.join("lib.so");
    std::fs::copy(cfg.policy.library_path.as_ref().unwrap(), &path).unwrap();
    let result = verify_library(
        &path,
        &CapabilityRequirements {
            storage: true,
            discontinuity: true,
            crossing: false,
            source_cross: false,
        },
    );
    std::fs::remove_dir_all(directory).unwrap();
    assert!(result.is_err());
}
#[test]
fn rejected_trial_does_not_change_monitor_history() {
    let cfg = config();
    let mut monitors = MonitorSet::new(&cfg.policy).unwrap();
    let observation = |n: u32, d: u64, v: f64| AcceptedObservation {
        time: t(n, d),
        native_time: n as f64 / d as f64,
        native_hex: "test".into(),
        voltages: vec![("v(out)".into(), v)],
        sequence: n.into(),
        evidence: vec![],
    };
    monitors.initialize(&observation(0, 1, 0.0)).unwrap();
    assert!(monitors
        .accept(&observation(1, 1, 0.25))
        .unwrap()
        .unwrap()
        .notifications
        .is_empty());
    assert!(monitors.accept(&observation(1, 2, 1.0)).unwrap().is_none());
    assert_eq!(
        monitors
            .accept(&observation(2, 1, 0.75))
            .unwrap()
            .unwrap()
            .notifications[0]
            .value,
        1
    );
}

/// The Python qualification launcher supplies compiled, immutable scenario inputs.
#[test]
#[ignore = "requires a scenario generated by the pinned qualification launcher"]
fn externally_prepared_scenario() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let path = std::env::var("AMSFORGE_NATIVE_ADAPTER_SCENARIO").expect("qualification scenario");
    let v: Value = serde_json::from_slice(&std::fs::read(path).unwrap()).unwrap();
    let cfg = BackendConfig {
        policy: serde_json::from_value(v["backend"].clone()).unwrap(),
        bindings: serde_json::from_value(v["bindings"].clone()).unwrap(),
        deck: v["deck"].as_str().unwrap().as_bytes().to_vec(),
        model_path: v["model_path"].as_str().map(Into::into),
        observation_nodes: serde_json::from_value(v["observation_nodes"].clone()).unwrap(),
        probe_bindings: vec![],
    };
    let captured = Arc::new(Mutex::new(Vec::new()));
    let mut adapter = NativeNgspice::open(&cfg, Box::new(Capture(captured.clone()))).unwrap();
    let record = |a: AnalogArrival| json!({"time":a.time.to_wire(),"notifications":a.notifications.iter().map(|n|(&n.bridge_id,n.value)).collect::<Vec<_>>(),"cross":a.cross_notifications.iter().map(|n|(&n.monitor_id,n.direction,n.observation_id.to_str_radix(16))).collect::<Vec<_>>()});
    let mut arrivals = vec![record(adapter.initialize().unwrap())];
    for (index, wire) in v["limits"].as_array().unwrap().iter().enumerate() {
        let limit = PhysicalTime::from_wire(serde_json::from_value(wire.clone()).unwrap()).unwrap();
        for _ in 0..64 {
            let a = adapter.advance(&limit).unwrap();
            let reached = a.time == limit;
            arrivals.push(record(a));
            if reached {
                break;
            }
        }
        if index == 0 && v["feedback"].as_bool() == Some(true) {
            adapter.apply_updates(&limit, &[update(1)]).unwrap();
            arrivals.push(record(adapter.reevaluate(&limit).unwrap()));
        }
    }
    let evidence = json!({"arrivals":arrivals,"observations":captured.lock().unwrap().clone(),"runtime_deck":String::from_utf8(adapter.runtime_deck_bytes().to_vec()).unwrap(),"solver_readback":adapter.solver_readback_bytes().map(|b|String::from_utf8(b.to_vec()).unwrap())});
    adapter.close().unwrap();
    std::fs::write(
        std::env::var("AMSFORGE_NATIVE_ADAPTER_CAPTURE").unwrap(),
        serde_json::to_vec(&evidence).unwrap(),
    )
    .unwrap();
}

#[test]
fn probe_capture_has_qualified_contract_and_exact_requested_arrival() {
    use amsforge_cosim_worker::contracts::VoltageProbe;
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let mut cfg = config();
    cfg.probe_bindings = vec![VoltageProbe {
        key: "recorded-out".into(),
        node: "out".into(),
        proof: "capacitor_state".into(),
    }];
    let captured = Arc::new(Mutex::new(Vec::new()));
    struct Probe(Arc<Mutex<Vec<Vec<(String, String)>>>>);
    impl AnalogObserver for Probe {
        fn accepted(&mut self, o: &AcceptedObservation) -> Result<(), WorkerError> {
            self.0.lock().unwrap().push(o.evidence.clone());
            Ok(())
        }
    }
    let mut adapter = NativeNgspice::open(&cfg, Box::new(Probe(captured.clone()))).unwrap();
    adapter.initialize().unwrap();
    let limit = t(1, 1_000_000_000);
    adapter.advance(&limit).unwrap();
    assert!(adapter.sample_at(&t(2, 1_000_000_000)).is_err());
    assert!(adapter.voltage_at("out", &limit).unwrap().is_finite());
    assert!(captured.lock().unwrap().iter().all(|e| e.contains(&(
        "native_contract".into(),
        "raw-CKTdump-after-accept-v1".into()
    ))));
    adapter.close().unwrap();
}

#[test]
fn held_real_snapshot_does_not_change_on_same_time_update() {
    use amsforge_cosim_worker::policy::SampledReal;
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let mut cfg = config();
    cfg.policy.sampled_real = vec![SampledReal {
        channel: "sample".into(),
        node: "out".into(),
    }];
    let mut binding = cfg.bindings.a2d[0].clone();
    binding.id = "held".into();
    binding.channel = "sample".into();
    binding.target = "held_voltage".into();
    cfg.bindings.sampled_real.push(binding);
    let mut adapter = NativeNgspice::open(&cfg, Box::new(Capture(Arc::default()))).unwrap();
    adapter.initialize().unwrap();
    assert_eq!(adapter.sample_at(&t(0, 1)).unwrap()[0].value, 0.0);
    assert!(adapter.apply_updates(&t(0, 1), &[update(1)]).is_err());
    let time = t(1, 1_000_000_000);
    assert_eq!(adapter.advance(&time).unwrap().time, time);
    let before = adapter.sample_at(&time).unwrap()[0].value.to_bits();
    adapter.apply_updates(&time, &[update(1)]).unwrap();
    adapter.reevaluate(&time).unwrap();
    assert_eq!(adapter.sample_at(&time).unwrap()[0].value.to_bits(), before);
    assert!(adapter.sample_at(&t(0, 1)).is_err());
    adapter.close().unwrap();
}
#[test]
fn boundary_report_attributes_a_native_run() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    boundary::begin();
    let _ = run_rc();
    let report = boundary::finish().expect("recorder was active");
    let c = &report.categories;
    assert_eq!(c.values().map(|t| t.ns).sum::<u64>(), report.loop_ns);
    assert!(c["callback"].count > 0, "callbacks were not attributed: {c:?}");
    assert!(c["solver"].ns > 0);
    assert!(c["other"].count >= 1);
    assert!(c["solver"].count >= c["other"].count);
    assert!(c["halt_resume"].count >= 1);
}
#[test]
fn boundary_span_pops_when_advance_errors() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let cfg = config();
    let mut adapter = NativeNgspice::open(&cfg, Box::new(Capture(Arc::default()))).unwrap();
    adapter.initialize().unwrap();
    boundary::begin();
    adapter.advance(&t(1, 1_000_000_000)).unwrap();
    assert!(adapter.advance(&t(0, 1)).is_err());
    let report = boundary::finish().expect("recorder was active");
    assert_eq!(report.categories["other"].count, 2);
    assert_eq!(
        report.categories.values().map(|t| t.ns).sum::<u64>(),
        report.loop_ns
    );
    adapter.close().unwrap();
}
#[test]
fn boundary_callback_kinds_sum_to_the_callback_category() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    boundary::begin();
    let _ = run_rc();
    let report = boundary::finish().expect("recorder was active");
    let kinds = &report.callback_kinds;
    assert_eq!(
        kinds.values().map(|t| t.ns).sum::<u64>(),
        report.categories["callback"].ns,
        "{kinds:?}"
    );
    assert_eq!(
        kinds.values().map(|t| t.count).sum::<u64>(),
        report.categories["callback"].count
    );
    assert!(kinds["send_data"].count > 0, "{kinds:?}");
}

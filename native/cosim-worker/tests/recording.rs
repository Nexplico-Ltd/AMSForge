// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use amsforge_cosim_worker::output::recording::{
    RecordingObservation, RecordingPolicy, RequestedGrid,
};
use amsforge_rust_runtime::physical_time::PhysicalTime;
use num_bigint::BigUint;
fn t(n: u32, d: u32) -> PhysicalTime {
    PhysicalTime::new(n.into(), d.into()).unwrap()
}
#[test]
fn uninitialized_signed_zero_and_huge_time_roundtrip() {
    let denominator = (BigUint::from(1u32) << 4096usize) + 1u32;
    let text=format!("{{\"sequence\":0,\"signal_id\":\"sig_{}\",\"operation\":\"event_value\",\"acquisition\":\"event_commit\",\"value_type\":\"real\",\"initialized\":true,\"value\":-0.0,\"physical_time\":{{\"numerator\":1,\"denominator\":{denominator}}},\"references\":[]}}", "a".repeat(64));
    let row = RecordingObservation::decode(text.as_bytes()).unwrap();
    let bytes = row.encode().unwrap();
    assert_eq!(
        RecordingObservation::decode(&bytes)
            .unwrap()
            .encode()
            .unwrap(),
        bytes
    );
    assert!(bytes.windows(4).any(|w| w == b"-0.0"));
    let initial = text
        .replace("event_commit", "initial")
        .replace("\"initialized\":true", "\"initialized\":false")
        .replace("\"value\":-0.0", "\"value\":null");
    assert!(RecordingObservation::decode(initial.as_bytes())
        .unwrap()
        .encode()
        .is_ok());
}
#[test]
fn requested_grid_is_lazy_and_inclusive() {
    let policy = RecordingPolicy {
        schema_version: "1.0".into(),
        accepted_analog_samples: true,
        requested_times: vec![],
        requested_grid: Some(RequestedGrid {
            start: t(0, 1),
            step: t(1, 3),
            stop: t(1, 1),
        }),
    };
    let values: Vec<_> = policy
        .iter_requested(&t(1, 1))
        .unwrap()
        .map(Result::unwrap)
        .collect();
    assert_eq!(values, vec![t(0, 1), t(1, 3), t(2, 3), t(1, 1)]);
    let mut huge = policy;
    huge.requested_grid.as_mut().unwrap().step =
        PhysicalTime::new(1u32.into(), BigUint::from(1u32) << 4096usize).unwrap();
    assert_eq!(huge.iter_requested(&t(1, 1)).unwrap().take(2).count(), 2);
}
#[test]
fn unsupported_and_oversized_records_are_refused() {
    let row=format!("{{\"sequence\":0,\"signal_id\":\"sig_{}\",\"operation\":\"event_value\",\"acquisition\":\"event_commit\",\"value_type\":\"integer\",\"initialized\":true,\"value\":1,\"tick\":0,\"references\":[]}}","a".repeat(64));
    for bad in [
        row.replace("event_commit", "unknown"),
        row.replace("\"value\":1", "\"value\":1.0"),
        row.replace("\"tick\":0", "\"tick\":true"),
        row.replace(
            "\"references\":[]",
            &format!(
                "\"references\":[[\"statement_id\",\"{}\"]]",
                "x".repeat(1048576)
            ),
        ),
    ] {
        assert!(RecordingObservation::decode(bad.as_bytes()).is_err());
    }
}
#[test]
#[ignore = "requires prepared reference inputs from the mandatory Python launcher"]
fn native_gzip_matches_python_bytes() {
    use amsforge_cosim_worker::output::recording::{RecordingSpec, RecordingWriter};
    use std::io::BufRead;
    let root = std::path::PathBuf::from(std::env::var("AMSFORGE_NATIVE_RECORDING_CASE").unwrap());
    let spec = RecordingSpec::from_prepared(
        &std::fs::read(root.join("prepared.json")).unwrap(),
        t(10000, 1),
    )
    .unwrap();
    let mut writer = RecordingWriter::create(&root.join("native"), &spec).unwrap();
    for line in
        std::io::BufReader::new(std::fs::File::open(root.join("rows.ndjson")).unwrap()).split(b'\n')
    {
        let line = line.unwrap();
        if line.is_empty() {
            continue;
        }
        writer
            .append(&RecordingObservation::decode(&line).unwrap())
            .unwrap();
        assert!(writer.buffered_bytes() <= 1048576);
    }
    let identity = amsforge_cosim_worker::output::recording::compression_identity().unwrap();
    std::fs::write(
        root.join("zlib.json"),
        serde_json::to_vec(&identity).unwrap(),
    )
    .unwrap();
    let summary = writer.finish().unwrap();
    assert_eq!(summary.total_count, BigUint::from(4001u32));
    assert!(root.join("native/probe-recording.json").is_file());
}
#[test]
#[ignore = "requires the mandatory complete passive-recorder oracle"]
fn passive_observers_match_python_recording() {
    use amsforge_cosim_worker::{
        contracts::{
            AcceptedObservation, AnalogObserver, BridgeTransfer, RunSummary, RuntimeObserver,
        },
        output::{recording::RecordingSpec, OutputHandle, OutputSpec, WorkerOutputs},
        policy::Scalar,
    };
    use amsforge_rust_runtime::{
        physical_delivery::{PhysicalCommit, PhysicalObserver},
        queue::Phase,
        values::Value,
    };
    let root = std::path::PathBuf::from(std::env::var("AMSFORGE_NATIVE_RECORDING_CASE").unwrap());
    let spec = RecordingSpec::from_prepared(
        &std::fs::read(root.join("prepared.json")).unwrap(),
        t(10000, 1),
    )
    .unwrap();
    let state: Vec<_> = spec
        .event_bindings
        .iter()
        .map(|b| (b.target.clone(), Value::Uninitialized))
        .collect();
    let mut h = OutputHandle::new(
        WorkerOutputs::create(
            &root.join("native"),
            OutputSpec {
                module: "top".into(),
                sampled_targets: spec
                    .bridge_bindings
                    .iter()
                    .filter(|b| b.direction == "sampled_real")
                    .map(|b| (b.bridge_id.clone(), "unused".into()))
                    .collect(),
                control_voltage_key: None,
                source_cross: false,
            },
        )
        .unwrap(),
    );
    h.with(|o| o.attach_recording(&spec)).unwrap();
    h.with(|o| o.record_initial(&state)).unwrap();
    let analog = |n: u32| AcceptedObservation {
        native_time: n as f64,
        native_hex: amsforge_cosim_worker::ngspice::callbacks::native_hex(n as f64),
        time: t(n, 1),
        sequence: n.into(),
        voltages: spec
            .analog_bindings
            .iter()
            .map(|b| (format!("v({})", b.node), -0.0))
            .collect(),
        evidence: vec![(
            "native_contract".into(),
            "raw-CKTdump-after-accept-v1".into(),
        )],
    };
    h.accepted(&analog(0)).unwrap();
    h.arrived(&t(0, 1)).unwrap();
    h.requested(&t(0, 1), &state).unwrap();
    for (i, nominal) in [None, Some(t(1, 4))].into_iter().enumerate() {
        for b in &spec.event_bindings {
            h.commit(&PhysicalCommit {
                target: b.target.clone(),
                value: Value::Real(-0.0),
                effective_time: t(1, 3),
                nominal_time: nominal.clone(),
                sequence: (i + 1).into(),
                delta: nominal.as_ref().map(|_| 2u32.into()),
                phase: nominal.as_ref().map(|_| Phase::Nba),
                process_id: if nominal.is_some() {
                    "p0"
                } else {
                    "bridge:sample"
                }
                .into(),
                statement_id: if nominal.is_some() {
                    "s0"
                } else {
                    "sampled-real"
                }
                .into(),
                bridge_id: Some("sample".into()),
                insertion_sequence: nominal.as_ref().map(|_| 7u32.into()),
                span_index: 0,
            })
            .unwrap();
        }
    }
    for (i, b) in spec.bridge_bindings.iter().enumerate() {
        h.transfer(&BridgeTransfer {
            bridge_id: b.bridge_id.clone(),
            direction: "sampled_real",
            value: Scalar::Real(1.0),
            time: t(1, 3),
            iteration: 2u32.into(),
            sequence: i.into(),
        })
        .unwrap();
    }
    h.accepted(&analog(1)).unwrap();
    h.arrived(&t(1, 1)).unwrap();
    h.requested(&t(1, 1), &state).unwrap();
    h.finish(&RunSummary {
        final_time: t(1, 1),
        state,
        dispatches: 2u32.into(),
        iterations: 2u32.into(),
    })
    .unwrap();
}
#[test]
#[ignore = "requires mandatory rehashed malformed prepared-recording inputs"]
fn rejects_rehashed_malformed_preparation() {
    use amsforge_cosim_worker::output::recording::RecordingSpec;
    let root = std::path::PathBuf::from(std::env::var("AMSFORGE_NATIVE_RECORDING_CASE").unwrap());
    for entry in std::fs::read_dir(root.join("bad-prepared")).unwrap() {
        let path = entry.unwrap().path();
        assert!(
            RecordingSpec::from_prepared(&std::fs::read(&path).unwrap(), t(10000, 1)).is_err(),
            "accepted {}",
            path.display()
        );
    }
}
#[test]
#[ignore = "requires mandatory independently corrupted saved recordings"]
fn rejects_corrupted_recordings() {
    use amsforge_cosim_worker::output::recording::{validate_recording, RecordingSpec};
    let root = std::path::PathBuf::from(std::env::var("AMSFORGE_NATIVE_RECORDING_CASE").unwrap());
    let spec = RecordingSpec::from_prepared(
        &std::fs::read(root.join("prepared.json")).unwrap(),
        t(10000, 1),
    )
    .unwrap();
    for entry in std::fs::read_dir(root.join("bad-output")).unwrap() {
        let path = entry.unwrap().path();
        assert!(
            validate_recording(&path, &spec).is_err(),
            "accepted {}",
            path.display()
        );
    }
}
#[test]
#[ignore = "requires mandatory dynamically generated Python observation bytes"]
fn codec_rows_match_python() {
    let root = std::path::PathBuf::from(std::env::var("AMSFORGE_NATIVE_RECORDING_CASE").unwrap());
    let bytes = std::fs::read(root.join("codec.ndjson")).unwrap();
    for line in bytes.split_inclusive(|b| *b == b'\n') {
        assert_eq!(
            RecordingObservation::decode(line)
                .unwrap()
                .encode()
                .unwrap(),
            line
        );
    }
}
#[test]
#[ignore = "requires mandatory prepared recording input"]
fn invalid_append_is_terminal_and_unsealed_outputs_are_removed() {
    use amsforge_cosim_worker::output::recording::{RecordingSpec, RecordingWriter};
    let root = std::path::PathBuf::from(std::env::var("AMSFORGE_NATIVE_RECORDING_CASE").unwrap());
    let spec = RecordingSpec::from_prepared(
        &std::fs::read(root.join("prepared.json")).unwrap(),
        t(10000, 1),
    )
    .unwrap();
    let bytes = std::fs::read(root.join("rows.ndjson")).unwrap();
    let line = bytes.split(|b| *b == b'\n').next().unwrap();
    let row = RecordingObservation::decode(line).unwrap();
    for (index, bad) in [
        (0, {
            let mut r = row.clone();
            r.signal_id = format!("sig_{}", "b".repeat(64));
            r
        }),
        (1, {
            let mut r = row.clone();
            r.sequence = 1u32.into();
            r
        }),
    ] {
        let path = root.join(format!("abort-{index}"));
        std::fs::create_dir(&path).unwrap();
        let mut writer = RecordingWriter::create(&path, &spec).unwrap();
        assert!(writer.append(&bad).is_err());
        assert!(writer.append(&row).is_err());
        assert!(writer.finish().is_err());
        drop(writer);
        assert_eq!(std::fs::read_dir(path).unwrap().count(), 0);
    }
}
#[test]
#[ignore = "requires mandatory prepared analog recording input"]
fn invalid_recording_observer_order_is_terminal() {
    use amsforge_cosim_worker::{
        contracts::{AcceptedObservation, AnalogObserver, RunSummary, RuntimeObserver},
        ngspice::callbacks::native_hex,
        output::{recording::RecordingSpec, OutputHandle, OutputSpec, WorkerOutputs},
    };
    use amsforge_rust_runtime::values::Value;
    let root = std::path::PathBuf::from(std::env::var("AMSFORGE_NATIVE_RECORDING_CASE").unwrap());
    let spec = RecordingSpec::from_prepared(
        &std::fs::read(root.join("prepared.json")).unwrap(),
        t(10000, 1),
    )
    .unwrap();
    let state: Vec<_> = spec
        .event_bindings
        .iter()
        .map(|b| (b.target.clone(), Value::Uninitialized))
        .collect();
    for index in 0..5 {
        let path = root.join(format!("observer-failure-{index}"));
        std::fs::create_dir(&path).unwrap();
        let mut h = OutputHandle::new(
            WorkerOutputs::create(
                &path,
                OutputSpec {
                    module: "top".into(),
                    sampled_targets: vec![],
                    control_voltage_key: None,
                    source_cross: false,
                },
            )
            .unwrap(),
        );
        h.with(|o| o.attach_recording(&spec)).unwrap();
        let mut a = AcceptedObservation {
            native_time: 0.0,
            native_hex: native_hex(0.0),
            time: t(0, 1),
            sequence: 0u32.into(),
            voltages: spec
                .analog_bindings
                .iter()
                .map(|b| (format!("v({})", b.node), 1.0))
                .collect(),
            evidence: vec![(
                "native_contract".into(),
                "raw-CKTdump-after-accept-v1".into(),
            )],
        };
        if index != 0 {
            h.with(|o| o.record_initial(&state)).unwrap();
        }
        match index {
            0 => assert!(h.accepted(&a).is_err()),
            1 => assert!(h.with(|o| o.record_initial(&state)).is_err()),
            2 => {
                a.evidence.clear();
                assert!(h.accepted(&a).is_err());
            }
            3 => {
                h.accepted(&a).unwrap();
                assert!(h.requested(&t(0, 1), &state).is_err());
            }
            _ => {
                a.native_hex = native_hex(1.0);
                assert!(h.accepted(&a).is_err());
            }
        }
        assert!(h
            .finish(&RunSummary {
                final_time: t(0, 1),
                state: state.clone(),
                dispatches: 0u32.into(),
                iterations: 0u32.into()
            })
            .is_err());
        assert!(!path.join("probe-recording.json").exists());
    }
}

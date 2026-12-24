// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Bounded, complete staged recording scans before any success publication.
use super::{
    codec::{parse_native_hex, MAX_RECORD_BYTES},
    digest_file,
    json::{error, Json as J},
    types::{self, digest, natural, rational},
    RecordingObservation, RecordingSpec, RecordingSummary, ReferenceValue,
};
use crate::error::WorkerError;
use amsforge_rust_runtime::physical_time::PhysicalTime;
use flate2::read::MultiGzDecoder;
use num_bigint::BigUint;
use num_traits::Zero;
use std::{
    collections::{BTreeMap, BTreeSet},
    fs::{File, OpenOptions},
    io::{BufRead, BufReader, Read, Seek, SeekFrom},
    os::unix::fs::OpenOptionsExt,
    path::Path,
};
fn regular(path: &Path) -> Result<File, WorkerError> {
    let f = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW)
        .open(path)?;
    if !f.metadata()?.is_file() {
        return Err(error("recording artifact is not a regular file"));
    }
    Ok(f)
}
fn pairs(v: &J) -> Result<BTreeMap<String, String>, WorkerError> {
    let mut out = BTreeMap::new();
    for pair in v.array()? {
        let a = pair.array()?;
        if a.len() != 2
            || out
                .insert(a[0].text()?.into(), a[1].text()?.into())
                .is_some()
        {
            return Err(error("invalid or duplicate recording provenance pair"));
        }
    }
    Ok(out)
}
pub fn validate_recording(
    directory: &Path,
    spec: &RecordingSpec,
) -> Result<RecordingSummary, WorkerError> {
    spec.validate()?;
    let mut metadata = Vec::new();
    regular(&directory.join("probe-recording.json"))?
        .take((16 * 1048576 + 1) as u64)
        .read_to_end(&mut metadata)?;
    if metadata.len() > 16 * 1048576 {
        return Err(error("recording metadata exceeds 16 MiB"));
    }
    let meta = J::parse(&metadata)?;
    meta.fields(&[
        "signals",
        "plan",
        "policy",
        "provenance",
        "stream_path",
        "stream_sha256",
        "total_count",
        "counts",
        "tick_period",
        "capture_evidence",
        "status",
        "schema_version",
    ])?;
    if meta.get("status")?.text()? != "completed"
        || meta.get("schema_version")?.text()? != "1.0"
        || meta.get("stream_path")?.text()? != "probe-observations.ndjson.gz"
        || meta.get("plan")?.bytes()? != spec.plan.bytes()?
        || meta.get("policy")?.bytes()? != spec.policy.data().bytes()?
        || meta.get("signals")?.bytes()?
            != J::Array(spec.signals.iter().map(types::signal_data).collect()).bytes()?
    {
        return Err(error("recording metadata differs from validated inputs"));
    }
    pairs(meta.get("provenance")?)?;
    let capture = pairs(meta.get("capture_evidence")?)?;
    if capture.get("event_commit_contract").map(String::as_str) != Some("passive-commit-v1")
        || capture.get("bridge_transfer_contract").map(String::as_str)
            != Some("passive-transfer-v1")
    {
        return Err(error("missing passive recording evidence"));
    }
    if !matches!(meta.get("tick_period")?, J::Null) && rational(meta.get("tick_period")?)?.is_zero()
    {
        return Err(error("recording tick period must be positive"));
    }
    let mut expected = BTreeMap::new();
    for row in meta.get("counts")?.array()? {
        let a = row.array()?;
        if a.len() != 3
            || expected
                .insert(
                    (a[0].text()?.to_owned(), a[1].text()?.to_owned()),
                    natural(&a[2])?,
                )
                .is_some()
        {
            return Err(error("invalid or duplicate recording counts"));
        }
    }
    let mut counts = spec.expected_counts();
    if expected.keys().ne(counts.keys()) {
        return Err(error("recording counts differ from acquisition policy"));
    }
    let total = natural(meta.get("total_count")?)?;
    if expected.values().fold(BigUint::zero(), |n, v| n + v) != total {
        return Err(error("recording counts disagree with total"));
    }
    let stream = directory.join("probe-observations.ndjson.gz");
    let sha = meta.get("stream_sha256")?.text()?;
    if !digest(sha) || digest_file(&stream)? != sha {
        return Err(error("recording stream digest mismatch"));
    }
    let raw = regular(&stream)?;
    let mut decoded = BufReader::new(MultiGzDecoder::new(raw));
    let mut index = BigUint::zero();
    let mut initialized = BTreeSet::new();
    let mut source_sequences = BTreeMap::new();
    let mut times = BTreeMap::new();
    let mut requested_indexes: BTreeMap<String, BigUint> = BTreeMap::new();
    loop {
        let mut line = Vec::new();
        let n = decoded
            .by_ref()
            .take((MAX_RECORD_BYTES + 1) as u64)
            .read_until(b'\n', &mut line)?;
        if n == 0 {
            break;
        }
        if n > MAX_RECORD_BYTES || line.last() != Some(&b'\n') {
            return Err(error("oversized or incomplete recording row"));
        }
        let row = RecordingObservation::decode(&line)?;
        let signal = spec.signal(&row.signal_id)?;
        let key = (row.signal_id.clone(), row.acquisition.clone());
        if row.sequence != index
            || signal.operation != row.operation
            || signal.value_type != row.value_type
            || !counts.contains_key(&key)
        {
            return Err(error("recording signal, scalar type or sequence mismatch"));
        }
        if let Some(sequence) = &row.source_sequence {
            if source_sequences
                .get(&key)
                .is_some_and(|previous| sequence <= previous)
            {
                return Err(error("recording source sequence regressed"));
            }
            source_sequences.insert(key.clone(), sequence.clone());
        }
        if row.operation == "event_value" {
            let actual = row.physical_time.clone().unwrap_or_else(|| {
                PhysicalTime::new(row.tick.clone().unwrap(), 1u32.into()).unwrap()
            });
            if row.acquisition == "initial" {
                if !actual.is_zero() || !initialized.insert(row.signal_id.clone()) {
                    return Err(error("event initial state must occur once at zero"));
                }
            } else if !initialized.contains(&row.signal_id) {
                return Err(error("event commit precedes initial state"));
            }
            if times
                .get(&row.signal_id)
                .is_some_and(|previous| actual < *previous)
            {
                return Err(error("event recording time regressed"));
            }
            times.insert(row.signal_id.clone(), actual);
        }
        if row.operation == "voltage" {
            let contract = "raw-CKTdump-after-accept-v1";
            let has_contract = row.references.iter().any(|(k, v)| {
                k == "native_contract" && matches!(v,ReferenceValue::Text(v) if v==contract)
            });
            if capture.get("native_contract").map(String::as_str) != Some(contract) || !has_contract
            {
                return Err(error("voltage recording lacks qualified native evidence"));
            }
            if row.acquisition == "accepted_analog" && !row.references.iter().any(|(k, v)| {
                k == "native_observation"
                    && matches!(v,ReferenceValue::Integer(n)if n.sign()!=num_bigint::Sign::Minus)
            }) {
                return Err(error(
                    "accepted recording lacks native observation identity",
                ));
            }
        }
        if row.acquisition == "requested_analog" {
            let i = requested_indexes.entry(row.signal_id.clone()).or_default();
            let expected_time = if let Some(g) = &spec.policy.requested_grid {
                let t = g.start.add(&g.step.mul_ticks(i));
                if t > g.stop {
                    return Err(error("unexpected requested recording"));
                }
                t
            } else {
                let n = num_traits::ToPrimitive::to_usize(i)
                    .ok_or_else(|| error("unexpected requested recording"))?;
                spec.policy
                    .requested_times
                    .get(n)
                    .cloned()
                    .ok_or_else(|| error("unexpected requested recording"))?
            };
            if row.requested_time.as_ref()!=Some(&expected_time)||!row.references.iter().any(|(k,v)|k=="endpoint_policy"&&matches!(v,ReferenceValue::Text(v)if v=="existing-native-roundoff-normalization")){return Err(error("requested recording endpoint or evidence mismatch"));}
            let native = crate::ngspice::callbacks::native_time(parse_native_hex(
                row.native_time_hex.as_ref().unwrap(),
            )?)?;
            let endpoint = crate::ngspice::numeric::float(&expected_time)?;
            let tolerance =
                crate::ngspice::callbacks::native_time(crate::ngspice::adapter::ulp(endpoint))?
                    .mul_ticks(&BigUint::from(1024u32));
            if crate::ngspice::numeric::distance(&native, &expected_time) > tolerance {
                return Err(error("requested native timestamp does not match endpoint"));
            }
            *i += 1u32;
        }
        *counts.get_mut(&key).unwrap() += 1u32;
        index += 1u32;
    }
    // Exhaustion above validates every gzip trailer, not just a useful prefix.
    let mut raw = decoded.into_inner().into_inner();
    raw.seek(SeekFrom::Start(0))?;
    let mut h = sha2::Sha256::new();
    use sha2::Digest;
    let mut bytes = [0; 65536];
    loop {
        let n = raw.read(&mut bytes)?;
        if n == 0 {
            break;
        }
        h.update(&bytes[..n]);
    }
    if format!("{:x}", h.finalize()) != sha || counts != expected || index != total {
        return Err(error("recording changed or counts mismatch"));
    }
    for signal in &spec.signals {
        let amount = |kind: &str| {
            counts
                .get(&(signal.signal_id.clone(), kind.into()))
                .cloned()
                .unwrap_or_default()
        };
        if signal.operation == "event_value" && amount("initial") != BigUint::from(1u32)
            || signal.operation == "voltage"
                && spec.policy.accepted_analog_samples
                && amount("accepted_analog").is_zero()
            || signal.operation == "voltage"
                && !spec.policy.requested_count().is_zero()
                && amount("requested_analog") != spec.policy.requested_count()
        {
            return Err(error("completed recording lacks required acquisitions"));
        }
    }
    Ok(RecordingSummary {
        total_count: total,
        counts,
        stream_sha256: sha.into(),
        metadata,
    })
}

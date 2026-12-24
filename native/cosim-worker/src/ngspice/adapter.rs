// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Foreground adapter; callbacks consume one owned observation at a time.
use super::{
    callbacks::{native_time, vector_name, CallbackOwner},
    capability::{parse_thread_readback, verify_library, CapabilityRequirements, VerifiedLibrary},
    casefold, deck,
    library::NgspiceLibrary,
    monitors::MonitorSet,
    numeric,
};
use crate::{
    boundary::{self, Category},
    contracts::{
        A2DNotification, AcceptedObservation, AnalogAdapter, AnalogArrival, AnalogObserver,
        BindingSet, CrossNotification, D2AUpdate, SampledReal, VoltageProbe,
    },
    error::WorkerError,
    policy::BackendPolicy,
};
use amsforge_rust_runtime::physical_time::PhysicalTime;
use num_bigint::BigUint;
use std::{
    collections::{BTreeMap, BTreeSet},
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
    sync::{Arc, Mutex},
};
fn error(message: impl Into<String>) -> WorkerError {
    WorkerError::new("ngspice-adapter", message)
}
#[derive(Clone)]
pub struct BackendConfig {
    pub policy: BackendPolicy,
    pub bindings: BindingSet,
    pub deck: Vec<u8>,
    pub model_path: Option<PathBuf>,
    pub observation_nodes: Vec<String>,
    pub probe_bindings: Vec<VoltageProbe>,
}
struct State {
    monitors: MonitorSet,
    baseline: Option<AcceptedObservation>,
    initialized: bool,
    limit: Option<(PhysicalTime, f64)>,
    earliest: Option<PhysicalTime>,
    notes: Vec<A2DNotification>,
    cross: Vec<CrossNotification>,
    source_values: BTreeMap<String, f64>,
    source_keys: BTreeMap<(String, String), String>,
    observer: Box<dyn AnalogObserver>,
    accepted_sequence: BigUint,
    pending_limit: usize,
    probe_capture_ready: bool,
}
struct Callbacks(Arc<Mutex<State>>);
impl AnalogObserver for Callbacks {
    fn accepted(&mut self, o: &AcceptedObservation) -> Result<(), WorkerError> {
        let mut state = self.0.lock().unwrap_or_else(|e| e.into_inner());
        let mut o = o.clone();
        if let Some((limit, native)) = &state.limit {
            if o.native_time == *native {
                o.time = limit.clone();
            }
        }
        if state.initialized {
            if o.time < state.monitors.last_time {
                return Ok(());
            }
            if state.earliest.as_ref().is_some_and(|t| o.time > *t) {
                return Err(error("native callback advanced beyond earliest crossing"));
            }
            let result = state.monitors.accept(&o)?;
            if let Some(arrival) = result {
                if !arrival.notifications.is_empty() || !arrival.cross_notifications.is_empty() {
                    if state.earliest.is_none() {
                        state.earliest = Some(arrival.time);
                    }
                    state.notes.extend(arrival.notifications);
                    state.cross.extend(arrival.cross_notifications);
                }
            } else {
                return Ok(());
            }
            if state.notes.len() + state.cross.len() > state.pending_limit {
                return Err(error("native pending observation limit exceeded"));
            }
        } else {
            if !o.time.is_zero() {
                return Err(error(
                    "native initialization omitted accepted time-zero stop",
                ));
            }
            state.baseline = Some(o.clone());
        }
        if state.probe_capture_ready {
            o.evidence.push((
                "native_contract".into(),
                "raw-CKTdump-after-accept-v1".into(),
            ));
        }
        o.sequence = state.accepted_sequence.clone();
        state.accepted_sequence += 1u32;
        state.observer.accepted(&o)
    }
    fn initialized(&mut self, _: &[String]) -> Result<(), WorkerError> {
        Ok(())
    }
    fn message(&mut self, text: &str) -> Result<(), WorkerError> {
        self.0
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .observer
            .message(text)
    }
    fn source(&mut self, kind: &str, name: &str, _: f64) -> Result<f64, WorkerError> {
        let state = self.0.lock().unwrap_or_else(|e| e.into_inner());
        let channel = state
            .source_keys
            .get(&(kind.into(), casefold::fold(name)))
            .ok_or_else(|| error("unregistered native external source"))?;
        Ok(state.source_values[channel])
    }
    fn sync(
        &mut self,
        actual: f64,
        delta: f64,
        _: f64,
        _: i32,
        _: i32,
        location: i32,
    ) -> Result<Option<f64>, WorkerError> {
        let state = self.0.lock().unwrap_or_else(|e| e.into_inner());
        if location != 0 {
            return Ok(None);
        }
        if let Some((_, limit)) = &state.limit {
            let remaining = limit - actual;
            if remaining > 0.0 && delta > remaining {
                return Ok(Some(remaining));
            }
        }
        Ok(None)
    }
}
pub struct NativeNgspice {
    library: NgspiceLibrary,
    verified: VerifiedLibrary,
    config: BackendConfig,
    state: Arc<Mutex<State>>,
    runtime_deck: deck::PreparedDeck,
    thread_policy: serde_json::Value,
    integrated: BTreeMap<String, f64>,
    arrival_time: Option<PhysicalTime>,
    arrival_values: BTreeMap<String, f64>,
    initialized: bool,
    terminal: bool,
    closed: bool,
    solver_readback: Option<Vec<u8>>,
    source_baseline: Option<serde_json::Value>,
}
pub(crate) fn ulp(value: f64) -> f64 {
    let exp = ((value.to_bits() >> 52) & 0x7ff) as i32;
    if exp == 0 {
        return f64::from_bits(1);
    }
    let power = exp - 1023 - 52;
    if power >= -1022 {
        f64::from_bits(((power + 1023) as u64) << 52)
    } else {
        f64::from_bits(1u64 << ((power + 1074) as u32))
    }
}
fn binding_check(config: &BackendConfig) -> Result<(), WorkerError> {
    let p = &config.policy;
    let b = &config.bindings;
    fn set<'a>(v: Vec<&'a str>) -> BTreeSet<&'a str> {
        v.into_iter().collect()
    }
    if set(p.a2d.iter().map(|c| c.bridge_id.as_str()).collect())
        != set(b.a2d.iter().map(|c| c.id.as_str()).collect())
        || set(p.d2a.iter().map(|c| c.channel.as_str()).collect())
            != set(b.d2a.iter().map(|c| c.channel.as_str()).collect())
        || set(p.sampled_real.iter().map(|c| c.channel.as_str()).collect())
            != set(b.sampled_real.iter().map(|c| c.channel.as_str()).collect())
    {
        return Err(error("adapter bindings differ from backend endpoints"));
    }
    if b.cross.len() != p.cross.len()
        || b.cross.iter().zip(&p.cross).any(|(b, p)| {
            b.id != p.monitor_id
                || b.body_id != p.body_id
                || b.direction != p.direction
                || b.span != p.span
        })
    {
        return Err(error("source cross bindings differ from native inventory"));
    }
    let all: Vec<_> = b
        .a2d
        .iter()
        .map(|b| b.id.as_str())
        .chain(b.d2a.iter().map(|b| b.id.as_str()))
        .chain(b.sampled_real.iter().map(|b| b.id.as_str()))
        .chain(b.cross.iter().map(|b| b.id.as_str()))
        .collect();
    if all.iter().any(|s| s.is_empty()) || all.iter().collect::<BTreeSet<_>>().len() != all.len() {
        return Err(error("duplicate or invalid bridge identity"));
    }
    Ok(())
}
impl NativeNgspice {
    pub fn open(
        config: &BackendConfig,
        observer: Box<dyn AnalogObserver>,
    ) -> Result<Self, WorkerError> {
        config.policy.validate()?;
        binding_check(config)?;
        if numeric::float(&config.policy.max_step_seconds)? <= 0.0 {
            return Err(error("native maximum step underflows binary64"));
        }
        if let Some(path) = &config.model_path {
            if !path.is_file() {
                return Err(error("compiled OSDI model is missing"));
            }
        }
        let runtime_deck = deck::prepare(config)?;
        let monitors = MonitorSet::new(&config.policy)?;
        let native_count = monitors.output_inventory()?.len() + monitors.source_inventory()?.len();
        if native_count > 64 {
            return Err(error(
                "joint native crossing inventory exceeds 64 endpoints",
            ));
        }
        let needs = CapabilityRequirements {
            storage: true,
            discontinuity: !config.bindings.d2a.is_empty(),
            crossing: config
                .policy
                .a2d
                .iter()
                .any(|c| c.observation == "model_output")
                || !config.policy.cross.is_empty(),
            source_cross: !config.policy.cross.is_empty(),
        };
        let path = config
            .policy
            .library_path
            .clone()
            .or_else(|| std::env::var("AMSFORGE_NGSPICE_SHARED_LIBRARY").ok())
            .unwrap_or_else(|| "libngspice.so".into());
        let verified = verify_library(Path::new(&path), &needs)?;
        let source_keys: BTreeMap<_, _> = config
            .policy
            .d2a
            .iter()
            .map(|c| {
                (
                    (c.source_kind.clone(), casefold::fold(&c.source_name)),
                    c.channel.clone(),
                )
            })
            .collect();
        if source_keys.len() != config.policy.d2a.len() {
            return Err(error("duplicate normalized external source"));
        }
        let integrated = runtime_deck.sources.clone();
        let state = Arc::new(Mutex::new(State {
            monitors,
            baseline: None,
            initialized: false,
            limit: None,
            earliest: None,
            notes: vec![],
            cross: vec![],
            source_values: integrated.clone(),
            source_keys,
            observer,
            accepted_sequence: 0u32.into(),
            probe_capture_ready: false,
            pending_limit: 2 * 1usize.max(config.policy.a2d.len() + config.policy.cross.len()),
        }));
        let retained: BTreeSet<String> = config
            .policy
            .a2d
            .iter()
            .map(|c| vector_name(&c.node))
            .chain(
                config
                    .policy
                    .sampled_real
                    .iter()
                    .map(|c| vector_name(&c.node)),
            )
            .chain(config.policy.cross.iter().map(|c| vector_name(&c.node)))
            .chain(config.observation_nodes.iter().map(|s| vector_name(s)))
            .chain(config.probe_bindings.iter().map(|c| vector_name(&c.node)))
            .collect();
        let mut callbacks = CallbackOwner::new(Box::new(Callbacks(state.clone())));
        callbacks.select(Some(retained));
        let mut library = NgspiceLibrary::open(&verified.load_path(), callbacks)?;
        library.command("set num_threads=1")?;
        let readback = library.command_messages("set")?;
        let observed = parse_thread_readback(&readback)?;
        let thread_policy = serde_json::json!({"schema_version":"1.0","command":"set num_threads=1","requested":1,"observed":observed,"setup_phase":"before_osdi_and_circuit_load","library_sha256":verified.library_sha256,"omp_num_threads_environment":std::env::var("OMP_NUM_THREADS").ok()});
        Ok(Self {
            library,
            verified,
            config: config.clone(),
            state,
            runtime_deck,
            thread_policy,
            integrated,
            arrival_time: None,
            arrival_values: BTreeMap::new(),
            initialized: false,
            terminal: false,
            closed: false,
            solver_readback: None,
            source_baseline: None,
        })
    }
    fn active(&self) -> Result<(), WorkerError> {
        if self.terminal || self.closed {
            return Err(error("native adapter is terminal"));
        }
        if !self.initialized {
            return Err(error("native adapter is not initialized"));
        }
        Ok(())
    }
    fn failure<T>(&mut self, result: Result<T, WorkerError>) -> Result<T, WorkerError> {
        if result.is_err() {
            self.terminal = true;
            let _ = self.library.close();
            self.closed = true;
        }
        result
    }
    fn accept_arrival(&mut self, time: PhysicalTime) -> Result<(), WorkerError> {
        let mut state = self.state.lock().unwrap_or_else(|e| e.into_inner());
        self.arrival_time = Some(time.clone());
        self.arrival_values = state.monitors.values.clone();
        state.observer.arrived(&time)
    }
    pub fn voltage_at(&self, node: &str, time: &PhysicalTime) -> Result<f64, WorkerError> {
        self.active()?;
        if self.arrival_time.as_ref() != Some(time) {
            return Err(error("voltage observation must match accepted arrival"));
        }
        self.arrival_values
            .get(&vector_name(node))
            .copied()
            .ok_or_else(|| error("missing retained arrival voltage"))
    }
    pub fn close(&mut self) -> Result<(), WorkerError> {
        self.terminal = true;
        if self.closed {
            return Ok(());
        }
        let result = self.library.close();
        self.closed = true;
        result
    }
    pub fn runtime_deck_bytes(&self) -> &[u8] {
        &self.runtime_deck.bytes
    }
    pub fn thread_policy_evidence(&self) -> &serde_json::Value {
        &self.thread_policy
    }
    pub fn capability(&self) -> &VerifiedLibrary {
        &self.verified
    }
    pub fn solver_readback_bytes(&self) -> Option<&[u8]> {
        self.solver_readback.as_deref()
    }
    pub fn source_cross_baseline(&self) -> Option<&serde_json::Value> {
        self.source_baseline.as_ref()
    }
    fn stops(&mut self, limit: &PhysicalTime) -> Result<(), WorkerError> {
        let state = self.state.lock().unwrap_or_else(|e| e.into_inner());
        let now = state.monitors.last_time.clone();
        let binary = state.monitors.stop_settings()?;
        let source = state.monitors.source_stops()?;
        let output = state.monitors.output_inventory()?;
        drop(state);
        if limit > &now {
            self.library.set_breakpoint(numeric::float(limit)?)?;
        }
        self.library.command("delete all")?;
        self.library.command(&format!(
            "stop when time = {}",
            numeric::g17(numeric::float(limit)?)?
        ))?;
        for (node, threshold, op) in binary.into_iter().chain(source) {
            self.library.command(&format!(
                "stop when v({node}) {op} {}",
                numeric::g17(threshold)?
            ))?;
        }
        if limit > &now && !output.is_empty() {
            self.library.configure_crossings(&output, false)?;
        }
        Ok(())
    }
}
impl AnalogAdapter for NativeNgspice {
    fn initialize(&mut self) -> Result<AnalogArrival, WorkerError> {
        if self.initialized || self.terminal || self.closed {
            return Err(error("native adapter is single-use or terminal"));
        }
        let result = (|| {
            if !self.config.probe_bindings.is_empty() {
                self.library.command("unset interp")?;
                self.state
                    .lock()
                    .unwrap_or_else(|e| e.into_inner())
                    .probe_capture_ready = true;
            }
            if let Some(model) = &self.config.model_path {
                load_model(&mut self.library, model)?;
            }
            self.library.circuit(&self.runtime_deck.lines)?;
            let mut state = self.state.lock().unwrap_or_else(|e| e.into_inner());
            let baseline = state
                .baseline
                .clone()
                .ok_or_else(|| error("native time-zero accepted observation is missing"))?;
            let arrival = state.monitors.initialize(&baseline)?;
            let source = state.monitors.source_inventory()?;
            if !self.config.policy.cross.is_empty() {
                self.source_baseline = Some(state.monitors.source_baseline());
            }
            state.initialized = true;
            drop(state);
            if !source.is_empty() {
                self.library.configure_crossings(&source, true)?;
            }
            self.initialized = true;
            self.accept_arrival(PhysicalTime::zero())?;
            if let Some(precision) = &self.config.policy.solver_precision {
                let response = self.library.command_messages("option")?;
                let bytes = (response.join("\n") + "\n")
                    .replace("\r\n", "\n")
                    .into_bytes();
                verify_solver(&bytes, precision)?;
                self.solver_readback = Some(bytes);
            }
            Ok(arrival)
        })();
        self.failure(result)
    }
    fn advance(&mut self, limit: &PhysicalTime) -> Result<AnalogArrival, WorkerError> {
        let _advance_span = boundary::span(Category::Other);
        self.active()?;
        let state = self.state.lock().unwrap_or_else(|e| e.into_inner());
        let now = state.monitors.last_time.clone();
        if limit < &now {
            return Err(error("advance limit is in the past"));
        }
        if self
            .runtime_deck
            .source_stop
            .as_ref()
            .is_some_and(|stop| limit > stop)
        {
            return Err(error("source-cross advance exceeds declared stop"));
        }
        let changed = state.source_values != self.integrated;
        drop(state);
        let result = (|| {
            if limit > &now && !now.is_zero() && changed {
                let _span = boundary::span(Category::HaltResume);
                self.library.notify_discontinuity()?;
            }
            let mut state = self.state.lock().unwrap_or_else(|e| e.into_inner());
            state.limit = if limit > &now {
                Some((limit.clone(), numeric::float(limit)?))
            } else {
                None
            };
            state.earliest = None;
            state.notes.clear();
            state.cross.clear();
            drop(state);
            let arrival = loop {
                let before = self
                    .state
                    .lock()
                    .unwrap_or_else(|e| e.into_inner())
                    .monitors
                    .last_time
                    .clone();
                {
                    let _span = boundary::span(Category::HaltResume);
                    self.stops(limit)?;
                }
                {
                    let _span = boundary::span(Category::Solver);
                    self.library.command("resume")?;
                }
                {
                    let _span = boundary::span(Category::HaltResume);
                    self.library.clear_command_history()?;
                }
                let state = self.state.lock().unwrap_or_else(|e| e.into_inner());
                self.integrated = state.source_values.clone();
                let arrival = AnalogArrival {
                    time: state
                        .earliest
                        .clone()
                        .unwrap_or_else(|| state.monitors.last_time.clone()),
                    notifications: state.notes.clone(),
                    cross_notifications: state.cross.clone(),
                };
                let progress = state.monitors.last_time > before;
                drop(state);
                if self.config.policy.cross.is_empty()
                    || !arrival.notifications.is_empty()
                    || !arrival.cross_notifications.is_empty()
                    || arrival.time >= *limit
                {
                    break arrival;
                }
                if !progress {
                    return Err(error(
                        "source crossing continuation made no accepted progress",
                    ));
                }
            };
            let mut arrival = arrival;
            let mut state = self.state.lock().unwrap_or_else(|e| e.into_inner());
            state.limit = None;
            if arrival.notifications.is_empty()
                && arrival.cross_notifications.is_empty()
                && arrival.time != *limit
            {
                let tolerance = native_time(1024.0 * ulp(numeric::float(limit)?))?;
                if numeric::distance(limit, &arrival.time) <= tolerance {
                    arrival.time = limit.clone();
                    state.monitors.last_time = limit.clone();
                }
            }
            if state.monitors.last_time > *limit {
                return Err(error("native solver advanced past requested limit"));
            }
            drop(state);
            self.accept_arrival(arrival.time.clone())?;
            Ok(arrival)
        })();
        self.failure(result)
    }
    fn apply_updates(
        &mut self,
        time: &PhysicalTime,
        updates: &[D2AUpdate],
    ) -> Result<(), WorkerError> {
        self.active()?;
        let mut state = self.state.lock().unwrap_or_else(|e| e.into_inner());
        if time != &state.monitors.last_time {
            return Err(error("D2A time differs from stopped native time"));
        }
        let mut seen = BTreeSet::new();
        let mut validated = BTreeMap::new();
        for u in updates {
            if !seen.insert(&u.bridge_id) {
                return Err(error("duplicate D2A update"));
            }
            let binding = self
                .config
                .bindings
                .d2a
                .iter()
                .find(|b| b.id == u.bridge_id)
                .ok_or_else(|| error("unknown D2A bridge"))?;
            if binding.channel != u.channel || !state.source_values.contains_key(&u.channel) {
                return Err(error("D2A update channel mismatch"));
            }
            let value = u.value.finite_f64()?;
            if !self.config.bindings.sampled_real.is_empty()
                && time.is_zero()
                && value != state.source_values[&u.channel]
            {
                return Err(error("sampled time-zero D2A must match DC operating point"));
            }
            validated.insert(u.channel.clone(), value);
        }
        state.source_values.extend(validated);
        Ok(())
    }
    fn reevaluate(&mut self, time: &PhysicalTime) -> Result<AnalogArrival, WorkerError> {
        self.active()?;
        let mut state = self.state.lock().unwrap_or_else(|e| e.into_inner());
        if time != &state.monitors.last_time {
            return Err(error("reevaluation cannot advance native time"));
        }
        let ideal = self
            .runtime_deck
            .ideal
            .iter()
            .map(|(node, channel)| (node.clone(), state.source_values[channel]))
            .collect();
        state.monitors.reevaluate(&ideal)
    }
    fn sample_at(&mut self, time: &PhysicalTime) -> Result<Vec<SampledReal>, WorkerError> {
        self.active()?;
        if self.arrival_time.as_ref() != Some(time) {
            return Err(error("sample time must match accepted arrival"));
        }
        self.config
            .bindings
            .sampled_real
            .iter()
            .map(|b| {
                let node = &self
                    .config
                    .policy
                    .sampled_real
                    .iter()
                    .find(|c| c.channel == b.channel)
                    .ok_or_else(|| error("sample channel is not configured"))?
                    .node;
                Ok(SampledReal {
                    bridge_id: b.id.clone(),
                    value: self.voltage_at(node, time)?,
                })
            })
            .collect()
    }
}
fn load_model(library: &mut NgspiceLibrary, model: &Path) -> Result<(), WorkerError> {
    static NEXT: AtomicU64 = AtomicU64::new(0);
    let dir = std::env::temp_dir().join(format!(
        "amsforge-native-osdi-{}-{}",
        std::process::id(),
        NEXT.fetch_add(1, Ordering::Relaxed)
    ));
    std::fs::create_dir(&dir)?;
    let link = dir.join("model.osdi");
    let result = (|| {
        std::os::unix::fs::symlink(std::fs::canonicalize(model)?, &link)?;
        library.command(&format!("osdi {}", link.display()))
    })();
    let _ = std::fs::remove_file(link);
    let _ = std::fs::remove_dir(dir);
    result
}
fn verify_solver(bytes: &[u8], p: &crate::policy::SolverPrecision) -> Result<(), WorkerError> {
    let expected = BTreeMap::from([
        ("reltol", p.reltol.finite_f64()?),
        ("abstol", p.abstol.finite_f64()?),
        ("vntol", p.vntol.finite_f64()?),
    ]);
    let mut actual = BTreeMap::new();
    for line in std::str::from_utf8(bytes)
        .map_err(|_| error("non UTF-8 solver readback"))?
        .lines()
    {
        let line = line.trim().strip_prefix("stdout ").unwrap_or(line.trim());
        let Some((left, right)) = line.split_once('=') else {
            continue;
        };
        let words: Vec<_> = left.split_whitespace().collect();
        if words.is_empty() {
            continue;
        }
        let name = words[0].to_ascii_lowercase();
        let Some(key) = expected.keys().find(|s| **s == name) else {
            continue;
        };
        if words.len() > 2
            || words.len() == 2
                && words[1]
                    != (if name == "vntol" {
                        "(voltage)"
                    } else {
                        "(current)"
                    })
        {
            return Err(error("invalid native solver quantity label"));
        }
        let value = right
            .trim()
            .parse::<f64>()
            .map_err(|_| error("invalid native solver precision"))?;
        if actual.insert(*key, value).is_some() {
            return Err(error("duplicate solver precision readback"));
        }
    }
    if actual != expected {
        return Err(error("solver precision native readback mismatch"));
    }
    Ok(())
}

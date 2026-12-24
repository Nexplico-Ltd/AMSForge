// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use super::json::{error, integer, obj, semantic_digest, text, Json as J};
use crate::{error::WorkerError, policy::SourceSpan};
use amsforge_rust_runtime::physical_time::PhysicalTime;
use num_bigint::BigUint;
use num_traits::Zero;
use std::collections::{BTreeMap, BTreeSet};
#[derive(Clone, Debug)]
pub struct RequestedGrid {
    pub start: PhysicalTime,
    pub step: PhysicalTime,
    pub stop: PhysicalTime,
}
#[derive(Clone, Debug)]
pub struct RecordingPolicy {
    pub schema_version: String,
    pub accepted_analog_samples: bool,
    pub requested_times: Vec<PhysicalTime>,
    pub requested_grid: Option<RequestedGrid>,
}
pub fn wire(v: &J) -> Result<PhysicalTime, WorkerError> {
    let a = v.array()?;
    if a.len() != 2 {
        return Err(error("invalid prepared recording time"));
    }
    PhysicalTime::from_wire([a[0].text()?.into(), a[1].text()?.into()]).map_err(Into::into)
}
pub fn time_data(t: &PhysicalTime) -> J {
    obj([
        ("numerator", integer(t.numerator().clone())),
        ("denominator", integer(t.denominator().clone())),
    ])
}
pub fn natural(v: &J) -> Result<BigUint, WorkerError> {
    v.integer()?
        .to_biguint()
        .ok_or_else(|| error("expected nonnegative recording integer"))
}
pub fn rational(v: &J) -> Result<PhysicalTime, WorkerError> {
    v.fields(&["numerator", "denominator"])?;
    let n = natural(v.get("numerator")?)?;
    let d = natural(v.get("denominator")?)?;
    let t = PhysicalTime::new(n.clone(), d.clone())?;
    if t.numerator() != &n || t.denominator() != &d {
        return Err(error("recording time must be reduced"));
    }
    Ok(t)
}
pub fn difference(a: &PhysicalTime, b: &PhysicalTime) -> PhysicalTime {
    PhysicalTime::new(
        a.numerator() * b.denominator() - b.numerator() * a.denominator(),
        a.denominator() * b.denominator(),
    )
    .expect("ordered exact time difference")
}
impl RecordingPolicy {
    pub fn from_prepared(v: &J) -> Result<Self, WorkerError> {
        v.fields(&[
            "schema_version",
            "accepted_analog_samples",
            "requested_times",
            "requested_grid",
        ])?;
        let grid = v.get("requested_grid")?;
        Ok(Self {
            schema_version: v.get("schema_version")?.text()?.into(),
            accepted_analog_samples: v.get("accepted_analog_samples")?.boolean()?,
            requested_times: v
                .get("requested_times")?
                .array()?
                .iter()
                .map(wire)
                .collect::<Result<_, _>>()?,
            requested_grid: if matches!(grid, J::Null) {
                None
            } else {
                grid.fields(&["start", "step", "stop"])?;
                Some(RequestedGrid {
                    start: wire(grid.get("start")?)?,
                    step: wire(grid.get("step")?)?,
                    stop: wire(grid.get("stop")?)?,
                })
            },
        })
    }
    pub fn validate(&self, horizon: &PhysicalTime) -> Result<(), WorkerError> {
        if self.schema_version != "1.0"
            || self.requested_times.windows(2).any(|w| w[0] >= w[1])
            || self.requested_times.last().is_some_and(|t| t > horizon)
        {
            return Err(error("invalid recording policy or requested times"));
        }
        if let Some(g) = &self.requested_grid {
            if !self.requested_times.is_empty()
                || g.step.is_zero()
                || g.stop < g.start
                || g.stop > *horizon
            {
                return Err(error("invalid requested recording grid"));
            }
        }
        Ok(())
    }
    pub fn requested_count(&self) -> BigUint {
        if let Some(g) = &self.requested_grid {
            let span = difference(&g.stop, &g.start);
            (span.numerator() * g.step.denominator()) / (span.denominator() * g.step.numerator())
                + 1u32
        } else {
            self.requested_times.len().into()
        }
    }
    pub fn iter_requested(
        &self,
        horizon: &PhysicalTime,
    ) -> Result<Box<dyn Iterator<Item = Result<PhysicalTime, WorkerError>>>, WorkerError> {
        self.validate(horizon)?;
        if let Some(g) = &self.requested_grid {
            let (mut next, step, stop) = (g.start.clone(), g.step.clone(), g.stop.clone());
            Ok(Box::new(std::iter::from_fn(move || {
                if next > stop {
                    return None;
                }
                let value = next.clone();
                next = next.add(&step);
                Some(Ok(value))
            })))
        } else {
            Ok(Box::new(self.requested_times.clone().into_iter().map(Ok)))
        }
    }
    pub fn data(&self) -> J {
        obj([
            ("schema_version", text(&self.schema_version)),
            (
                "accepted_analog_samples",
                J::Bool(self.accepted_analog_samples),
            ),
            (
                "requested_times",
                J::Array(self.requested_times.iter().map(time_data).collect()),
            ),
            (
                "requested_grid",
                self.requested_grid.as_ref().map_or(J::Null, |g| {
                    obj([
                        ("start", time_data(&g.start)),
                        ("step", time_data(&g.step)),
                        ("stop", time_data(&g.stop)),
                    ])
                }),
            ),
        ])
    }
    fn identity(&self) -> J {
        let pair = |t: &PhysicalTime| {
            J::Array(vec![
                integer(t.numerator().clone()),
                integer(t.denominator().clone()),
            ])
        };
        J::Array(vec![
            J::Bool(self.accepted_analog_samples),
            J::Array(self.requested_times.iter().map(pair).collect()),
            self.requested_grid.as_ref().map_or(J::Null, |g| {
                J::Array([&g.start, &g.step, &g.stop].into_iter().map(pair).collect())
            }),
        ])
    }
}
#[derive(Clone, Debug)]
pub struct RecordedSignal {
    pub signal_id: String,
    pub operation: String,
    pub kind: String,
    pub value_type: String,
    pub canonical_path: Vec<String>,
    pub aliases: Vec<Vec<String>>,
    pub source_locations: Vec<SourceSpan>,
}
#[derive(Clone, Debug)]
pub struct EventBinding {
    pub signal_id: String,
    pub target: String,
}
#[derive(Clone, Debug)]
pub struct BridgeBinding {
    pub signal_id: String,
    pub bridge_id: String,
    pub direction: String,
}
#[derive(Clone, Debug)]
pub struct AnalogBinding {
    pub key: String,
    pub node: String,
    pub proof: String,
}
#[derive(Clone, Debug)]
pub struct RecordingSpec {
    pub plan: J,
    pub policy: RecordingPolicy,
    pub signals: Vec<RecordedSignal>,
    pub event_bindings: Vec<EventBinding>,
    pub bridge_bindings: Vec<BridgeBinding>,
    pub analog_bindings: Vec<AnalogBinding>,
    pub fingerprint: String,
    pub horizon: PhysicalTime,
}
pub fn digest(v: &str) -> bool {
    v.len() == 64
        && v.bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}
pub fn signal_id(v: &str) -> bool {
    v.strip_prefix("sig_").is_some_and(digest)
}
fn strings(v: &J) -> Result<Vec<String>, WorkerError> {
    v.array()?
        .iter()
        .map(|v| v.text().map(str::to_owned))
        .collect()
}
impl RecordingSpec {
    pub fn from_prepared(bytes: &[u8], horizon: PhysicalTime) -> Result<Self, WorkerError> {
        let root = J::parse(bytes)?;
        root.fields(&[
            "plan",
            "policy",
            "signals",
            "event_bindings",
            "bridge_bindings",
            "analog_bindings",
            "fingerprint",
        ])?;
        let policy = RecordingPolicy::from_prepared(root.get("policy")?)?;
        policy.validate(&horizon)?;
        let plan = root.get("plan")?.clone();
        validate_plan(&plan)?;
        let mut signals = Vec::new();
        for s in root.get("signals")?.array()? {
            s.fields(&[
                "signal_id",
                "operation",
                "kind",
                "value_type",
                "canonical_path",
                "aliases",
                "source_locations",
            ])?;
            let mut spans = Vec::new();
            for span in s.get("source_locations")?.array()? {
                let span: SourceSpan = serde_json::from_slice(&span.bytes()?)?;
                span.validate()?;
                spans.push(span);
            }
            signals.push(RecordedSignal {
                signal_id: s.get("signal_id")?.text()?.into(),
                operation: s.get("operation")?.text()?.into(),
                kind: s.get("kind")?.text()?.into(),
                value_type: s.get("value_type")?.text()?.into(),
                canonical_path: strings(s.get("canonical_path")?)?,
                aliases: s
                    .get("aliases")?
                    .array()?
                    .iter()
                    .map(strings)
                    .collect::<Result<_, _>>()?,
                source_locations: spans,
            });
        }
        let mut events = Vec::new();
        for b in root.get("event_bindings")?.array()? {
            b.fields(&["signal_id", "target"])?;
            events.push(EventBinding {
                signal_id: b.get("signal_id")?.text()?.into(),
                target: b.get("target")?.text()?.into(),
            });
        }
        let mut bridges = Vec::new();
        for b in root.get("bridge_bindings")?.array()? {
            b.fields(&["signal_id", "bridge_id", "direction"])?;
            bridges.push(BridgeBinding {
                signal_id: b.get("signal_id")?.text()?.into(),
                bridge_id: b.get("bridge_id")?.text()?.into(),
                direction: b.get("direction")?.text()?.into(),
            });
        }
        let mut analog = Vec::new();
        for b in root.get("analog_bindings")?.array()? {
            b.fields(&["key", "node", "proof"])?;
            analog.push(AnalogBinding {
                key: b.get("key")?.text()?.into(),
                node: b.get("node")?.text()?.into(),
                proof: b.get("proof")?.text()?.into(),
            });
        }
        let spec = Self {
            plan,
            policy,
            signals,
            event_bindings: events,
            bridge_bindings: bridges,
            analog_bindings: analog,
            fingerprint: root.get("fingerprint")?.text()?.into(),
            horizon,
        };
        spec.validate()?;
        Ok(spec)
    }
    pub fn validate(&self) -> Result<(), WorkerError> {
        self.policy.validate(&self.horizon)?;
        validate_plan(&self.plan)?;
        if self.signals.is_empty() {
            return Err(error("recording requires selected signals"));
        }
        let mut ids = BTreeSet::new();
        for s in &self.signals {
            if !signal_id(&s.signal_id)
                || !ids.insert(&s.signal_id)
                || !["event_value", "bridge_value", "voltage"].contains(&s.operation.as_str())
                || !["integer", "real"].contains(&s.value_type.as_str())
                || !["event_variable", "bridge_signal", "electrical_node"]
                    .contains(&s.kind.as_str())
                || s.canonical_path.is_empty()
                || s.canonical_path
                    .iter()
                    .chain(s.aliases.iter().flatten())
                    .any(String::is_empty)
            {
                return Err(error("invalid recorded signal"));
            }
        }
        let planned: BTreeSet<_> = self
            .plan
            .get("probes")?
            .array()?
            .iter()
            .map(|p| {
                Ok((
                    p.get("signal_id")?.text()?.to_owned(),
                    p.get("operation")?.text()?.to_owned(),
                ))
            })
            .collect::<Result<_, WorkerError>>()?;
        if planned
            != self
                .signals
                .iter()
                .map(|s| (s.signal_id.clone(), s.operation.clone()))
                .collect()
        {
            return Err(error("recorded signals differ from validated plan"));
        }
        let mut bound = BTreeSet::new();
        let mut targets = BTreeSet::new();
        for b in &self.event_bindings {
            if b.target.is_empty()
                || !targets.insert(&b.target)
                || !bound.insert(&b.signal_id)
                || !self
                    .signals
                    .iter()
                    .any(|s| s.signal_id == b.signal_id && s.operation == "event_value")
            {
                return Err(error("invalid event recording binding"));
            }
        }
        let mut bridge_ids = BTreeSet::new();
        for b in &self.bridge_bindings {
            if b.bridge_id.is_empty()
                || !bridge_ids.insert(&b.bridge_id)
                || !["a2d", "d2a", "sampled_real"].contains(&b.direction.as_str())
                || !bound.insert(&b.signal_id)
                || !self
                    .signals
                    .iter()
                    .any(|s| s.signal_id == b.signal_id && s.operation == "bridge_value")
            {
                return Err(error("invalid bridge recording binding"));
            }
        }
        for b in &self.analog_bindings {
            if b.node.is_empty()
                || !["model_input", "model_output", "capacitor_state"].contains(&b.proof.as_str())
                || !bound.insert(&b.key)
                || !self.signals.iter().any(|s| {
                    s.signal_id == b.key && s.operation == "voltage" && s.value_type == "real"
                })
            {
                return Err(error("invalid analog recording binding"));
            }
        }
        if bound.len() != self.signals.len()
            || (self.policy.accepted_analog_samples || !self.policy.requested_count().is_zero())
                != !self.analog_bindings.is_empty()
        {
            return Err(error("recording bindings or acquisition policy mismatch"));
        }
        let expected = semantic_digest(
            "recording-preparation-v1",
            J::Array(vec![
                self.plan.get("fingerprint")?.clone(),
                self.policy.identity(),
            ]),
        )?;
        if self.fingerprint != expected {
            return Err(error("recording preparation fingerprint mismatch"));
        }
        Ok(())
    }
    pub fn signal(&self, id: &str) -> Result<&RecordedSignal, WorkerError> {
        self.signals
            .iter()
            .find(|s| s.signal_id == id)
            .ok_or_else(|| error("unknown recorded signal"))
    }
    pub fn expected_counts(&self) -> BTreeMap<(String, String), BigUint> {
        let mut counts = BTreeMap::new();
        for s in &self.signals {
            let kinds: &[&str] = match s.operation.as_str() {
                "event_value" => &["initial", "event_commit"],
                "bridge_value" => &["bridge_transfer"],
                _ => &["accepted_analog", "requested_analog"],
            };
            for k in kinds {
                if *k == "accepted_analog" && !self.policy.accepted_analog_samples
                    || *k == "requested_analog" && self.policy.requested_count().is_zero()
                {
                    continue;
                }
                counts.insert((s.signal_id.clone(), (*k).into()), 0u32.into());
            }
        }
        counts
    }
}
fn validate_plan(plan: &J) -> Result<(), WorkerError> {
    plan.fields(&[
        "_type",
        "requests",
        "probes",
        "bindings",
        "capabilities",
        "elaboration_fingerprint",
        "backend_fingerprint",
        "registry_fingerprint",
        "fingerprint",
        "normalization_version",
        "schema_version",
    ])?;
    if plan.get("_type")?.text()? != "ValidatedProbePlan"
        || plan.get("schema_version")?.text()? != "1.0"
        || plan.get("normalization_version")?.text()? != "1"
        || plan.get("requests")?.array()?.is_empty()
        || plan.get("probes")?.array()?.is_empty()
    {
        return Err(error("unsupported validated recording plan"));
    }
    validate_tagged(plan)?;
    for name in [
        "elaboration_fingerprint",
        "backend_fingerprint",
        "registry_fingerprint",
        "fingerprint",
    ] {
        if !digest(plan.get(name)?.text()?) {
            return Err(error("invalid validated plan digest"));
        }
    }
    let mut requests = BTreeMap::new();
    for request in plan.get("requests")?.array()? {
        let mut request = request.clone();
        if let J::Object(fields) = &mut request {
            fields.insert("source_location".into(), J::Null);
        }
        requests.insert(request.typed().bytes()?, request);
    }
    let mut probes = Vec::new();
    let mut ids = BTreeSet::new();
    for p in plan.get("probes")?.array()? {
        let id = p.get("signal_id")?.text()?;
        let op = p.get("operation")?.text()?;
        if !signal_id(id) || !ids.insert((id.to_owned(), op.to_owned())) {
            return Err(error("invalid or duplicate validated probes"));
        }
        probes.push(J::Array(vec![
            p.get("signal_id")?.clone(),
            p.get("entity_key")?.clone(),
            p.get("operation")?.clone(),
            p.get("selected_aliases")?.clone(),
        ]));
    }
    for key in ["bindings", "capabilities"] {
        for b in plan.get(key)?.array()? {
            if !ids.contains(&(
                b.get("signal_id")?.text()?.into(),
                b.get("operation")?.text()?.into(),
            )) || key == "capabilities" && !b.get("observable")?.boolean()?
            {
                return Err(error("dangling or unsupported recording plan capability"));
            }
        }
    }
    let semantics = J::Array(vec![
        J::Array(requests.into_values().collect()),
        J::Array(probes),
        plan.get("bindings")?.clone(),
        plan.get("capabilities")?.clone(),
        plan.get("elaboration_fingerprint")?.clone(),
        plan.get("backend_fingerprint")?.clone(),
        plan.get("registry_fingerprint")?.clone(),
        plan.get("normalization_version")?.clone(),
    ]);
    if semantic_digest("validated-plan", semantics)? != plan.get("fingerprint")?.text()? {
        return Err(error("validated recording plan fingerprint mismatch"));
    }
    Ok(())
}
fn validate_tagged(v: &J) -> Result<(), WorkerError> {
    match v {
        J::Array(a) => {
            for v in a {
                validate_tagged(v)?;
            }
        }
        J::Object(o) => {
            let tag = v.get("_type")?.text()?;
            let fields: &[&str] = match tag {
                "ValidatedProbePlan" => &[
                    "requests",
                    "probes",
                    "bindings",
                    "capabilities",
                    "elaboration_fingerprint",
                    "backend_fingerprint",
                    "registry_fingerprint",
                    "fingerprint",
                    "normalization_version",
                    "schema_version",
                ],
                "ProbeRequest" => &["selector", "operation", "source_location"],
                "HierarchicalSelector" => &["segments"],
                "Identifier" | "EscapedIdentifier" => &["value"],
                "WildcardSingle" | "WildcardRecursive" => &[],
                "ResolvedProbe" => &[
                    "signal_id",
                    "entity_key",
                    "operation",
                    "selected_aliases",
                    "selection_sources",
                ],
                "SelectionSource" => &[
                    "original_selector",
                    "canonical_selector",
                    "selected_path",
                    "signal_id",
                    "operation",
                    "source_location",
                ],
                "BackendBinding" => &["signal_id", "operation", "backend", "role", "key"],
                "CapabilityResult" => &[
                    "signal_id",
                    "operation",
                    "backend",
                    "observable",
                    "reason_code",
                    "message",
                    "constraints",
                ],
                "SourceSpan" => &["path", "start", "end"],
                "SourcePosition" => &["offset", "line", "column"],
                _ => return Err(error("unknown typed recording plan record")),
            };
            if o.len() != fields.len() + 1 || fields.iter().any(|k| !o.contains_key(*k)) {
                return Err(error("unexpected typed recording plan fields"));
            }
            if tag == "Identifier" {
                let s = v.get("value")?.text()?;
                let mut chars = s.chars();
                if !chars
                    .next()
                    .is_some_and(|c| c.is_ascii_alphabetic() || c == '_')
                    || !chars.all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '$')
                {
                    return Err(error("invalid probe identifier"));
                }
            }
            if tag == "EscapedIdentifier" {
                let s = v.get("value")?.text()?;
                if s.is_empty() || !s.bytes().all(|b| (33..=126).contains(&b)) {
                    return Err(error("invalid escaped probe identifier"));
                }
            }
            if tag == "HierarchicalSelector" && v.get("segments")?.array()?.is_empty() {
                return Err(error("empty probe selector"));
            }
            match tag {
                "ValidatedProbePlan" => {
                    for (field, expected) in [
                        ("requests", "ProbeRequest"),
                        ("probes", "ResolvedProbe"),
                        ("bindings", "BackendBinding"),
                        ("capabilities", "CapabilityResult"),
                    ] {
                        for item in v.get(field)?.array()? {
                            expect_tag(item, expected)?;
                        }
                    }
                }
                "ProbeRequest" => {
                    expect_tag(v.get("selector")?, "HierarchicalSelector")?;
                    v.get("operation")?.text()?;
                    optional_span(v.get("source_location")?)?;
                }
                "HierarchicalSelector" => {
                    for segment in v.get("segments")?.array()? {
                        if ![
                            "Identifier",
                            "EscapedIdentifier",
                            "WildcardSingle",
                            "WildcardRecursive",
                        ]
                        .contains(&segment.get("_type")?.text()?)
                        {
                            return Err(error("invalid selector segment type"));
                        }
                    }
                }
                "ResolvedProbe" => {
                    for k in ["signal_id", "operation"] {
                        v.get(k)?.text()?;
                    }
                    untyped_tuple(v.get("entity_key")?)?;
                    paths(v.get("selected_aliases")?)?;
                    for source in v.get("selection_sources")?.array()? {
                        expect_tag(source, "SelectionSource")?;
                    }
                }
                "SelectionSource" => {
                    for k in ["original_selector", "signal_id", "operation"] {
                        v.get(k)?.text()?;
                    }
                    expect_tag(v.get("canonical_selector")?, "HierarchicalSelector")?;
                    strings(v.get("selected_path")?)?;
                    optional_span(v.get("source_location")?)?;
                }
                "BackendBinding" => {
                    for k in ["signal_id", "operation", "backend", "role"] {
                        v.get(k)?.text()?;
                    }
                    untyped_tuple(v.get("key")?)?;
                }
                "CapabilityResult" => {
                    for k in [
                        "signal_id",
                        "operation",
                        "backend",
                        "reason_code",
                        "message",
                    ] {
                        v.get(k)?.text()?;
                    }
                    v.get("observable")?.boolean()?;
                    strings(v.get("constraints")?)?;
                }
                "SourcePosition" => {
                    for k in ["offset", "line", "column"] {
                        let n = natural(v.get(k)?)?;
                        if k != "offset" && n.is_zero() {
                            return Err(error("invalid probe source position"));
                        }
                    }
                }
                "SourceSpan" => {
                    v.get("path")?.text()?;
                    for k in ["start", "end"] {
                        expect_tag(v.get(k)?, "SourcePosition")?;
                    }
                    if v.get("end")?.get("offset")?.integer()?
                        < v.get("start")?.get("offset")?.integer()?
                    {
                        return Err(error("invalid probe source span"));
                    }
                }
                _ => (),
            }
            for (k, child) in o {
                if k != "_type" {
                    validate_tagged(child)?;
                }
            }
        }
        _ => (),
    }
    Ok(())
}
fn expect_tag(v: &J, tag: &str) -> Result<(), WorkerError> {
    if v.get("_type")?.text()? != tag {
        return Err(error("recording plan record type mismatch"));
    }
    Ok(())
}
fn optional_span(v: &J) -> Result<(), WorkerError> {
    if !matches!(v, J::Null) {
        expect_tag(v, "SourceSpan")?;
    }
    Ok(())
}
fn paths(v: &J) -> Result<(), WorkerError> {
    for p in v.array()? {
        strings(p)?;
    }
    Ok(())
}
fn untyped_tuple(v: &J) -> Result<(), WorkerError> {
    for value in v.array()? {
        match value {
            J::Array(_) => untyped_tuple(value)?,
            J::Object(_) => return Err(error("semantic tuples cannot contain records")),
            _ => (),
        }
    }
    Ok(())
}
pub fn span_data(span: &SourceSpan) -> J {
    let pos = |p: &crate::policy::Position| {
        obj([
            ("_type", text("SourcePosition")),
            ("offset", integer(p.offset)),
            ("line", integer(p.line)),
            ("column", integer(p.column)),
        ])
    };
    obj([
        ("_type", text("SourceSpan")),
        ("path", text(&span.path)),
        ("start", pos(&span.start)),
        ("end", pos(&span.end)),
    ])
}
pub fn signal_data(s: &RecordedSignal) -> J {
    obj([
        ("_type", text("RecordedSignal")),
        ("signal_id", text(&s.signal_id)),
        ("operation", text(&s.operation)),
        ("kind", text(&s.kind)),
        ("value_type", text(&s.value_type)),
        (
            "canonical_path",
            J::Array(s.canonical_path.iter().map(text).collect()),
        ),
        (
            "aliases",
            J::Array(
                s.aliases
                    .iter()
                    .map(|p| J::Array(p.iter().map(text).collect()))
                    .collect(),
            ),
        ),
        (
            "source_locations",
            J::Array(s.source_locations.iter().map(span_data).collect()),
        ),
    ])
}

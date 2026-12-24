// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Rendered trace lines and the private protocol 3 frame.
//!
//! Python derives one line template per trace record shape from the real sink encoder, so
//! rendering only fills numeric fields and byte identity holds by construction. The
//! canonical templates below (sorted keys, compact separators) are the project-route
//! default and a cross-check for the Python derivation.
use crate::{
    program::{program_error, Program},
    queue::{Event, Phase},
    render,
    values::{RuntimeError, Value},
};
use num_bigint::BigUint;
use serde::Deserialize;
use serde_json::{json, Value as Json};
use std::collections::{HashMap, HashSet};

pub const PROTOCOL: u32 = 4;

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Field {
    Delta,
    InsertionSequence,
    Tick,
    Value,
    CapturedSequence,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct EventSpec {
    pub id: String,
    pub phase: String,
    pub segments: Vec<String>,
    pub fields: Vec<Field>,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AssignmentSpec {
    pub process_id: String,
    pub statement_id: String,
    pub target: String,
    pub segments: Vec<String>,
    pub fields: Vec<Field>,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CapturedSpec {
    pub segments: Vec<String>,
    pub fields: Vec<Field>,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TemplateSet {
    pub events: Vec<EventSpec>,
    pub assignments: Vec<AssignmentSpec>,
    pub captured_event: Option<CapturedSpec>,
}

struct Compiled {
    segments: Vec<Vec<u8>>,
    fields: Vec<Field>,
    static_bytes: usize,
}

struct AssignmentTemplate {
    line: Compiled,
    process_id: String,
    target: usize,
    commit_static_bytes: usize,
}

pub struct Templates {
    events: HashMap<String, [Option<Compiled>; 2]>,
    captured_event: Option<Compiled>,
    assignments: HashMap<String, AssignmentTemplate>,
    max_event_bytes: usize,
    max_assignment_bytes: usize,
    max_commit_bytes: usize,
    max_error_bytes: usize,
}

fn phase_index(phase: Phase) -> usize {
    match phase {
        Phase::Active => 0,
        Phase::Nba => 1,
    }
}

fn compile(
    segments: &[String],
    fields: &[Field],
    required: &[Field],
    what: &str,
) -> Result<Compiled, RuntimeError> {
    let bad = |detail: &str| program_error(format!("invalid trace template for {what}: {detail}"), 0);
    if segments.len() != fields.len() + 1 {
        return Err(bad("segment and field counts disagree"));
    }
    let mut seen = HashSet::new();
    for f in fields {
        if !required.contains(f) || !seen.insert(*f as u8) {
            return Err(bad("unexpected or repeated field"));
        }
    }
    if seen.len() != required.len() {
        return Err(bad("missing field"));
    }
    Ok(Compiled {
        segments: segments.iter().map(|s| s.as_bytes().to_vec()).collect(),
        fields: fields.to_vec(),
        static_bytes: segments.iter().map(|s| s.len()).sum::<usize>() + 1,
    })
}

/// Owner process index for every assignment-like statement, in source order.
fn statement_owners(program: &Program) -> Vec<(usize, usize, usize)> {
    fn walk(program: &Program, block: usize, process: usize, out: &mut Vec<(usize, usize, usize)>) {
        for (position, s) in program.blocks[block].iter().enumerate() {
            if matches!(s.op.as_str(), "assign" | "nba" | "delayed_update") {
                out.push((process, block, position));
            }
            for child in [s.then_block, s.else_block].into_iter().flatten() {
                walk(program, child, process, out);
            }
            for item in s.items.iter().flatten() {
                walk(program, item.block, process, out);
            }
        }
    }
    let mut out = Vec::new();
    for (i, p) in program.processes.iter().enumerate() {
        walk(program, p.block, i, &mut out);
    }
    out
}

fn quoted(text: &str) -> String {
    serde_json::to_string(text).expect("strings serialize")
}

impl Templates {
    /// Sorted-key compact JSON, matching the project-route `TraceSink` encoder.
    pub fn canonical(program: &Program) -> Self {
        let mut set = TemplateSet::default();
        let event = |id: &str, phase: &str| EventSpec {
            id: id.to_string(),
            phase: phase.to_string(),
            segments: vec![
                "{\"delta\":".into(),
                format!(",\"event_id\":{},\"insertion_sequence\":", quoted(id)),
                format!(",\"phase\":{},\"tick\":", quoted(phase)),
                "}".into(),
            ],
            fields: vec![Field::Delta, Field::InsertionSequence, Field::Tick],
        };
        for p in &program.processes {
            set.events.push(event(&p.id, "active"));
        }
        for (process, block, position) in statement_owners(program) {
            let s = &program.blocks[block][position];
            if s.op == "nba" {
                set.events.push(event(&s.id, "nonblocking-update"));
            }
            let target = &program.declarations[s.target.unwrap()].name;
            set.assignments.push(AssignmentSpec {
                process_id: program.processes[process].id.clone(),
                statement_id: s.id.clone(),
                target: target.clone(),
                segments: vec![
                    "{\"delta\":".into(),
                    format!(
                        ",\"process_id\":{},\"statement_id\":{},\"target\":{},\"tick\":",
                        quoted(&program.processes[process].id),
                        quoted(&s.id),
                        quoted(target)
                    ),
                    ",\"value\":".into(),
                    "}".into(),
                ],
                fields: vec![Field::Delta, Field::Tick, Field::Value],
            });
        }
        if statement_owners(program).iter().any(|(_,b,i)| program.blocks[*b][*i].op == "delayed_update") {
            set.captured_event = Some(CapturedSpec {
                segments: vec!["{\"delta\":".into(), ",\"event_id\":\"captured:".into(),
                    "\",\"insertion_sequence\":".into(), ",\"phase\":\"nonblocking-update\",\"tick\":".into(), "}".into()],
                fields: vec![Field::Delta,Field::CapturedSequence,Field::InsertionSequence,Field::Tick],
            });
        }
        Self::build(program, &set).expect("canonical templates are valid")
    }

    /// Conservative next-step bound: either an event or one assignment/commit pair.
    /// It is independent of branch traversal, so checking it never executes future work.
    pub fn step_bytes_bound(&self, event: &Event, sequence: &BigUint, watched: bool) -> usize {
        let coordinate = natural_bytes_bound(&event.tick) + natural_bytes_bound(&event.delta);
        let captured_bytes = if event.id.starts_with("captured:") { event.id.len() } else { 0 };
        let event_bytes = self.max_event_bytes + coordinate + natural_bytes_bound(&event.sequence) + captured_bytes;
        let commit_bytes = if watched {
            self.max_commit_bytes + coordinate + natural_bytes_bound(sequence)
                + natural_bytes_bound(&event.sequence)
        } else { 0 };
        event_bytes.max(self.max_assignment_bytes + coordinate + 24 + commit_bytes)
            .max(self.max_error_bytes + coordinate + natural_bytes_bound(&event.sequence))
            + 2 * (coordinate + natural_bytes_bound(&event.sequence))
    }

    pub fn write_captured_event(&self, out: &mut Vec<u8>, event: &Event, captured_sequence: &BigUint) -> Result<(), RuntimeError> {
        let line = self.captured_event.as_ref().ok_or_else(|| program_error("missing captured event template".into(),0))?;
        fill(line,out,&event.tick,&event.delta,Some(&event.sequence),None,Some(captured_sequence))
    }

    pub fn commit_static_bytes(&self, statement: &str) -> usize {
        self.assignments[statement].commit_static_bytes
    }

    pub fn build(program: &Program, set: &TemplateSet) -> Result<Self, RuntimeError> {
        let captured_event = set.captured_event.as_ref().map(|spec| compile(&spec.segments, &spec.fields,
            &[Field::Delta,Field::CapturedSequence,Field::InsertionSequence,Field::Tick],"captured event")).transpose()?;
        let needs_captured = statement_owners(program).iter().any(|(_,b,i)| program.blocks[*b][*i].op == "delayed_update");
        if needs_captured != captured_event.is_some() {
            return Err(program_error("captured event template presence disagrees with program".into(),0));
        }
        let mut events: HashMap<String, [Option<Compiled>; 2]> = HashMap::new();
        for e in &set.events {
            let slot = match e.phase.as_str() {
                "active" => 0,
                "nonblocking-update" => 1,
                _ => return Err(program_error(format!("unknown trace phase for {}", e.id), 0)),
            };
            let entry = events.entry(e.id.clone()).or_insert([None, None]);
            if entry[slot].is_some() {
                return Err(program_error(format!("duplicate trace template for {}", e.id), 0));
            }
            entry[slot] = Some(compile(
                &e.segments,
                &e.fields,
                &[Field::Delta, Field::InsertionSequence, Field::Tick],
                &e.id,
            )?);
        }
        let mut assignments = HashMap::new();
        let owners = statement_owners(program);
        let wanted: HashMap<&str, (usize, usize)> = owners
            .iter()
            .map(|(p, b, i)| (program.blocks[*b][*i].id.as_str(), (*p, program.blocks[*b][*i].target.unwrap())))
            .collect();
        for a in &set.assignments {
            let Some(&(process, target)) = wanted.get(a.statement_id.as_str()) else {
                return Err(program_error(format!("trace template for unknown statement {}", a.statement_id), 0));
            };
            if program.processes[process].id != a.process_id || program.declarations[target].name != a.target {
                return Err(program_error(format!("trace template identity mismatch for {}", a.statement_id), 0));
            }
            let line = compile(
                &a.segments,
                &a.fields,
                &[Field::Delta, Field::Tick, Field::Value],
                &a.statement_id,
            )?;
            let commit_static_bytes = quoted(&a.statement_id).len() + quoted(&a.process_id).len()
                + quoted(&a.target).len() + 96;
            if assignments
                .insert(a.statement_id.clone(), AssignmentTemplate { line, process_id: a.process_id.clone(), target, commit_static_bytes })
                .is_some()
            {
                return Err(program_error(format!("duplicate trace template for {}", a.statement_id), 0));
            }
        }
        let max_event_bytes = captured_event.as_ref().map_or(0,|c| c.static_bytes).max(events.values().flat_map(|pair| pair.iter().flatten())
            .map(|line| line.static_bytes).max().unwrap_or(0));
        let max_assignment_bytes = assignments.values().map(|t| t.line.static_bytes).max().unwrap_or(0);
        // Compact commit tuples carry three quoted identities, four natural numbers,
        // and bounded kind/value/phase strings plus punctuation.
        let max_commit_bytes = assignments.values().map(|t| t.commit_static_bytes).max().unwrap_or(0);
        // Runtime messages can contain an uninitialized or watched declaration name.
        let max_error_bytes = program.declarations.iter().map(|d| quoted(&d.name).len() + 128)
            .max().unwrap_or(128);
        let templates = Self { events, captured_event, assignments, max_event_bytes, max_assignment_bytes, max_commit_bytes, max_error_bytes };
        for p in &program.processes {
            if templates.events.get(&p.id).and_then(|e| e[0].as_ref()).is_none() {
                return Err(program_error(format!("missing active trace template for {}", p.id), 0));
            }
        }
        for (_, block, position) in &owners {
            let s = &program.blocks[*block][*position];
            if !templates.assignments.contains_key(&s.id) {
                return Err(program_error(format!("missing assignment trace template for {}", s.id), 0));
            }
            if s.op == "nba" && templates.events.get(&s.id).and_then(|e| e[1].as_ref()).is_none() {
                return Err(program_error(format!("missing update trace template for {}", s.id), 0));
            }
        }
        Ok(templates)
    }
}

fn fill(
    line: &Compiled,
    out: &mut Vec<u8>,
    tick: &BigUint,
    delta: &BigUint,
    sequence: Option<&BigUint>,
    value: Option<Value>,
    captured_sequence: Option<&BigUint>,
) -> Result<(), RuntimeError> {
    for (i, field) in line.fields.iter().enumerate() {
        out.extend_from_slice(&line.segments[i]);
        match field {
            Field::CapturedSequence => render::push_biguint(out, captured_sequence.expect("captured line")),
            Field::Tick => render::push_biguint(out, tick),
            Field::Delta => render::push_biguint(out, delta),
            Field::InsertionSequence => render::push_biguint(out, sequence.expect("event line")),
            Field::Value => match value.expect("assignment line") {
                Value::Integer(v) => render::push_int(out, v),
                Value::Real(v) => render::push_float(out, v),
                Value::Uninitialized => return Err(RuntimeError::new("assignment value is uninitialized", 0)),
            },
        }
    }
    out.extend_from_slice(&line.segments[line.fields.len()]);
    out.push(b'\n');
    Ok(())
}

/// One decimal digit per three bits overestimates log10(2), including zero.
fn natural_bytes_bound(value: &BigUint) -> usize {
    (value.bits() / 3 + 1) as usize
}

pub type Coordinate = (BigUint, BigUint, u8, BigUint);

/// Output accumulated for one `advance` call.
#[derive(Default)]
pub struct Batch {
    pub events: Vec<u8>,
    pub assignments: Vec<u8>,
    pub event_lines: usize,
    pub assignment_lines: usize,
    pub commit_count: usize,
    pub sequence_start: BigUint,
    pub first_event: Option<Coordinate>,
    pub last_event: Option<Coordinate>,
    commits: Vec<Json>,
    commit_bytes_bound: usize,
    pub error: Option<RuntimeError>,
}

impl Batch {
    pub fn new(sequence_start: BigUint) -> Self {
        Self { sequence_start, ..Self::default() }
    }
    pub fn records(&self) -> usize {
        self.event_lines + self.assignment_lines + self.commit_count
    }
    pub fn blob_bytes(&self) -> usize {
        self.events.len() + self.assignments.len()
    }
    /// Include compact watched tuples and fixed header fields, not just trace blobs.
    pub fn frame_bytes_bound(&self) -> usize {
        let coordinate = |c: &Coordinate| natural_bytes_bound(&c.0)
            + natural_bytes_bound(&c.1) + natural_bytes_bound(&c.3);
        self.blob_bytes() + self.commit_bytes_bound + 512
            + natural_bytes_bound(&self.sequence_start)
            + self.first_event.as_ref().map_or(0, coordinate)
            + self.last_event.as_ref().map_or(0, coordinate)
    }
    pub fn event(&mut self, templates: &Templates, e: &Event) -> Result<(), RuntimeError> {
        let line = templates.events.get(&e.id).and_then(|t| t[phase_index(e.phase)].as_ref());
        if let Some(line) = line {
            fill(line, &mut self.events, &e.tick, &e.delta, Some(&e.sequence), None, None)?;
        } else if let Some(text) = e.id.strip_prefix("captured:").filter(|text| !text.is_empty()
            && (*text == "0" || !text.starts_with('0')) && text.bytes().all(|b| b.is_ascii_digit())) {
            if e.phase != Phase::Nba { return Err(program_error("captured event has wrong phase".into(),0)); }
            let sequence = BigUint::parse_bytes(text.as_bytes(),10).unwrap();
            templates.write_captured_event(&mut self.events,e,&sequence)?;
        } else {
            return Err(RuntimeError { category: "engine".into(), message: format!("missing trace template for event {}", e.id), span_index: 0, has_source_span:false });
        }
        self.event_lines += 1;
        let coordinate = (e.tick.clone(), e.delta.clone(), phase_index(e.phase) as u8, e.sequence.clone());
        if self.first_event.is_none() {
            self.first_event = Some(coordinate.clone());
        }
        self.last_event = Some(coordinate);
        Ok(())
    }
    #[allow(clippy::too_many_arguments)]
    pub fn assignment(
        &mut self,
        templates: &Templates,
        statement_id: &str,
        process_id: &str,
        target: usize,
        value: Value,
        event: &Event,
    ) -> Result<(), RuntimeError> {
        let engine = |message: String| RuntimeError { category: "engine".into(), message, span_index: 0, has_source_span:false };
        let Some(t) = templates.assignments.get(statement_id) else {
            return Err(engine(format!("missing assignment trace template for {statement_id}")));
        };
        if t.process_id != process_id || t.target != target {
            return Err(engine(format!("assignment trace identity mismatch for {statement_id}")));
        }
        fill(&t.line, &mut self.assignments, &event.tick, &event.delta, None, Some(value), None)?;
        self.assignment_lines += 1;
        Ok(())
    }
    /// Count a commit; `watched` carries its compact tuple only when a consumer asked for it.
    #[allow(clippy::too_many_arguments)]
    pub fn commit(
        &mut self,
        watched: Option<&str>,
        identity_bytes: usize,
        value: Value,
        sequence: &BigUint,
        process_id: &str,
        statement_id: &str,
        event: &Event,
    ) {
        self.commit_count += 1;
        if let Some(target) = watched {
            let (kind, text) = match value {
                Value::Integer(v) => ("i", v.to_string()),
                Value::Real(v) => ("r", format!("{:016x}", v.to_bits())),
                Value::Uninitialized => ("u", String::new()),
            };
            self.commit_bytes_bound += identity_bytes
                + natural_bytes_bound(&event.tick) + natural_bytes_bound(sequence)
                + natural_bytes_bound(&event.delta) + natural_bytes_bound(&event.sequence);
            self.commits.push(json!([
                target,
                kind,
                text,
                event.tick.to_string(),
                sequence.to_string(),
                event.delta.to_string(),
                event.phase.name(),
                process_id,
                statement_id,
                event.sequence.to_string(),
            ]));
        }
    }
    /// `[u32 little-endian header length][header JSON][event lines][assignment lines]`
    pub fn frame(&self, status: &str, completed_dispatches: usize) -> Vec<u8> {
        let coordinate = |c: &Option<Coordinate>| match c {
            None => Json::Null,
            Some((t, d, p, s)) => json!([t.to_string(), d.to_string(), p, s.to_string()]),
        };
        let header = json!({
            "protocol": PROTOCOL,
            "status": status,
            "completed_dispatches": completed_dispatches,
            "event_lines": self.event_lines,
            "event_bytes": self.events.len(),
            "assignment_lines": self.assignment_lines,
            "assignment_bytes": self.assignments.len(),
            "commit_count": self.commit_count,
            "sequence_start": self.sequence_start.to_string(),
            "first_event": coordinate(&self.first_event),
            "last_event": coordinate(&self.last_event),
            "commits": self.commits,
            "error": self.error.as_ref().map(|e| json!({
                "category": e.category,
                "message": e.message,
                "span_index": e.span_index,
            })),
        });
        let header = serde_json::to_vec(&header).expect("header serializes");
        let mut out = Vec::with_capacity(4 + header.len() + self.blob_bytes());
        out.extend_from_slice(&(header.len() as u32).to_le_bytes());
        out.extend_from_slice(&header);
        out.extend_from_slice(&self.events);
        out.extend_from_slice(&self.assignments);
        out
    }
}

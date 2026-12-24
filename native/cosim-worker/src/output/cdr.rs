// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Source-mapped CDR observations from sealed native traces and initial core state.
use super::{
    recording::json::{integer, obj, text, Json as J},
    traces::{TraceSummary, TraceWriter},
};
use crate::{error::WorkerError, worker::time};
use amsforge_rust_runtime::{physical_time::PhysicalTime, values::Value};
use num_traits::ToPrimitive;
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    io::{BufRead, BufReader},
    path::Path,
};
fn error(message: &str) -> WorkerError {
    WorkerError::new("cdr-observations", message)
}
fn exact(v: &J) -> Result<PhysicalTime, WorkerError> {
    v.fields(&["numerator", "denominator"])?;
    PhysicalTime::new(
        v.get("numerator")?
            .integer()?
            .to_biguint()
            .ok_or_else(|| error("negative CDR time"))?,
        v.get("denominator")?
            .integer()?
            .to_biguint()
            .ok_or_else(|| error("negative CDR denominator"))?,
    )
    .map_err(Into::into)
}
fn bit(v: &J) -> Result<i32, WorkerError> {
    v.integer()?
        .to_i32()
        .filter(|n| [0, 1].contains(n))
        .ok_or_else(|| error("nonbinary CDR signal"))
}
fn walk<'a>(v: &'a J, statements: &mut BTreeMap<String, &'a J>) -> Result<(), WorkerError> {
    match v {
        J::Object(fields) => {
            if fields.get("kind").is_some_and(|k| matches!(k, J::Text(s) if ["blocking_assignment","nonblocking_assignment"].contains(&s.as_str()))) {
                statements.insert(v.get("id")?.text()?.into(), v);
            }
            for value in fields.values() {
                walk(value, statements)?;
            }
        }
        J::Array(values) => {
            for value in values {
                walk(value, statements)?;
            }
        }
        _ => (),
    }
    Ok(())
}
fn event(
    target: &str,
    value: i32,
    t: &PhysicalTime,
    origin_id: &str,
    operation: &str,
    symbols: &BTreeMap<String, String>,
    origins: &BTreeMap<String, &J>,
) -> Result<J, WorkerError> {
    let origin = origins
        .get(origin_id)
        .ok_or_else(|| error("missing CDR origin"))?;
    let source_path = origin.get("declaration_span")?.get("path")?.text()?;
    if source_path.is_empty() || source_path.contains('\0') {
        return Err(error("missing CDR source path"));
    }
    Ok(obj([
        ("signal", text(&symbols[target])),
        ("time", time(t)),
        ("value", integer(value)),
        ("origin_id", text(origin_id)),
        ("instance_path", origin.get("instance_path")?.clone()),
        ("source_path", text(source_path)),
        ("operation", text(operation)),
    ]))
}
pub fn render(
    directory: &Path,
    horizon: &PhysicalTime,
    ui: &PhysicalTime,
    initial: &[(String, Value)],
) -> Result<BTreeMap<String, TraceSummary>, WorkerError> {
    if ui.is_zero() || horizon.is_zero() {
        return Err(error("invalid CDR horizon"));
    }
    let module = J::parse(&fs::read(directory.join("model.ir.json"))?)?;
    let mapping = J::parse(&fs::read(directory.join("origin-map.json"))?)?;
    if module.get("name")?.text()? != "cdr_top"
        || mapping.get("origins")?.bytes()? != module.get("origins")?.bytes()?
    {
        return Err(error("corrupt CDR origin mapping"));
    }
    let mut aliases = BTreeMap::new();
    for row in mapping.get("symbols")?.array()? {
        if aliases
            .insert(row.get("qualified")?.text()?, row.get("symbol")?.text()?)
            .is_some()
        {
            return Err(error("duplicate CDR alias"));
        }
    }
    let declarations: BTreeMap<_, _> = module
        .get("declarations")?
        .array()?
        .iter()
        .map(|d| Ok((d.get("name")?.text()?, d)))
        .collect::<Result<_, WorkerError>>()?;
    let origins: BTreeMap<String, _> = module
        .get("origins")?
        .array()?
        .iter()
        .map(|o| Ok((o.get("id")?.text()?.into(), o)))
        .collect::<Result<_, WorkerError>>()?;
    let mut symbols: BTreeMap<String, String> = BTreeMap::new();
    // Preserve the Python reference's signal insertion order for initializers.
    let names = [
        ("stimulus_bit", "input_data"),
        ("sliced_bit", "sliced_data"),
        ("recovered_data", "recovered_data"),
        ("recovered_clock", "recovered_clock"),
        ("up", "up"),
        ("dn", "dn"),
    ];
    let mut ordered = Vec::new();
    for (source, name) in names {
        let alias = format!("cdr_top.{source}");
        let target = *aliases
            .get(alias.as_str())
            .ok_or_else(|| error("missing CDR alias"))?;
        let declaration = declarations
            .get(target)
            .ok_or_else(|| error("missing CDR declaration"))?;
        let origin = origins
            .get(declaration.get("origin_id")?.text()?)
            .ok_or_else(|| error("missing CDR declaration origin"))?;
        if origin.get("original_symbol")?.text()? != source
            || origin.get("instance_path")?.array()?.len() != 1
            || origin.get("instance_path")?.array()?[0].text()? != "cdr_top"
            || symbols.insert(target.into(), name.into()).is_some()
        {
            return Err(error("corrupt CDR signal alias"));
        }
        ordered.push(target.to_string());
    }
    let mut statements = BTreeMap::new();
    walk(module.get("event_processes")?, &mut statements)?;
    let bridges: BTreeSet<_> = module
        .get("bridges")?
        .array()?
        .iter()
        .map(|b| b.get("id")?.text())
        .collect::<Result<_, _>>()?;
    let mut events = TraceWriter::create(&directory.join("cdr-events.ndjson"))?;
    let mut grid = TraceWriter::create(&directory.join("cdr-vctrl.ndjson"))?;
    let mut states = BTreeMap::new();
    for target in &ordered {
        let value = initial
            .iter()
            .find(|(n, _)| n == target)
            .map(|(_, v)| v)
            .ok_or_else(|| error("missing initial CDR state"))?;
        match value {
            Value::Uninitialized => (),
            Value::Integer(value) if [0, 1].contains(value) => {
                states.insert(symbols[target].clone(), *value);
                let row = event(
                    target,
                    *value,
                    &PhysicalTime::zero(),
                    declarations[target.as_str()].get("origin_id")?.text()?,
                    "initializer",
                    &symbols,
                    &origins,
                )?;
                events.write_value(&row.canonical())?;
            }
            _ => return Err(error("nonbinary CDR initializer")),
        }
    }
    let mut last = PhysicalTime::zero();
    let mut seen = BTreeSet::new();
    let mut decision_balance = num_bigint::BigInt::from(0);
    let mut clock_time = None;
    let mut clock_events = 0usize;
    // Include initializer clock rows in the same count as the reference renderer.
    if states.contains_key("recovered_clock") {
        clock_events += 1;
    }
    for line in BufReader::new(fs::File::open(directory.join("assignments.ndjson"))?).lines() {
        let row = J::parse(line?.as_bytes())?;
        let t = exact(
            row.object()?
                .get("effective_time")
                .unwrap_or(row.get("time")?),
        )?;
        if t < last || t > *horizon {
            return Err(error("out-of-order CDR assignment"));
        }
        if t != last && decision_balance != num_bigint::BigInt::from(0) {
            return Err(error("missing CDR decision at a clock rise"));
        }
        last = t.clone();
        let target = row.get("target")?.text()?;
        let Some(name) = symbols.get(target) else {
            continue;
        };
        let value = bit(row.get("value")?)?;
        seen.insert(name.clone());
        match name.as_str() {
            "recovered_clock" => {
                clock_time = Some(t.clone());
                if value == 1 {
                    decision_balance += 1;
                }
            }
            "recovered_data" => decision_balance -= 1,
            "input_data" | "sliced_data"
                if !t.is_zero()
                    && clock_time.as_ref() == Some(&t)
                    && states.get(name) != Some(&value) =>
            {
                return Err(error("data update followed simultaneous clock"))
            }
            _ => (),
        }
        let origin = if let Some(statement) = statements.get(row.get("statement_id")?.text()?) {
            statement.get("origin_id")?.text()?
        } else {
            let bridge = row.get("bridge_id")?.text()?;
            if !bridges.contains(bridge) {
                return Err(error("unknown CDR bridge origin"));
            }
            declarations[target].get("origin_id")?.text()?
        };
        if name == "recovered_clock" && states.get(name) == Some(&value) {
            return Err(error("duplicate recovered clock"));
        }
        if states.get(name) != Some(&value) || name == "recovered_data" {
            let record = event(target, value, &t, origin, "assignment", &symbols, &origins)?;
            events.write_value(&record.canonical())?;
            if name == "recovered_clock" {
                clock_events += 1;
            }
        }
        states.insert(name.clone(), value);
    }
    if states.len() != 6
        || !seen.contains("recovered_clock")
        || !seen.contains("recovered_data")
        || decision_balance != num_bigint::BigInt::from(0)
        || clock_events < 3
    {
        return Err(error("missing CDR physical records or clock decisions"));
    }
    let mut next = PhysicalTime::zero();
    let mut count = 0usize;
    for line in BufReader::new(fs::File::open(directory.join("cdr-grid-raw.ndjson"))?).lines() {
        let row = J::parse(line?.as_bytes())?;
        let t = exact(row.get("time")?)?;
        let voltage = match row.get("voltage")? {
            J::Real(v) => *v,
            J::Int(v) => v.to_f64().ok_or_else(|| error("CDR voltage overflow"))?,
            _ => return Err(error("invalid CDR voltage")),
        };
        if t != next || t > *horizon || !voltage.is_finite() {
            return Err(error("invalid CDR grid point"));
        }
        let row = obj([("time", time(&t)), ("vctrl_volts", J::Real(voltage))]);
        grid.write_value(&row.canonical())?;
        next = next.add(ui);
        count += 1;
    }
    if count == 0 || next != horizon.add(ui) {
        return Err(error("missing CDR grid endpoint"));
    }
    let mut result = BTreeMap::new();
    result.insert("cdr-events.ndjson".into(), events.finish()?);
    result.insert("cdr-vctrl.ndjson".into(), grid.finish()?);
    Ok(result)
}

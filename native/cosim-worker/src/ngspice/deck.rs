// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Backend-local control preparation and the reference adapter's explicit topology proof.
use super::{adapter::BackendConfig, callbacks::vector_name, casefold, numeric};
use crate::error::WorkerError;
use amsforge_rust_runtime::physical_time::PhysicalTime;
use std::collections::{BTreeMap, BTreeSet};
fn error(message: &str) -> WorkerError {
    WorkerError::new("ngspice-deck", message)
}
pub struct PreparedDeck {
    pub bytes: Vec<u8>,
    pub lines: Vec<String>,
    pub sources: BTreeMap<String, f64>,
    pub ideal: BTreeMap<String, String>,
    pub source_stop: Option<PhysicalTime>,
}
fn logical(text: &str, reject_orphan: bool) -> Result<Vec<String>, WorkerError> {
    let mut out: Vec<String> = Vec::new();
    for raw in text.lines() {
        let mut end = raw.len();
        let mut previous = None;
        for (index, ch) in raw.char_indices() {
            if ch == ';'
                || raw[index..].starts_with("//")
                || ch == '$' && previous.map_or(true, |p: char| p.is_whitespace() || p == ',')
            {
                end = index;
                break;
            }
            previous = Some(ch);
        }
        let raw = raw[..end].trim();
        if raw.is_empty() || raw.starts_with(['*', '#']) {
            continue;
        }
        if let Some(tail) = raw.strip_prefix('+') {
            if let Some(previous) = out.last_mut() {
                previous.push(' ');
                previous.push_str(tail.trim());
            } else if reject_orphan {
                return Err(error("orphan deck continuation"));
            } else {
                out.push(raw.into());
            }
        } else {
            out.push(raw.into());
        }
    }
    Ok(out)
}
fn solver_options(text: &str) -> Result<(), WorkerError> {
    for line in logical(text, true)? {
        let mut words = line.splitn(2, char::is_whitespace);
        let key = words.next().unwrap().to_ascii_lowercase();
        if ![".opt", ".option", ".options"].contains(&key.as_str()) {
            continue;
        }
        let mut rest = words.next().unwrap_or("").trim();
        while !rest.is_empty() {
            let count = rest
                .chars()
                .take_while(|c| c.is_ascii_alphanumeric() || *c == '_')
                .count();
            if count == 0 || !rest.as_bytes()[0].is_ascii_alphabetic() {
                return Err(error("unsupported deck option syntax"));
            }
            let name = rest[..count].to_ascii_lowercase();
            if ["reltol", "abstol", "vntol"]
                .iter()
                .any(|k| k.starts_with(&name))
            {
                return Err(error(
                    "managed solver option conflicts with explicit profile",
                ));
            }
            rest = rest[count..].trim_start();
            if let Some(tail) = rest.strip_prefix('=') {
                rest = tail.trim_start();
                let n = rest.find(char::is_whitespace).unwrap_or(rest.len());
                if n == 0 {
                    return Err(error("missing deck option value"));
                }
                rest = rest[n..].trim_start();
            }
        }
    }
    Ok(())
}
/// Zero the dc of an EXTERNAL source: ngspice adds it to the callback value.
/// The callback already returns the whole value, starting from the original dc.
fn external_card(line: &str) -> String {
    let mut out = String::with_capacity(line.len());
    let external = line.starts_with(['v', 'V', 'i', 'I'])
        && line
            .split_whitespace()
            .skip(3)
            .any(|w| casefold::fold(w) == "external");
    let (mut rest, mut index, mut after_dc) = (line, 0, false);
    while !rest.is_empty() {
        let end = rest.find(char::is_whitespace).unwrap_or(rest.len());
        let (word, tail) = rest.split_at(end);
        let gap = tail.len() - tail.trim_start().len();
        let nonzero = word.parse::<f64>().is_ok_and(|v| v != 0.0);
        out.push_str(if external && after_dc && nonzero {
            "0"
        } else {
            word
        });
        out.push_str(&tail[..gap]);
        after_dc = index >= 3 && casefold::fold(word) == "dc";
        index += 1;
        rest = &tail[gap..];
    }
    out
}
pub fn prepare(config: &BackendConfig) -> Result<PreparedDeck, WorkerError> {
    if config.probe_bindings.iter().any(|b| {
        b.key.is_empty()
            || !["model_input", "model_output", "capacitor_state"].contains(&b.proof.as_str())
    }) {
        return Err(error("unsupported recorded voltage binding"));
    }
    let policy = &config.policy;
    let text = std::str::from_utf8(&config.deck).map_err(|_| error("deck is not UTF-8"))?;
    if policy.solver_precision.is_some() {
        solver_options(text)?;
    }
    let lines: Vec<String> = text
        .lines()
        .map(str::trim)
        .filter(|s| {
            !s.is_empty()
                && !s.starts_with('*')
                && !s
                    .split_whitespace()
                    .next()
                    .is_some_and(|w| w.eq_ignore_ascii_case("pre_osdi"))
        })
        .map(str::to_string)
        .collect();
    let tokens: Vec<Vec<String>> = lines
        .iter()
        .map(|s| s.split_whitespace().map(casefold::fold).collect())
        .collect();
    if tokens
        .iter()
        .any(|t| [".control", ".endc"].contains(&t[0].as_str()))
    {
        return Err(error("original deck control sections are unsupported"));
    }
    if !tokens.iter().any(|t| t == &[".end"]) {
        return Err(error("deck requires .end"));
    }
    let transients: Vec<_> = tokens
        .iter()
        .enumerate()
        .filter(|(_, t)| t[0] == ".tran")
        .collect();
    if transients.len() != 1 {
        return Err(error("deck requires exactly one transient"));
    }
    let (tran_index, args) = transients[0];
    if !(3..=5).contains(&args.len()) || args.last().unwrap() == "uic" {
        return Err(error(
            "transient requires two to four arguments without UIC",
        ));
    }
    let args: Vec<String> = lines[tran_index]
        .split_whitespace()
        .map(str::to_string)
        .collect();
    let declared_stop = if policy.cross.is_empty() {
        None
    } else {
        Some(numeric::stop(&args[2])?)
    };
    let restricted = !policy.cross.is_empty()
        || policy
            .a2d
            .iter()
            .any(|s| s.observation != "capacitor_state")
        || !config.probe_bindings.is_empty();
    if restricted
        && tokens.iter().any(|t| {
            [
                ".include", ".inc", ".lib", ".subckt", ".ends", ".if", ".elseif", ".else", ".endif",
            ]
            .contains(&t[0].as_str())
        })
    {
        return Err(error(
            "observation proof requires a flat self-contained deck",
        ));
    }
    if !config.probe_bindings.is_empty() {
        for line in logical(text, false)? {
            let t: Vec<_> = line.split_whitespace().map(casefold::fold).collect();
            if !t.is_empty()
                && [".opt", ".option", ".options"].contains(&t[0].as_str())
                && line
                    .split(|c: char| !c.is_alphanumeric() && c != '_')
                    .any(|w| w.eq_ignore_ascii_case("interp"))
            {
                return Err(error("interpolated output is not accepted-sample capture"));
            }
        }
    }
    let model = config.model_path.is_some();
    let model_state: BTreeSet<_> = policy
        .capacitor_state_nodes
        .iter()
        .map(|s| casefold::fold(s))
        .collect();
    let instances: Vec<_> = tokens.iter().filter(|t| t[0] == "n1").collect();
    let bound_nodes: BTreeSet<_> = instances
        .iter()
        .filter(|t| t.last().map(String::as_str) == Some("af_instance"))
        .flat_map(|t| t.iter().skip(1).take(t.len().saturating_sub(2)).cloned())
        .collect();
    if !model_state.is_empty() && (!model || !model_state.is_subset(&bound_nodes)) {
        return Err(error(
            "model capacitor-state proof lacks its compiled N1 binding",
        ));
    }
    let mut capacitors = model_state.clone();
    let mut external = BTreeSet::new();
    let mut native_sources = BTreeMap::new();
    for t in &tokens {
        if t[0].starts_with('c') && t.len() >= 4 {
            capacitors.extend(t[1..3].iter().cloned());
        }
        if t.len() < 5 || !t[0].starts_with(['v', 'i']) || !t[3..].iter().any(|s| s == "external") {
            continue;
        }
        external.extend(t[1..3].iter().cloned());
        let dc = t
            .iter()
            .skip(3)
            .position(|s| s == "dc")
            .and_then(|i| t.get(i + 4))
            .ok_or_else(|| error("external source requires explicit DC initial value"))?;
        let value = dc
            .parse::<f64>()
            .ok()
            .filter(|v| v.is_finite())
            .ok_or_else(|| error("invalid external DC initial value"))?;
        native_sources.insert(
            (
                if t[0].starts_with('v') {
                    "voltage"
                } else {
                    "current"
                }
                .to_string(),
                t[0].clone(),
            ),
            value,
        );
    }
    let mut proofs: Vec<(String, String)> = policy
        .a2d
        .iter()
        .map(|s| (s.node.clone(), s.observation.clone()))
        .chain(
            policy
                .cross
                .iter()
                .map(|s| (s.node.clone(), "model_output".into())),
        )
        .chain(
            policy
                .sampled_real
                .iter()
                .map(|s| (s.node.clone(), "capacitor_state".into())),
        )
        .chain(
            config
                .probe_bindings
                .iter()
                .map(|s| (s.node.clone(), s.proof.clone())),
        )
        .collect();
    let mut ideal = BTreeMap::new();
    for (node, proof) in proofs.drain(..) {
        let node = casefold::fold(&node);
        match proof.as_str() {
            "model_input" => {
                if !model
                    || !policy
                        .model_input_nodes
                        .iter()
                        .any(|n| casefold::fold(n) == node)
                {
                    return Err(error("recorded model input lacks explicit model binding"));
                }
            }
            "model_output" => {
                if !model
                    || !policy
                        .model_output_nodes
                        .iter()
                        .any(|n| casefold::fold(n) == node)
                    || instances.len() != 1
                    || !instances[0][1..instances[0].len() - 1].contains(&node)
                {
                    return Err(error(
                        "model output lacks validated N1 voltage contribution",
                    ));
                }
                if external.contains(&node)
                    || tokens.iter().any(|t| {
                        !t[0].starts_with('.')
                            && t[1..].contains(&node)
                            && t[0] != "n1"
                            && !t[0].starts_with(['r', 'c', 'i'])
                    })
                {
                    return Err(error("model output has ambiguous parallel drive"));
                }
            }
            "capacitor_state" => {
                if !capacitors.contains(&node) || external.contains(&node) {
                    return Err(error(
                        "observed node lacks capacitor state or has external feedthrough",
                    ));
                }
                if !model_state.contains(&node)
                    && !tokens
                        .iter()
                        .any(|t| t.len() >= 3 && t[1..3].contains(&node))
                {
                    return Err(error("observed capacitor node is absent"));
                }
            }
            "ideal_source" => {
                let mut drivers = Vec::new();
                for t in &tokens {
                    if t[0].starts_with('.') || !t[1..].contains(&node) {
                        continue;
                    }
                    if t[0].starts_with('v') && t.len() >= 5 && t[1] == node && t[2] == "0" {
                        let matches: Vec<_> = policy
                            .d2a
                            .iter()
                            .filter(|s| {
                                s.source_kind == "voltage" && casefold::fold(&s.source_name) == t[0]
                            })
                            .collect();
                        if matches.len() != 1
                            || !native_sources.contains_key(&("voltage".into(), t[0].clone()))
                        {
                            return Err(error("ideal source has unbound voltage driver"));
                        }
                        drivers.push(matches[0].channel.clone());
                    } else if t[0].starts_with(['r', 'c', 'i'])
                        && t.len() >= 3
                        && t[1..3].contains(&node)
                    {
                    } else if t[0] == "n1"
                        && model
                        && policy
                            .model_input_nodes
                            .iter()
                            .any(|n| casefold::fold(n) == node)
                    {
                    } else {
                        return Err(error("ideal source has ambiguous topology"));
                    }
                }
                if drivers.len() != 1 {
                    return Err(error(
                        "ideal source requires exactly one ground-referenced driver",
                    ));
                }
                ideal.insert(vector_name(&node), drivers.remove(0));
            }
            _ => return Err(error("unsupported observation topology proof")),
        }
    }
    let mut sources = BTreeMap::new();
    for s in &policy.d2a {
        let value = native_sources
            .get(&(s.source_kind.clone(), casefold::fold(&s.source_name)))
            .ok_or_else(|| error("D2A source absent or wrong kind"))?;
        sources.insert(s.channel.clone(), *value);
    }
    let step = numeric::g17(numeric::float(&policy.max_step_seconds)?)?;
    let start = if args.len() > 3 {
        args[3].clone()
    } else {
        "0".into()
    };
    let mut stop = args[2].clone();
    if !policy.cross.is_empty() {
        let native = numeric::float(declared_stop.as_ref().expect("source-cross stop validated"))?;
        let guard = native
            + numeric::float(&policy.max_step_seconds)?.max(256.0 * super::adapter::ulp(native));
        if !guard.is_finite() || guard <= native {
            return Err(error(
                "source crossing finalization guard is not representable",
            ));
        }
        stop = numeric::g17(guard)?;
    }
    let mut result = Vec::new();
    for (i, line) in lines.iter().enumerate() {
        if i == tran_index || tokens[i][0] == ".save" {
            continue;
        }
        if tokens[i] == [".end"] {
            if let Some(p) = &policy.solver_precision {
                result.push(format!(
                    ".options reltol={} abstol={} vntol={}",
                    numeric::g17(p.reltol.finite_f64()?)?,
                    numeric::g17(p.abstol.finite_f64()?)?,
                    numeric::g17(p.vntol.finite_f64()?)?
                ));
            }
            result.extend([
                ".save none".into(),
                ".control".into(),
                "stop when time = 0".into(),
                format!("tran {step} {stop} {start} {step}"),
                ".endc".into(),
            ]);
        }
        result.push(external_card(line));
    }
    let bytes = (result.join("\n") + "\n").into_bytes();
    Ok(PreparedDeck {
        bytes,
        lines: result,
        sources,
        ideal,
        source_stop: declared_stop,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        contracts::{BindingSet, VoltageProbe},
        policy::{BackendPolicy, Scalar, SolverPrecision},
    };
    fn config() -> BackendConfig {
        let v: serde_json::Value = serde_json::from_str(include_str!(
            "../../../../tests/backend/fixtures/native_cosim_adapter.json"
        ))
        .unwrap();
        BackendConfig {
            policy: serde_json::from_value::<BackendPolicy>(v["backend"].clone()).unwrap(),
            bindings: serde_json::from_value::<BindingSet>(v["bindings"].clone()).unwrap(),
            deck: v["deck"].as_str().unwrap().as_bytes().to_vec(),
            model_path: None,
            observation_nodes: vec![],
            probe_bindings: vec![],
        }
    }
    #[test]
    fn solver_cards_keep_reference_comment_and_continuation_rules() {
        let mut c = config();
        c.policy.solver_precision = Some(SolverPrecision {
            reltol: Scalar::Real(1e-9),
            abstol: Scalar::Real(1e-15),
            vntol: Scalar::Real(1e-12),
        });
        for line in ["+ orphan\n", ".options meth=trap\n+ rel=1e-3\n"] {
            let mut bad = c.clone();
            bad.deck = [line.as_bytes(), &bad.deck].concat();
            assert!(prepare(&bad).is_err(), "{line}");
        }
        for line in [
            ".options method=trap\t$ reltol=1e-3\n",
            ".options method=trap,$reltol=1e-3\n",
        ] {
            let mut good = c.clone();
            good.deck = [line.as_bytes(), &good.deck].concat();
            assert!(prepare(&good).is_ok(), "{line}");
        }
    }
    #[test]
    fn recorded_voltage_rejects_interp_and_unsupported_proof() {
        for (line, proof, node) in [
            (".options foo=interp\n", "capacitor_state", "out"),
            ("", "ideal_source", "input"),
        ] {
            let mut c = config();
            c.deck = [line.as_bytes(), &c.deck].concat();
            c.probe_bindings = vec![VoltageProbe {
                key: "probe".into(),
                node: node.into(),
                proof: proof.into(),
            }];
            assert!(prepare(&c).is_err(), "{line} {proof}");
        }
    }
    #[test]
    fn external_source_dc_is_owned_by_the_callback() {
        for (card, expected, initial) in [
            (
                "Vdrive input 0 dc 0.25 external",
                "Vdrive input 0 dc 0 external",
                0.25,
            ),
            (
                "Vdrive input 0 DC -1e-3 EXTERNAL",
                "Vdrive input 0 DC 0 EXTERNAL",
                -1e-3,
            ),
            (
                "Vdrive input  0 dc 0.0 external",
                "Vdrive input  0 dc 0.0 external",
                0.0,
            ),
        ] {
            let mut c = config();
            c.deck = String::from_utf8(c.deck)
                .unwrap()
                .replace("Vdrive input 0 dc 0 external", card)
                .replace("R1 input", "Vsupply supply 0 dc 0.25\nR1 input")
                .into_bytes();
            let prepared = prepare(&c).unwrap();
            assert!(prepared.lines.iter().any(|l| l == expected), "{card}");
            assert!(prepared
                .lines
                .iter()
                .any(|l| l == "Vsupply supply 0 dc 0.25"));
            assert_eq!(
                prepared.sources.values().copied().collect::<Vec<_>>(),
                [initial]
            );
        }
        assert_eq!(
            external_card("Vdrive dc 0 dc 0.25 external"),
            "Vdrive dc 0 dc 0 external"
        );
    }
    #[test]
    fn non_source_transient_preserves_native_stop_spelling() {
        for stop in ["4N", "{duration}"] {
            let mut c = config();
            c.deck = String::from_utf8(c.deck)
                .unwrap()
                .replace("4n", stop)
                .into_bytes();
            let prepared = prepare(&c).unwrap();
            assert!(String::from_utf8(prepared.bytes)
                .unwrap()
                .contains(&format!(" {stop} 0 ")));
        }
    }
}

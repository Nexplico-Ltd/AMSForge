// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use num_bigint::BigUint;
use serde::Deserialize;
use serde_json::Value;
use crate::values::RuntimeError;
use std::cell::Cell;
use std::collections::HashSet;

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Declaration {
    pub id: String,
    pub name: String,
    pub kind: String,
    pub value_type: String,
    pub span: usize,
    pub initializer: Option<usize>,
    pub origin: Option<String>,
}
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Expr {
    pub id: String,
    pub kind: String,
    pub value_type: String,
    pub span: usize,
    pub operands: Vec<usize>,
    pub literal: Option<Value>,
    pub symbol: Option<usize>,
    pub operator: Option<String>,
    pub origin: Option<String>,
}
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CaseItem {
    pub labels: Option<Vec<usize>>,
    pub block: usize,
    pub span: usize,
}
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Statement {
    pub id: String,
    pub op: String,
    pub span: usize,
    pub origin: Option<String>,
    pub target: Option<usize>,
    pub value: Option<usize>,
    pub ticks: Option<String>,
    pub ticks_expr: Option<usize>,
    pub then_block: Option<usize>,
    pub else_block: Option<usize>,
    pub items: Option<Vec<CaseItem>>,
}
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Trigger {
    pub edge: String,
    pub symbol: usize,
    pub span: usize,
}
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Process {
    pub id: String,
    pub kind: String,
    pub span: usize,
    pub block: usize,
    pub triggers: Vec<Trigger>,
    pub origin: Option<String>,
}
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Program {
    pub protocol: u32,
    pub schema: String,
    pub name: String,
    pub spans: usize,
    pub declarations: Vec<Declaration>,
    pub expressions: Vec<Expr>,
    pub blocks: Vec<Vec<Statement>>,
    pub processes: Vec<Process>,
}

pub fn program_error(message: String, span_index: usize) -> RuntimeError {
    RuntimeError {
        category: "program".into(),
        message,
        span_index,
        has_source_span:true,
    }
}

pub fn natural_hex(s: &str) -> Result<BigUint, String> {
    if s.is_empty()
        || (s.len() > 1 && s.starts_with('0'))
        || !s
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return Err("invalid canonical natural integer".into());
    }
    BigUint::parse_bytes(s.as_bytes(), 16).ok_or_else(|| "invalid natural integer".into())
}

impl Program {
    pub fn parse(bytes: &[u8]) -> Result<Self, RuntimeError> {
        let value: Self = serde_json::from_slice(bytes).map_err(|e| program_error(e.to_string(), 0))?;
        value.validate()?;
        Ok(value)
    }
    fn validate(&self) -> Result<(), RuntimeError> {
        // The element being checked, so a rejection names it and carries its source span.
        let at = Cell::new(("header", 0usize, 0usize));
        let fail = || {
            let (what, index, span) = at.get();
            program_error(
                format!("invalid instruction table: {what} {index}"),
                if span < self.spans { span } else { 0 },
            )
        };
        let project = matches!(self.schema.as_str(), "1.10" | "1.11" | "1.12");
        let numeric = |s: &str| s == "integer" || s == "real";
        if self.protocol != 4
            || !["1.2", "1.3", "1.4", "1.5", "1.6", "1.7", "1.10", "1.11", "1.12"].contains(&self.schema.as_str())
            || self.name.is_empty()
            || self.spans == 0
        {
            return Err(fail());
        }
        let mut names = HashSet::new();
        for (n, d) in self.declarations.iter().enumerate() {
            at.set(("declaration", n, d.span));
            if d.id.is_empty()
                || d.name.is_empty()
                || !names.insert(&d.name)
                || !numeric(&d.value_type)
                || !["variable", "parameter"].contains(&d.kind.as_str())
                || d.span >= self.spans
                || d.initializer.is_some_and(|i| {
                    i >= self.expressions.len() || !numeric(&self.expressions[i].value_type)
                })
            {
                return Err(fail());
            }
        }
        for (i, e) in self.expressions.iter().enumerate() {
            at.set(("expression", i, e.span));
            if e.id.is_empty()
                || e.span >= self.spans
                || (!numeric(&e.value_type) && e.value_type != "boolean")
                || e.operands.iter().any(|n| *n >= i)
            {
                return Err(fail());
            }
            let valid = match e.kind.as_str() {
                "literal" => {
                    let literal = e
                        .literal
                        .as_ref()
                        .and_then(Value::as_object)
                        .ok_or_else(fail)?;
                    if literal.len() != 1
                        || !e.operands.is_empty()
                        || e.symbol.is_some()
                        || e.operator.is_some()
                    {
                        return Err(fail());
                    }
                    if e.value_type == "integer" {
                        let s = literal
                            .get("$integer")
                            .and_then(Value::as_str)
                            .ok_or_else(fail)?;
                        natural_hex(s.strip_prefix('-').unwrap_or(s)).map_err(|_| fail())?;
                        s != "-0"
                    } else if e.value_type == "real" {
                        let s = literal
                            .get("$real")
                            .and_then(Value::as_str)
                            .ok_or_else(fail)?;
                        s.len() == 16
                            && s.bytes()
                                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
                            && u64::from_str_radix(s, 16)
                                .is_ok_and(|v| f64::from_bits(v).is_finite())
                    } else {
                        false
                    }
                }
                "reference" => {
                    e.operands.is_empty()
                        && e.literal.is_none()
                        && e.operator.is_none()
                        && e.symbol.is_some_and(|n| {
                            n < self.declarations.len()
                                && self.declarations[n].value_type == e.value_type
                        })
                }
                "unary" => {
                    e.operands.len() == 1
                        && e.symbol.is_none()
                        && e.literal.is_none()
                        && e.operator
                            .as_deref()
                            .is_some_and(|o| ["+", "-", "!"].contains(&o))
                }
                "ceil" => {
                    project && e.operands.len() == 1 && e.value_type == "integer"
                        && numeric(&self.expressions[e.operands[0]].value_type)
                        && e.symbol.is_none() && e.literal.is_none() && e.operator.is_none()
                }
                "binary" => {
                    e.operands.len() == 2
                        && e.symbol.is_none()
                        && e.literal.is_none()
                        && e.operator.as_deref().is_some_and(|o| {
                            ["+", "-", "*", "==", "!=", "<", "<=", ">", ">=", "&&", "||"]
                                .contains(&o) || project && o == "/"
                                || matches!(self.schema.as_str(),"1.11"|"1.12") && ["&", "|", "^", "<<", ">>"].contains(&o)
                        })
                }
                _ => false,
            };
            if !valid {
                return Err(fail());
            }
            if e.kind == "unary" || e.kind == "binary" {
                let types: Vec<&str> = e
                    .operands
                    .iter()
                    .map(|n| self.expressions[*n].value_type.as_str())
                    .collect();
                let op = e.operator.as_deref().unwrap();
                let typed = match op {
                    "&" | "|" | "^" | "<<" | ">>" => e.value_type == "integer" && types.iter().all(|t| *t == "integer"),
                    "+" | "-" | "*" | "/" => {
                        types.iter().all(|t| numeric(t))
                            && e.value_type
                                == if types.contains(&"real") {
                                    "real"
                                } else {
                                    "integer"
                                }
                    }
                    "!" | "&&" | "||" => e.value_type == "boolean",
                    _ => e.value_type == "boolean" && types.iter().all(|t| numeric(t)),
                };
                if !typed {
                    return Err(fail());
                }
            }
        }
        let mut statement_ids = HashSet::new();
        for (i, block) in self.blocks.iter().enumerate() {
            for s in block {
                at.set(("statement", i, s.span));
                if s.id.is_empty() || !statement_ids.insert(&s.id) || s.span >= self.spans {
                    return Err(fail());
                }
                let expr = s.value.is_some_and(|e| e < self.expressions.len());
                let child = |b: Option<usize>| b.is_some_and(|n| n > i && n < self.blocks.len());
                let valid = match s.op.as_str() {
                    "assign" | "nba" | "delayed_update" => {
                        expr && s
                            .value
                            .is_some_and(|e| numeric(&self.expressions[e].value_type))
                            && s.target.is_some_and(|n| {
                                n < self.declarations.len()
                                    && self.declarations[n].kind == "variable"
                            })
                            && (if s.op == "delayed_update" {
                                project && s.ticks_expr.is_some_and(|e| e < self.expressions.len() && self.expressions[e].value_type == "integer")
                            } else { s.ticks_expr.is_none() })
                            && s.ticks.is_none()
                            && s.then_block.is_none()
                            && s.else_block.is_none()
                            && s.items.is_none()
                    }
                    "computed_delay" => {
                        project && s.ticks_expr.is_some_and(|e| e < self.expressions.len() && self.expressions[e].value_type == "integer")
                            && s.ticks.is_none() && s.target.is_none() && s.value.is_none()
                            && s.then_block.is_none() && s.else_block.is_none() && s.items.is_none()
                    }
                    "delay" => {
                        s.ticks.as_ref().is_some_and(|n| natural_hex(n).is_ok())
                            && s.target.is_none()
                            && s.value.is_none()
                            && s.then_block.is_none()
                            && s.else_block.is_none()
                            && s.items.is_none()
                    }
                    "if" => {
                        expr && child(s.then_block)
                            && child(s.else_block)
                            && s.target.is_none()
                            && s.ticks.is_none()
                            && s.items.is_none()
                    }
                    "case" => {
                        expr && s.target.is_none()
                            && s.ticks.is_none()
                            && s.then_block.is_none()
                            && s.else_block.is_none()
                            && s.items.as_ref().is_some_and(|items| {
                                items.iter().all(|item| {
                                    child(Some(item.block))
                                        && item.span < self.spans
                                        && item.labels.as_ref().map_or(true, |labels| {
                                            !labels.is_empty()
                                                && labels
                                                    .iter()
                                                    .all(|e| *e < self.expressions.len())
                                        })
                                })
                            })
                    }
                    _ => false,
                };
                if !valid || (s.ticks_expr.is_some() && !matches!(s.op.as_str(), "computed_delay" | "delayed_update")) {
                    return Err(fail());
                }
            }
        }
        let mut ids = HashSet::new();
        for (n, p) in self.processes.iter().enumerate() {
            at.set(("process", n, p.span));
            if p.id.is_empty()
                || !ids.insert(&p.id)
                || p.span >= self.spans
                || p.block >= self.blocks.len()
                || !(["initial", "always"].contains(&p.kind.as_str()) || self.schema=="1.12" && p.kind=="cross")
            {
                return Err(fail());
            }
            if !project && p.triggers.len() > 1 { return Err(fail()); }
            let mut terms = HashSet::new();
            for (term_index,t) in p.triggers.iter().enumerate() {
                at.set(("trigger",term_index,t.span));
                if p.kind != "always"
                    || !(["posedge", "negedge"].contains(&t.edge.as_str()) || project && t.edge == "change")
                    || !terms.insert((t.edge.as_str(),t.symbol))
                    || t.symbol >= self.declarations.len()
                    || self.declarations[t.symbol].value_type != "integer"
                    || t.span >= self.spans
                {
                    return Err(fail());
                }
            }
        }
        Ok(())
    }
}

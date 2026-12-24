// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Exact JSON numbers for saved metadata; no decimal integer is coerced through f64.
use super::super::canonical::{self, CanonicalValue as C};
use crate::{error::WorkerError, strict_json};
use num_bigint::BigInt;
use serde_json::value::RawValue;
use std::collections::BTreeMap;
#[derive(Clone, Debug)]
pub enum Json {
    Null,
    Bool(bool),
    Int(BigInt),
    Real(f64),
    Text(String),
    Array(Vec<Self>),
    Object(BTreeMap<String, Self>),
}
pub fn error(message: impl Into<String>) -> WorkerError {
    WorkerError::new("recording", message)
}
impl Json {
    pub fn parse(bytes: &[u8]) -> Result<Self, WorkerError> {
        strict_json::validate_opaque(bytes)?;
        let raw: Box<RawValue> = serde_json::from_slice(bytes)?;
        Self::raw(&raw, 0)
    }
    fn raw(raw: &RawValue, depth: usize) -> Result<Self, WorkerError> {
        if depth > 128 {
            return Err(error("recording JSON nesting limit"));
        }
        let s = raw.get();
        Ok(match s.as_bytes()[0] {
            b'n' => Self::Null,
            b't' => Self::Bool(true),
            b'f' => Self::Bool(false),
            b'"' => Self::Text(serde_json::from_str(s)?),
            b'[' => Self::Array(
                serde_json::from_str::<Vec<Box<RawValue>>>(s)?
                    .iter()
                    .map(|v| Self::raw(v, depth + 1))
                    .collect::<Result<_, _>>()?,
            ),
            b'{' => Self::Object(
                serde_json::from_str::<BTreeMap<String, Box<RawValue>>>(s)?
                    .into_iter()
                    .map(|(k, v)| Ok((k, Self::raw(&v, depth + 1)?)))
                    .collect::<Result<_, WorkerError>>()?,
            ),
            _ if s.contains(['.', 'e', 'E']) => {
                let n = s
                    .parse::<f64>()
                    .map_err(|_| error("invalid recording real"))?;
                if !n.is_finite() {
                    return Err(error("nonfinite recording real"));
                }
                Self::Real(n)
            }
            _ => Self::Int(
                BigInt::parse_bytes(s.as_bytes(), 10)
                    .ok_or_else(|| error("invalid recording integer"))?,
            ),
        })
    }
    pub fn canonical(&self) -> C<'_> {
        match self {
            Self::Null => C::Null,
            Self::Bool(v) => C::Bool(*v),
            Self::Int(v) => C::Signed(v),
            Self::Real(v) => C::Real(*v),
            Self::Text(v) => C::Text(v),
            Self::Array(v) => C::Array(v.iter().map(Self::canonical).collect()),
            Self::Object(v) => {
                C::Object(v.iter().map(|(k, v)| (k.as_str(), v.canonical())).collect())
            }
        }
    }
    pub fn bytes(&self) -> Result<Vec<u8>, WorkerError> {
        canonical::render(&self.canonical(), false)
    }
    pub fn object(&self) -> Result<&BTreeMap<String, Self>, WorkerError> {
        if let Self::Object(v) = self {
            Ok(v)
        } else {
            Err(error("expected recording JSON object"))
        }
    }
    pub fn array(&self) -> Result<&[Self], WorkerError> {
        if let Self::Array(v) = self {
            Ok(v)
        } else {
            Err(error("expected recording JSON array"))
        }
    }
    pub fn text(&self) -> Result<&str, WorkerError> {
        if let Self::Text(v) = self {
            Ok(v)
        } else {
            Err(error("expected recording JSON string"))
        }
    }
    pub fn boolean(&self) -> Result<bool, WorkerError> {
        if let Self::Bool(v) = self {
            Ok(*v)
        } else {
            Err(error("expected recording JSON boolean"))
        }
    }
    pub fn integer(&self) -> Result<&BigInt, WorkerError> {
        if let Self::Int(v) = self {
            Ok(v)
        } else {
            Err(error("expected recording JSON integer"))
        }
    }
    pub fn get(&self, key: &str) -> Result<&Self, WorkerError> {
        self.object()?
            .get(key)
            .ok_or_else(|| error(format!("missing recording field {key}")))
    }
    pub fn fields(&self, names: &[&str]) -> Result<(), WorkerError> {
        let o = self.object()?;
        if o.len() != names.len() || names.iter().any(|k| !o.contains_key(*k)) {
            return Err(error("missing or unknown recording fields"));
        }
        Ok(())
    }
    pub fn typed(&self) -> Self {
        match self {
            Self::Int(v) => obj([("integer", text(v.to_string()))]),
            Self::Real(v) => obj([(
                "real",
                text(crate::ngspice::callbacks::native_hex(if *v == 0.0 {
                    0.0
                } else {
                    *v
                })),
            )]),
            Self::Array(v) => Self::Array(v.iter().map(Self::typed).collect()),
            Self::Object(v) => Self::Object(
                v.iter()
                    .filter(|(k, _)| k.as_str() != "_type")
                    .map(|(k, v)| (k.clone(), v.typed()))
                    .collect(),
            ),
            _ => self.clone(),
        }
    }
}
pub fn obj<const N: usize>(fields: [(&str, Json); N]) -> Json {
    Json::Object(fields.into_iter().map(|(k, v)| (k.into(), v)).collect())
}
pub fn text(v: impl Into<String>) -> Json {
    Json::Text(v.into())
}
pub fn integer(v: impl Into<BigInt>) -> Json {
    Json::Int(v.into())
}
pub fn semantic_digest(domain: &str, value: Json) -> Result<String, WorkerError> {
    use sha2::{Digest, Sha256};
    let root = Json::Array(vec![
        text("amsforge-probe"),
        integer(1),
        text(domain),
        value,
    ]);
    Ok(format!("{:x}", Sha256::digest(root.typed().bytes()?)))
}

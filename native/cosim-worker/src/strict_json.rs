// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Recursive duplicate detection before typed deserialization loses object keys.
use crate::error::WorkerError;
use serde::de::{self, Deserialize, Deserializer, MapAccess, SeqAccess, Visitor};
use serde_json::{Map, Number, Value};
struct Strict(Value);
impl<'de> Deserialize<'de> for Strict {
    fn deserialize<D: Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        struct V;
        impl<'de> Visitor<'de> for V {
            type Value = Strict;
            fn expecting(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
                f.write_str("strict finite JSON")
            }
            fn visit_bool<E: de::Error>(self, v: bool) -> Result<Strict, E> {
                Ok(Strict(Value::Bool(v)))
            }
            fn visit_i64<E: de::Error>(self, v: i64) -> Result<Strict, E> {
                Ok(Strict(v.into()))
            }
            fn visit_u64<E: de::Error>(self, v: u64) -> Result<Strict, E> {
                Ok(Strict(v.into()))
            }
            fn visit_f64<E: de::Error>(self, v: f64) -> Result<Strict, E> {
                Number::from_f64(v)
                    .map(|n| Strict(Value::Number(n)))
                    .ok_or_else(|| E::custom("nonfinite JSON"))
            }
            fn visit_str<E: de::Error>(self, v: &str) -> Result<Strict, E> {
                Ok(Strict(v.into()))
            }
            fn visit_string<E: de::Error>(self, v: String) -> Result<Strict, E> {
                Ok(Strict(v.into()))
            }
            fn visit_unit<E: de::Error>(self) -> Result<Strict, E> {
                Ok(Strict(Value::Null))
            }
            fn visit_seq<A: SeqAccess<'de>>(self, mut seq: A) -> Result<Strict, A::Error> {
                let mut out = Vec::new();
                while let Some(v) = seq.next_element::<Strict>()? {
                    out.push(v.0);
                }
                Ok(Strict(Value::Array(out)))
            }
            fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<Strict, A::Error> {
                let mut out = Map::new();
                while let Some(k) = map.next_key::<String>()? {
                    if out.contains_key(&k) {
                        return Err(de::Error::custom(format!("duplicate JSON key {k}")));
                    }
                    out.insert(k, map.next_value::<Strict>()?.0);
                }
                Ok(Strict(Value::Object(out)))
            }
        }
        d.deserialize_any(V)
    }
}
pub fn parse(bytes: &[u8]) -> Result<Value, WorkerError> {
    Ok(serde_json::from_slice::<Strict>(bytes)?.0)
}

/// Validate opaque canonical IR without narrowing its arbitrary decimal integers.
pub fn validate_opaque(bytes: &[u8]) -> Result<(), WorkerError> {
    fn scan(bytes: &[u8], depth: usize) -> Result<(), WorkerError> {
        if depth > 128 {
            return Err(WorkerError::input("JSON nesting exceeds supported depth"));
        }
        let raw: Box<serde_json::value::RawValue> = serde_json::from_slice(bytes)?;
        let text = raw.get();
        match text.as_bytes()[0] {
            b'{' => {
                struct Object;
                impl<'de> Visitor<'de> for Object {
                    type Value = Vec<Box<serde_json::value::RawValue>>;
                    fn expecting(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
                        f.write_str("unique object keys")
                    }
                    fn visit_map<A: MapAccess<'de>>(
                        self,
                        mut map: A,
                    ) -> Result<Self::Value, A::Error> {
                        let mut keys = std::collections::HashSet::new();
                        let mut values = Vec::new();
                        while let Some(key) = map.next_key::<String>()? {
                            if !keys.insert(key) {
                                return Err(de::Error::custom("duplicate opaque JSON key"));
                            }
                            values.push(map.next_value()?);
                        }
                        Ok(values)
                    }
                }
                let mut d = serde_json::Deserializer::from_str(text);
                let values = serde::Deserializer::deserialize_map(&mut d, Object)?;
                for value in values {
                    scan(value.get().as_bytes(), depth + 1)?;
                }
            }
            b'[' => {
                let values: Vec<Box<serde_json::value::RawValue>> = serde_json::from_str(text)?;
                for value in values {
                    scan(value.get().as_bytes(), depth + 1)?;
                }
            }
            b'"' => {
                let _: String = serde_json::from_str(text)?;
            }
            b'-' | b'0'..=b'9' if text.contains(['.', 'e', 'E']) => {
                let v: f64 = serde_json::from_str(text)?;
                if !v.is_finite() {
                    return Err(WorkerError::input("nonfinite opaque JSON number"));
                }
            }
            _ => (), // RawValue already checked integer grammar, booleans and null.
        }
        Ok(())
    }
    scan(bytes, 0)
}

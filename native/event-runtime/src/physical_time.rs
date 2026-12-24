// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Exact nonnegative physical seconds, independent of analog floating point.
use crate::values::RuntimeError;
use num_bigint::BigUint;
use num_traits::{One, Zero};
use std::cmp::Ordering;
use std::fmt;

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PhysicalTime {
    numerator: BigUint,
    denominator: BigUint,
}
impl PhysicalTime {
    pub fn new(numerator: BigUint, denominator: BigUint) -> Result<Self, RuntimeError> {
        if denominator.is_zero() {
            return Err(RuntimeError::new("physical time denominator must be positive", 0));
        }
        let (mut a, mut b) = (numerator.clone(), denominator.clone());
        while !b.is_zero() {
            let remainder = &a % &b;
            a = b;
            b = remainder;
        }
        Ok(Self { numerator: numerator / &a, denominator: denominator / a })
    }
    pub fn zero() -> Self {
        Self { numerator: BigUint::zero(), denominator: BigUint::one() }
    }
    pub fn is_zero(&self) -> bool { self.numerator.is_zero() }
    pub fn numerator(&self) -> &BigUint { &self.numerator }
    pub fn denominator(&self) -> &BigUint { &self.denominator }
    pub fn add(&self, other: &Self) -> Self {
        Self::new(&self.numerator * &other.denominator + &other.numerator * &self.denominator,
                  &self.denominator * &other.denominator).expect("positive denominators")
    }
    pub fn mul_ticks(&self, ticks: &BigUint) -> Self {
        Self::new(&self.numerator * ticks, self.denominator.clone()).expect("positive denominator")
    }
    pub fn to_wire(&self) -> [String; 2] {
        [self.numerator.to_str_radix(16), self.denominator.to_str_radix(16)]
    }
    pub fn from_wire(raw: [String; 2]) -> Result<Self, RuntimeError> {
        fn parse(text: &str) -> Result<BigUint, RuntimeError> {
            if text.is_empty() || (text.len() > 1 && text.starts_with('0')) ||
                !text.bytes().all(|v| v.is_ascii_digit() || (b'a'..=b'f').contains(&v)) {
                return Err(RuntimeError::new("invalid physical time encoding", 0));
            }
            BigUint::parse_bytes(text.as_bytes(), 16)
                .ok_or_else(|| RuntimeError::new("invalid physical time encoding", 0))
        }
        let value = Self::new(parse(&raw[0])?, parse(&raw[1])?)?;
        if value.to_wire() != raw {
            return Err(RuntimeError::new("noncanonical physical time encoding", 0));
        }
        Ok(value)
    }
}
impl Ord for PhysicalTime {
    fn cmp(&self, other: &Self) -> Ordering {
        (&self.numerator * &other.denominator).cmp(&(&other.numerator * &self.denominator))
    }
}
impl PartialOrd for PhysicalTime {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> { Some(self.cmp(other)) }
}
impl fmt::Display for PhysicalTime {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        if self.denominator.is_one() { write!(f, "{}", self.numerator) }
        else { write!(f, "{}/{}", self.numerator, self.denominator) }
    }
}

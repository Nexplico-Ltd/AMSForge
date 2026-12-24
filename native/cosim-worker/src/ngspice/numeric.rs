// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Exact rational/binary64 boundary and locale-independent native command spelling.
use crate::error::WorkerError;
use amsforge_rust_runtime::physical_time::PhysicalTime;
use num_bigint::BigUint;
use num_traits::{One, ToPrimitive, Zero};
fn error() -> WorkerError {
    WorkerError::new(
        "ngspice-numeric",
        "physical value is outside native binary64 range",
    )
}
pub fn float(t: &PhysicalTime) -> Result<f64, WorkerError> {
    let n = t.numerator();
    let d = t.denominator();
    if n.is_zero() {
        return Ok(0.0);
    }
    let mut exponent = n.bits() as i64 - d.bits() as i64;
    if exponent > 1024 {
        return Err(error());
    }
    if exponent < -1076 {
        return Ok(0.0);
    }
    if if exponent >= 0 {
        n < &(d << exponent as usize)
    } else {
        (n << (-exponent) as usize) < *d
    } {
        exponent -= 1;
    }
    if exponent > 1023 {
        return Err(error());
    }
    let shift = if exponent >= -1022 {
        52 - exponent
    } else {
        1074
    };
    let (numerator, denominator) = if shift >= 0 {
        (n << shift as usize, d.clone())
    } else {
        (n.clone(), d << (-shift) as usize)
    };
    let mut q = &numerator / &denominator;
    let r = &numerator % &denominator;
    if (&r << 1usize) > denominator
        || (&r << 1usize) == denominator && (&q & BigUint::one()) == BigUint::one()
    {
        q += 1u32;
    }
    if exponent >= -1022 {
        if q.bits() > 53 {
            q >>= 1usize;
            exponent += 1;
        }
        if exponent > 1023 {
            return Err(error());
        }
        let bits =
            (((exponent + 1023) as u64) << 52) + (q.to_u64().ok_or_else(error)? - (1u64 << 52));
        Ok(f64::from_bits(bits))
    } else {
        Ok(f64::from_bits(q.to_u64().ok_or_else(error)?))
    }
}
pub fn difference(a: &PhysicalTime, b: &PhysicalTime) -> PhysicalTime {
    PhysicalTime::new(
        a.numerator() * b.denominator() - b.numerator() * a.denominator(),
        a.denominator() * b.denominator(),
    )
    .expect("nonnegative ordered difference")
}
pub fn distance(a: &PhysicalTime, b: &PhysicalTime) -> PhysicalTime {
    if a >= b {
        difference(a, b)
    } else {
        difference(b, a)
    }
}
pub fn g17(value: f64) -> Result<String, WorkerError> {
    if !value.is_finite() {
        return Err(error());
    }
    unsafe {
        let locale = libc::newlocale(
            libc::LC_NUMERIC_MASK,
            b"C\0".as_ptr().cast(),
            std::ptr::null_mut(),
        );
        if locale.is_null() {
            return Err(error());
        }
        let old = libc::uselocale(locale);
        let mut bytes = [0u8; 64];
        let count = libc::snprintf(
            bytes.as_mut_ptr().cast(),
            bytes.len(),
            b"%.17g\0".as_ptr().cast(),
            value,
        );
        libc::uselocale(old);
        libc::freelocale(locale);
        if count < 0 || count as usize >= bytes.len() {
            return Err(error());
        }
        Ok(String::from_utf8(bytes[..count as usize].to_vec()).expect("C numeric ASCII"))
    }
}
pub fn decimal(token: &str) -> Result<PhysicalTime, WorkerError> {
    let token = token.strip_prefix('+').unwrap_or(token);
    let pieces: Vec<_> = token.split(['e', 'E']).collect();
    if pieces.len() > 2 {
        return Err(error());
    }
    let exponent = if pieces.len() == 2 {
        pieces[1].parse::<i32>().map_err(|_| error())?
    } else {
        0
    };
    let digits: Vec<_> = pieces[0].split('.').collect();
    if digits.len() > 2
        || digits
            .iter()
            .any(|d| !d.bytes().all(|b| b.is_ascii_digit()))
        || digits.iter().all(|d| d.is_empty())
    {
        return Err(error());
    }
    let joined = digits.concat();
    let n = BigUint::parse_bytes(joined.as_bytes(), 10).ok_or_else(error)?;
    let shift = exponent
        .checked_sub(i32::try_from(digits.get(1).map_or(0, |s| s.len())).map_err(|_| error())?)
        .ok_or_else(error)?;
    // Avoid allocating a huge power for a value the native solver cannot represent.
    if n.is_zero() {
        return Ok(PhysicalTime::zero());
    }
    let order = i64::try_from(joined.trim_start_matches('0').len()).map_err(|_| error())? - 1
        + i64::from(shift);
    if !(-325..=309).contains(&order) {
        return Err(error());
    }
    let power = BigUint::from(10u32).pow(shift.unsigned_abs());
    Ok(if shift >= 0 {
        PhysicalTime::new(n * power, 1u32.into())?
    } else {
        PhysicalTime::new(n, power)?
    })
}
pub fn stop(token: &str) -> Result<PhysicalTime, WorkerError> {
    let lower = token.to_ascii_lowercase();
    let lower = lower.strip_suffix('s').unwrap_or(&lower);
    let (number, power) = if let Some(s) = lower.strip_suffix("meg") {
        (s, 6)
    } else {
        match lower.as_bytes().last().copied() {
            Some(c) => match c {
                b't' => (&lower[..lower.len() - 1], 12),
                b'g' => (&lower[..lower.len() - 1], 9),
                b'k' => (&lower[..lower.len() - 1], 3),
                b'm' => (&lower[..lower.len() - 1], -3),
                b'u' => (&lower[..lower.len() - 1], -6),
                b'n' => (&lower[..lower.len() - 1], -9),
                b'p' => (&lower[..lower.len() - 1], -12),
                b'f' => (&lower[..lower.len() - 1], -15),
                _ => (lower, 0),
            },
            None => return Err(error()),
        }
    };
    let base = decimal(number)?;
    let scale = BigUint::from(10u32).pow(i32::unsigned_abs(power));
    let time = if power >= 0 {
        PhysicalTime::new(base.numerator() * scale, base.denominator().clone())?
    } else {
        PhysicalTime::new(base.numerator().clone(), base.denominator() * scale)?
    };
    if time.is_zero() || float(&time)? <= 0.0 {
        return Err(error());
    }
    Ok(time)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ngspice::callbacks::native_time;
    #[test]
    fn rational_conversion_rounds_once_and_preserves_binary64() {
        for bits in [
            0u64,
            1,
            2,
            0x000fffffffffffff,
            0x0010000000000000,
            0x3fb999999999999a,
            0x3fefffffffffffff,
            0x3ff0000000000000,
            0x7fefffffffffffff,
        ] {
            let v = f64::from_bits(bits);
            assert_eq!(float(&native_time(v).unwrap()).unwrap().to_bits(), bits);
        }
        let b = BigUint::one() << 4096usize;
        let ratio = PhysicalTime::new(&b + 1u32, (&b << 1usize) + 3u32).unwrap();
        assert_eq!(float(&ratio).unwrap(), 0.5);
        let d = BigUint::one() << 53usize;
        assert_eq!(
            float(&PhysicalTime::new(&d + 1u32, d.clone()).unwrap())
                .unwrap()
                .to_bits(),
            1.0f64.to_bits()
        );
        assert_eq!(
            float(&PhysicalTime::new(&d + 3u32, d).unwrap())
                .unwrap()
                .to_bits(),
            1.0f64.to_bits() + 2
        );
        assert_eq!(
            float(&PhysicalTime::new(1u32.into(), BigUint::one() << 1075usize).unwrap())
                .unwrap()
                .to_bits(),
            0
        );
    }
    #[test]
    fn native_decimal_and_command_formats_match_reference() {
        assert_eq!(g17(1e-11).unwrap(), "9.9999999999999994e-12");
        assert_eq!(g17(-0.0).unwrap(), "-0");
        assert_eq!(
            stop("4ns").unwrap(),
            PhysicalTime::new(1u32.into(), 250000000u32.into()).unwrap()
        );
        assert!(stop("NaN").is_err());
        assert!(stop("-1n").is_err());
        assert!(stop("0").is_err());
    }
}

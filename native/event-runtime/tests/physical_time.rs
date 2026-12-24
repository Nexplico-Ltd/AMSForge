// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use amsforge_rust_runtime::physical_time::PhysicalTime;
use num_bigint::BigUint;
fn time(n: u32, d: u32) -> PhysicalTime {
    PhysicalTime::new(n.into(), d.into()).unwrap()
}
#[test]
fn normalization_and_exact_arithmetic() {
    assert_eq!(time(2, 6).to_wire(), ["1", "3"]);
    assert_eq!(time(0, 5).to_wire(), ["0", "1"]);
    assert_eq!(time(1, 3).add(&time(1, 6)), time(1, 2));
    assert_eq!(time(1, 3).mul_ticks(&3u32.into()), time(1, 1));
    assert!(time(1, 3) < time(1, 2));
    assert!(PhysicalTime::new(1u32.into(), 0u32.into()).is_err());
}
#[test]
fn huge_adjacent_values_are_distinct() {
    let huge = BigUint::from(1u32) << 4096usize;
    let a = PhysicalTime::new(&huge + 1u32, huge.clone()).unwrap();
    let b = PhysicalTime::new(&huge + 2u32, huge.clone()).unwrap();
    assert!(a < b);
    assert_eq!(PhysicalTime::from_wire(a.to_wire()).unwrap(), a);
    let tiny = PhysicalTime::new(1u32.into(), huge).unwrap();
    assert!(tiny > time(0, 1));
}
#[test]
fn wire_rejects_noncanonical_forms() {
    for (n, d) in [("1", "0"), ("01", "3"), ("A", "3"), ("-1", "3"),
                   ("2", "6"), ("0", "3"), ("", "1"), ("1", " 3")] {
        assert!(PhysicalTime::from_wire([n.into(), d.into()]).is_err());
    }
}

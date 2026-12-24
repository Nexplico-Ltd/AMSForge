// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
#[test]
#[ignore = "requires mandatory Python CDR oracle fixtures"]
fn native_cdr_observations_match_reference() {
    let root = std::path::PathBuf::from(std::env::var_os("AMSFORGE_NATIVE_CDR_FIXTURE").unwrap());
    let horizon = amsforge_rust_runtime::physical_time::PhysicalTime::new(
        4096u32.into(),
        1000000000u32.into(),
    )
    .unwrap();
    let ui =
        amsforge_rust_runtime::physical_time::PhysicalTime::new(1u32.into(), 1000000000u32.into())
            .unwrap();
    let session = amsforge_rust_runtime::physical_program::create_session(
        &std::fs::read(root.join("native-cdr-program.json")).unwrap(),
        None,
    )
    .unwrap();
    let initial: Vec<_> = session
        .program
        .declarations
        .iter()
        .zip(&session.state)
        .map(|(d, v)| (d.name.clone(), *v))
        .collect();
    amsforge_cosim_worker::output::cdr::render(&root, &horizon, &ui, &initial).unwrap();
}

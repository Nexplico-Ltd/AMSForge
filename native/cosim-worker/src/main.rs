// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use amsforge_cosim_worker::{
    bundle::PreparedBundle,
    error::WorkerError,
    identity, supervision,
    worker::{self, WorkerPaths},
};
fn run() -> Result<(), WorkerError> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args == ["--identity"] {
        println!("{}", serde_json::to_string(&identity::read())?);
        return Ok(());
    }
    if args.len() != 9
        || args[0] != "run"
        || args[1] != "--bundle"
        || args[3] != "--result"
        || args[5] != "--record"
        || args[7] != "--supervisor-fd"
    {
        return Err(WorkerError::new("invocation", "expected --identity or run --bundle FILE --result DIR --record FILE --supervisor-fd FD"));
    }
    let fd = args[8]
        .parse()
        .map_err(|_| WorkerError::new("invocation", "invalid supervisor descriptor"))?;
    supervision::check(fd)?;
    let bundle = PreparedBundle::read(std::path::Path::new(&args[2]))?;
    worker::run(
        bundle,
        WorkerPaths {
            result: std::path::PathBuf::from(&args[4]),
            record: std::path::PathBuf::from(&args[6]),
        },
        fd,
    )
}
fn main() {
    if let Err(error) = run() {
        eprintln!("{error}");
        std::process::exit(if error.category == "invocation" { 2 } else { 1 });
    }
}

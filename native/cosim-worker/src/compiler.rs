// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Bounded OpenVAF invocation with retained diagnostics on failure.
use crate::error::WorkerError;
use sha2::{Digest, Sha256};
use std::os::fd::RawFd;
use std::{
    fs,
    path::Path,
    process::{Command, Stdio},
    thread,
    time::{Duration, Instant},
};

pub struct CompilerEvidence {
    pub model_sha256: String,
    pub stdout_sha256: String,
    pub stderr_sha256: String,
}

pub fn compile_model(directory: &Path, deadline: Instant) -> Result<CompilerEvidence, WorkerError> {
    compile_supervised(directory, deadline, None)
}

pub fn compile_supervised(
    directory: &Path,
    deadline: Instant,
    supervisor_fd: Option<RawFd>,
) -> Result<CompilerEvidence, WorkerError> {
    if !directory.join("model.va").is_file() {
        return Err(WorkerError::new("openvaf", "missing captured model.va"));
    }
    let stdout = directory.join("openvaf.stdout");
    let stderr = directory.join("openvaf.stderr");
    let output = directory.join("model.osdi");
    let child_stdout = fs::File::create(&stdout)?;
    let child_stderr = fs::File::create(&stderr)?;
    let mut child = Command::new("openvaf")
        .arg("model.va")
        .current_dir(directory)
        .stdin(Stdio::null())
        .stdout(Stdio::from(child_stdout))
        .stderr(Stdio::from(child_stderr))
        .spawn()
        .map_err(|e| WorkerError::new("openvaf", e.to_string()))?;
    let status = wait_supervised(&mut child, "openvaf", deadline, supervisor_fd)?;
    if !status.success() || !output.is_file() || output.metadata()?.len() == 0 {
        return Err(WorkerError::new(
            "openvaf",
            format!("compiler failed ({status}); see openvaf.stdout and openvaf.stderr"),
        ));
    }
    let digest = |path: &Path| -> Result<String, WorkerError> {
        let mut file = fs::File::open(path)?;
        let mut hash = Sha256::new();
        use std::io::Read;
        let mut buffer = [0u8; 65536];
        loop {
            let n = file.read(&mut buffer)?;
            if n == 0 {
                break;
            }
            hash.update(&buffer[..n]);
        }
        Ok(format!("{:x}", hash.finalize()))
    };
    Ok(CompilerEvidence {
        model_sha256: digest(&output)?,
        stdout_sha256: digest(&stdout)?,
        stderr_sha256: digest(&stderr)?,
    })
}

/// Sleep between child polls: 1 ms doubling to a 10 ms cap, so a tool that finishes in a few
/// milliseconds is noticed promptly while a long compile still polls at the old 10 ms rate.
fn poll_interval(attempt: u32) -> Duration {
    Duration::from_millis((1u64 << attempt.min(4)).min(10))
}

fn wait_supervised(
    child: &mut std::process::Child,
    tool: &str,
    deadline: Instant,
    supervisor_fd: Option<RawFd>,
) -> Result<std::process::ExitStatus, WorkerError> {
    let mut attempt = 0u32;
    let outcome = (|| loop {
        if let Some(fd) = supervisor_fd {
            crate::supervision::check(fd)?;
        }
        if Instant::now() >= deadline {
            return Err(WorkerError::new(
                "deadline",
                format!("{tool} deadline exceeded"),
            ));
        }
        if let Some(status) = child.try_wait()? {
            return Ok(status);
        }
        thread::sleep(poll_interval(attempt));
        attempt = attempt.saturating_add(1);
    })();
    if outcome.is_err() {
        let _ = child.kill();
        let _ = child.wait();
    }
    outcome
}

pub fn version_probe(
    directory: &Path,
    tool: &str,
    deadline: Instant,
    supervisor_fd: RawFd,
) -> Result<String, WorkerError> {
    if !["openvaf", "ngspice"].contains(&tool) {
        return Err(WorkerError::input("unknown version probe"));
    }
    crate::supervision::check(supervisor_fd)?;
    let stdout = directory.join(format!(".version-{tool}.stdout"));
    let stderr = directory.join(format!(".version-{tool}.stderr"));
    let out = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&stdout)?;
    let err = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&stderr)?;
    let mut child = Command::new(tool)
        .arg("--version")
        .current_dir(directory)
        .stdin(Stdio::null())
        .stdout(Stdio::from(out))
        .stderr(Stdio::from(err))
        .spawn()?;
    let status = wait_supervised(&mut child, tool, deadline, Some(supervisor_fd))?;
    if !status.success() {
        return Err(WorkerError::new(tool, "version probe failed"));
    }
    let mut text = String::new();
    for path in [&stdout, &stderr] {
        if path.metadata()?.len() > 16384 {
            return Err(WorkerError::new(
                tool,
                "version probe response exceeds 16 KiB",
            ));
        }
        text.push_str(&fs::read_to_string(path)?);
        text.push('\n');
    }
    fs::remove_file(stdout)?;
    fs::remove_file(stderr)?;
    let marker = if tool == "openvaf" {
        "openvaf"
    } else {
        "ngspice-"
    };
    let lines: Vec<_> = text
        .lines()
        .filter(|line| line.to_lowercase().contains(marker))
        .map(str::trim)
        .collect();
    if lines.is_empty() {
        return Err(WorkerError::new(
            tool,
            "version probe returned no recognized version",
        ));
    }
    Ok(lines.join("\n"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::fd::AsRawFd;

    fn spawn(program: &str, args: &[&str]) -> std::process::Child {
        Command::new(program)
            .args(args)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .expect("test helper program must exist")
    }

    fn far() -> Instant {
        Instant::now() + Duration::from_secs(60)
    }

    #[test]
    fn poll_interval_doubles_to_the_cap() {
        let ms: Vec<u128> = (0..7).map(|a| poll_interval(a).as_millis()).collect();
        assert_eq!(ms, [1, 2, 4, 8, 10, 10, 10]);
        assert_eq!(poll_interval(u32::MAX), Duration::from_millis(10));
    }

    #[test]
    fn an_immediate_child_is_observed_promptly() {
        let mut samples: Vec<Duration> = (0..20)
            .map(|_| {
                let started = Instant::now();
                let mut child = spawn("true", &[]);
                let status = wait_supervised(&mut child, "true", far(), None).unwrap();
                assert!(status.success());
                started.elapsed()
            })
            .collect();
        samples.sort();
        let median = samples[samples.len() / 2];
        assert!(
            median < Duration::from_millis(8),
            "median {median:?} should be below the old 10 ms polling floor"
        );
    }

    #[test]
    fn a_failing_child_reports_its_status() {
        let mut child = spawn("false", &[]);
        let status = wait_supervised(&mut child, "false", far(), None).unwrap();
        assert!(!status.success());
    }

    #[test]
    fn a_long_running_child_is_killed_at_the_deadline() {
        let mut child = spawn("sleep", &["5"]);
        let started = Instant::now();
        let error = wait_supervised(
            &mut child,
            "sleep",
            Instant::now() + Duration::from_millis(50),
            None,
        )
        .unwrap_err();
        assert_eq!(error.category, "deadline");
        assert!(started.elapsed() < Duration::from_millis(500));
        assert!(child.try_wait().unwrap().is_some(), "child must be reaped");
    }

    #[test]
    fn a_dead_supervisor_pipe_kills_the_child() {
        let not_a_pipe = fs::File::open("/dev/null").unwrap();
        let mut child = spawn("sleep", &["5"]);
        let started = Instant::now();
        let error =
            wait_supervised(&mut child, "sleep", far(), Some(not_a_pipe.as_raw_fd())).unwrap_err();
        assert_eq!(error.category, "invocation");
        assert!(started.elapsed() < Duration::from_millis(500));
        assert!(child.try_wait().unwrap().is_some(), "child must be reaped");
    }
}

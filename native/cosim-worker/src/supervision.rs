// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! A live inherited read end is mandatory before any execution side effect.
use crate::error::WorkerError;
use std::os::fd::RawFd;
pub fn check(fd: RawFd) -> Result<(), WorkerError> {
    let fail = || WorkerError::new("invocation", "a live supervisor pipe read end is required");
    if fd < 0 {
        return Err(fail());
    }
    let mut stat = std::mem::MaybeUninit::<libc::stat>::uninit();
    // SAFETY: fstat writes the supplied valid storage, inspected only on success.
    if unsafe { libc::fstat(fd, stat.as_mut_ptr()) } != 0 {
        return Err(fail());
    }
    let stat = unsafe { stat.assume_init() };
    if stat.st_mode & libc::S_IFMT != libc::S_IFIFO {
        return Err(fail());
    }
    let flags = unsafe { libc::fcntl(fd, libc::F_GETFL) };
    if flags < 0 || flags & libc::O_ACCMODE != libc::O_RDONLY {
        return Err(fail());
    }
    let mut poll = libc::pollfd {
        fd,
        events: libc::POLLIN,
        revents: 0,
    };
    if unsafe { libc::poll(&mut poll, 1, 0) } < 0 || poll.revents != 0 {
        return Err(fail());
    }
    let flags = unsafe { libc::fcntl(fd, libc::F_GETFD) };
    if flags < 0 || unsafe { libc::fcntl(fd, libc::F_SETFD, flags | libc::FD_CLOEXEC) } < 0 {
        return Err(fail());
    }
    Ok(())
}

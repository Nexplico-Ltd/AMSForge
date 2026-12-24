// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Layout checked by C sizeof/offsetof against the installed pinned patched header.
use libc::{c_char, c_int, c_void};
#[repr(C)]
pub struct VecValues {
    pub name: *mut c_char,
    pub creal: f64,
    pub cimag: f64,
    pub is_scale: bool,
    pub is_complex: bool,
}
#[repr(C)]
pub struct VecValuesAll {
    pub veccount: c_int,
    pub vecindex: c_int,
    pub vecsa: *mut *mut VecValues,
}
#[repr(C)]
pub struct VecInfo {
    pub number: c_int,
    pub vecname: *mut c_char,
    pub is_real: bool,
    pub pdvec: *mut c_void,
    pub pdvecscale: *mut c_void,
}
#[repr(C)]
pub struct VecInfoAll {
    pub name: *mut c_char,
    pub title: *mut c_char,
    pub date: *mut c_char,
    pub kind: *mut c_char,
    pub veccount: c_int,
    pub vecs: *mut *mut VecInfo,
}
pub type SendChar = unsafe extern "C" fn(*mut c_char, c_int, *mut c_void) -> c_int;
pub type ControlledExit = unsafe extern "C" fn(c_int, bool, bool, c_int, *mut c_void) -> c_int;
pub type SendData = unsafe extern "C" fn(*mut VecValuesAll, c_int, c_int, *mut c_void) -> c_int;
pub type SendInitData = unsafe extern "C" fn(*mut VecInfoAll, c_int, *mut c_void) -> c_int;
pub type BGThreadRunning = unsafe extern "C" fn(bool, c_int, *mut c_void) -> c_int;
pub type SourceData = unsafe extern "C" fn(*mut f64, f64, *mut c_char, c_int, *mut c_void) -> c_int;
pub type SyncData =
    unsafe extern "C" fn(f64, *mut f64, f64, c_int, c_int, c_int, *mut c_void) -> c_int;
pub type Init = unsafe extern "C" fn(
    SendChar,
    SendChar,
    ControlledExit,
    SendData,
    SendInitData,
    BGThreadRunning,
    *mut c_void,
) -> c_int;
pub type InitSync =
    unsafe extern "C" fn(SourceData, SourceData, SyncData, *mut c_int, *mut c_void) -> c_int;
pub type Command = unsafe extern "C" fn(*mut c_char) -> c_int;
pub type Circuit = unsafe extern "C" fn(*mut *mut c_char) -> c_int;
pub type Running = unsafe extern "C" fn() -> bool;
pub type Breakpoint = unsafe extern "C" fn(f64) -> bool;
pub type Toggle = unsafe extern "C" fn() -> bool;
pub type AddCrossing = unsafe extern "C" fn(*const c_char, f64, c_int, f64) -> bool;

// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Pinned callback owner; no C unwind, borrowed payload retention or recursive solver calls.
use super::{abi, casefold};
use crate::{
    contracts::{AcceptedObservation, AnalogObserver},
    error::WorkerError,
};
use amsforge_rust_runtime::physical_time::PhysicalTime;
use libc::{c_char, c_int, c_void};
use num_bigint::BigUint;
use std::{
    collections::{BTreeSet, VecDeque},
    ffi::CStr,
    marker::PhantomData,
    pin::Pin,
    rc::Rc,
    sync::{
        atomic::{AtomicBool, Ordering},
        Mutex,
    },
    thread::{self, ThreadId},
};
fn error(message: impl Into<String>) -> WorkerError {
    WorkerError::new("ngspice-callback", message)
}
struct Data {
    observer: Box<dyn AnalogObserver>,
    selected: Option<BTreeSet<String>>,
    sequence: BigUint,
    messages: VecDeque<String>,
    capture: Option<Vec<String>>,
    capture_bytes: usize,
}
struct State {
    thread: ThreadId,
    entered: AtomicBool,
    failed: AtomicBool,
    quitting: AtomicBool,
    quit_acknowledged: AtomicBool,
    failure: Mutex<Option<WorkerError>>,
    data: Mutex<Data>,
}
impl State {
    fn latch(&self, error: WorkerError) {
        let mut first = self.failure.lock().unwrap_or_else(|e| e.into_inner());
        if first.is_none() {
            *first = Some(error);
        }
        self.failed.store(true, Ordering::Release);
    }
    fn check(&self) -> Result<(), WorkerError> {
        if !self.failed.load(Ordering::Acquire) {
            return Ok(());
        }
        Err(self
            .failure
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .clone()
            .unwrap_or_else(|| error("latched callback failure")))
    }
}
pub struct CallbackOwner {
    state: Pin<Box<State>>,
    ident: Pin<Box<c_int>>,
    _thread: PhantomData<Rc<()>>,
}
impl CallbackOwner {
    pub fn new(observer: Box<dyn AnalogObserver>) -> Self {
        Self {
            state: Box::pin(State {
                thread: thread::current().id(),
                entered: AtomicBool::new(false),
                failed: AtomicBool::new(false),
                quitting: AtomicBool::new(false),
                quit_acknowledged: AtomicBool::new(false),
                failure: Mutex::new(None),
                data: Mutex::new(Data {
                    observer,
                    selected: None,
                    sequence: 0u32.into(),
                    messages: VecDeque::new(),
                    capture: None,
                    capture_bytes: 0,
                }),
            }),
            ident: Box::pin(0),
            _thread: PhantomData,
        }
    }
    pub fn select(&mut self, names: Option<BTreeSet<String>>) {
        self.state
            .data
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .selected = names;
    }
    pub fn check(&self) -> Result<(), WorkerError> {
        self.state.check()
    }
    pub(crate) fn pointer(&self) -> *mut c_void {
        (&*self.state as *const State).cast_mut().cast()
    }
    pub(crate) fn ident(&mut self) -> *mut c_int {
        &mut *self.ident
    }
    pub(crate) fn quit_acknowledged(&self) -> bool {
        self.state.quit_acknowledged.load(Ordering::Acquire)
    }
    pub(crate) fn quitting(&self) {
        self.state.quitting.store(true, Ordering::Release);
    }
    pub(crate) fn latch(&self, e: WorkerError) {
        self.state.latch(e);
    }
    pub fn messages(&self) -> Vec<String> {
        self.state
            .data
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .messages
            .iter()
            .cloned()
            .collect()
    }
    pub(crate) fn begin_capture(&mut self) -> Result<(), WorkerError> {
        self.check()?;
        let mut data = self.state.data.lock().unwrap_or_else(|e| e.into_inner());
        if data.capture.is_some() {
            return Err(error("nested command capture"));
        }
        data.capture = Some(Vec::new());
        data.capture_bytes = 0;
        Ok(())
    }
    pub(crate) fn end_capture(&mut self) -> Vec<String> {
        self.state
            .data
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .capture
            .take()
            .unwrap_or_default()
    }
}
unsafe fn dispatch(
    kind: &'static str,
    user: *mut c_void,
    body: impl FnOnce(&State, &mut Data) -> Result<(), WorkerError>,
) -> c_int {
    if user.is_null() {
        return 0;
    }
    let _span = crate::boundary::span_kind(crate::boundary::Category::Callback, kind);
    // SAFETY: library owns the pinned state through initialization, calls and dlclose.
    let state = &*user.cast::<State>();
    let outcome = std::panic::catch_unwind(std::panic::AssertUnwindSafe(
        || -> Result<(), WorkerError> {
            if thread::current().id() != state.thread {
                return Err(error("callback delivered on the wrong thread"));
            }
            state.check()?;
            if state.entered.swap(true, Ordering::AcqRel) {
                return Err(error("reentrant callback delivery"));
            }
            struct Entered<'a>(&'a AtomicBool);
            impl Drop for Entered<'_> {
                fn drop(&mut self) {
                    self.0.store(false, Ordering::Release);
                }
            }
            let _entered = Entered(&state.entered);
            let mut data = state.data.lock().unwrap_or_else(|e| e.into_inner());
            body(state, &mut data)
        },
    ));
    match outcome {
        Ok(Ok(())) => (),
        Ok(Err(e)) => state.latch(e),
        Err(_) => state.latch(error("panic in native callback")),
    }
    // ngspice controls native stop policy; the sticky error is checked after return.
    0
}
unsafe fn copied(pointer: *const c_char) -> String {
    if pointer.is_null() {
        String::new()
    } else {
        CStr::from_ptr(pointer).to_string_lossy().into_owned()
    }
}
pub fn vector_name(name: &str) -> String {
    let name = casefold::fold(name);
    if name.starts_with("v(") || name.starts_with("i(") {
        name
    } else {
        format!("v({name})")
    }
}
pub fn native_hex(value: f64) -> String {
    let bits = value.to_bits();
    let sign = if bits >> 63 != 0 { "-" } else { "" };
    let exponent = ((bits >> 52) & 0x7ff) as i32;
    let mantissa = bits & ((1u64 << 52) - 1);
    if exponent == 0 && mantissa == 0 {
        return format!("{sign}0x0.0p+0");
    }
    if exponent == 0 {
        format!("{sign}0x0.{mantissa:013x}p-1022")
    } else {
        format!("{sign}0x1.{mantissa:013x}p{:+}", exponent - 1023)
    }
}
pub fn native_time(value: f64) -> Result<PhysicalTime, WorkerError> {
    if !value.is_finite() || value < 0.0 {
        return Err(error("nonfinite or negative native time"));
    }
    let bits = value.to_bits();
    let exponent = ((bits >> 52) & 0x7ff) as i32;
    let mantissa = bits & ((1u64 << 52) - 1);
    let (significand, shift) = if exponent == 0 {
        (mantissa, -1074)
    } else {
        (mantissa | (1 << 52), exponent - 1023 - 52)
    };
    let n = BigUint::from(significand);
    let one = BigUint::from(1u32);
    Ok(if shift >= 0 {
        PhysicalTime::new(n << shift as usize, one)?
    } else {
        PhysicalTime::new(n, one << (-shift) as usize)?
    })
}
pub(crate) unsafe extern "C" fn message(text: *mut c_char, _: c_int, user: *mut c_void) -> c_int {
    dispatch("message", user, |_, data| {
        let text = copied(text);
        data.messages.push_back(text.clone());
        if data.messages.len() > 256 {
            data.messages.pop_front();
        }
        if let Some(capture) = &mut data.capture {
            data.capture_bytes = data.capture_bytes.saturating_add(text.len());
            if data.capture_bytes > 1024 * 1024 {
                return Err(error("native command response exceeds bound"));
            }
            capture.push(text.clone());
        }
        data.observer.message(&text)
    })
}
pub(crate) unsafe extern "C" fn status(_text: *mut c_char, _: c_int, user: *mut c_void) -> c_int {
    dispatch("status", user, |_, _| Ok(()))
}
pub(crate) unsafe extern "C" fn controlled_exit(
    status: c_int,
    immediate: bool,
    on_quit: bool,
    _: c_int,
    user: *mut c_void,
) -> c_int {
    dispatch("controlled_exit", user, |state, _| {
        if status != 0 || immediate || !on_quit || !state.quitting.load(Ordering::Acquire) {
            Err(error(format!("controlled native exit status {status}")))
        } else {
            state.quit_acknowledged.store(true, Ordering::Release);
            Ok(())
        }
    })
}
pub(crate) unsafe extern "C" fn thread_running(exited: bool, _: c_int, user: *mut c_void) -> c_int {
    dispatch("thread_running", user, |_, _| {
        if exited {
            Ok(())
        } else {
            Err(error("background native execution is unsupported"))
        }
    })
}
pub(crate) unsafe extern "C" fn init_data(
    pointer: *mut abi::VecInfoAll,
    _: c_int,
    user: *mut c_void,
) -> c_int {
    dispatch("init_data", user, |_, data| {
        let all = pointer
            .as_ref()
            .ok_or_else(|| error("null native vector metadata"))?;
        if !(0..=100_000).contains(&all.veccount) || all.veccount > 0 && all.vecs.is_null() {
            return Err(error("invalid native vector metadata count"));
        }
        let mut names = Vec::new();
        for i in 0..all.veccount as usize {
            let item = (*all.vecs.add(i))
                .as_ref()
                .ok_or_else(|| error("null native vector metadata item"))?;
            names.push(vector_name(&copied(item.vecname)));
        }
        data.observer.initialized(&names)
    })
}
pub(crate) unsafe extern "C" fn send_data(
    pointer: *mut abi::VecValuesAll,
    count: c_int,
    _: c_int,
    user: *mut c_void,
) -> c_int {
    dispatch("send_data", user, |state, data| {
        if state.quitting.load(Ordering::Acquire) {
            return Err(error("data callback during teardown"));
        }
        let all = pointer
            .as_ref()
            .ok_or_else(|| error("null native vector payload"))?;
        if !(0..=100_000).contains(&all.veccount)
            || count < 0
            || count > all.veccount
            || count > 0 && all.vecsa.is_null()
        {
            return Err(error("invalid native data vector count"));
        }
        let mut time = None;
        let mut voltages = Vec::new();
        let mut keys = BTreeSet::new();
        for i in 0..count as usize {
            let value = (*all.vecsa.add(i))
                .as_ref()
                .ok_or_else(|| error("null native vector item"))?;
            let raw_name = copied(value.name);
            let named_time = casefold::fold(&raw_name) == "time";
            let key = vector_name(&raw_name);
            let is_time = value.is_scale || named_time;
            if !is_time && data.selected.as_ref().is_some_and(|s| !s.contains(&key)) {
                continue;
            }
            if !value.creal.is_finite() {
                return Err(error("nonfinite selected native vector"));
            }
            if is_time {
                time = Some(value.creal);
            } else {
                if !keys.insert(key.clone()) {
                    return Err(error("duplicate normalized native vector"));
                }
                voltages.push((key, value.creal));
            }
        }
        let native = time.ok_or_else(|| error("native data omitted time scale"))?;
        if data
            .selected
            .as_ref()
            .is_some_and(|s| s.iter().any(|k| !keys.contains(k)))
        {
            return Err(error("missing configured native vector"));
        }
        let observation = AcceptedObservation {
            native_time: native,
            native_hex: native_hex(native),
            time: native_time(native)?,
            voltages,
            sequence: data.sequence.clone(),
            evidence: vec![
                ("callback".into(), "SendData".into()),
                ("native_index".into(), all.vecindex.to_string()),
            ],
        };
        data.sequence += 1u32;
        data.observer.accepted(&observation)
    })
}
unsafe fn source(
    kind: &'static str,
    output: *mut f64,
    time: f64,
    name: *mut c_char,
    user: *mut c_void,
) -> c_int {
    if !output.is_null() {
        *output = 0.0;
    }
    dispatch(kind, user, |_, data| {
        if output.is_null() || !time.is_finite() {
            return Err(error("invalid native external-source payload"));
        }
        let name = casefold::fold(&copied(name));
        let value = data.observer.source(kind, &name, time)?;
        if !value.is_finite() {
            return Err(error("nonfinite external-source value"));
        }
        *output = value;
        Ok(())
    })
}
pub(crate) unsafe extern "C" fn voltage(
    output: *mut f64,
    time: f64,
    name: *mut c_char,
    _: c_int,
    user: *mut c_void,
) -> c_int {
    source("voltage", output, time, name, user)
}
pub(crate) unsafe extern "C" fn current(
    output: *mut f64,
    time: f64,
    name: *mut c_char,
    _: c_int,
    user: *mut c_void,
) -> c_int {
    source("current", output, time, name, user)
}
pub(crate) unsafe extern "C" fn sync(
    actual: f64,
    delta: *mut f64,
    old: f64,
    redo: c_int,
    ident: c_int,
    location: c_int,
    user: *mut c_void,
) -> c_int {
    dispatch("sync", user, |_, data| {
        if delta.is_null() || !actual.is_finite() || !(*delta).is_finite() || !old.is_finite() {
            return Err(error("invalid native sync payload"));
        }
        if let Some(requested) = data
            .observer
            .sync(actual, *delta, old, redo, ident, location)?
        {
            if !requested.is_finite() || requested <= 0.0 {
                return Err(error("invalid requested native time step"));
            }
            *delta = requested;
        }
        Ok(())
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn normalized_names_match_reference_unicode_casefold() {
        assert_eq!(vector_name("Straße"), "v(strasse)");
        assert_eq!(vector_name("V(İΣςﬃ)"), "v(i\u{307}σσffi)");
    }
    #[test]
    fn native_binary_time_and_hex_keep_subnormal_and_zero() {
        assert_eq!(native_hex(-0.0), "-0x0.0p+0");
        assert_eq!(native_hex(f64::from_bits(1)), "0x0.0000000000001p-1022");
        assert_eq!(native_time(-0.0).unwrap(), PhysicalTime::zero());
        assert_eq!(
            native_time(f64::from_bits(1)).unwrap(),
            PhysicalTime::new(1u32.into(), BigUint::from(1u32) << 1074usize).unwrap()
        );
    }
}

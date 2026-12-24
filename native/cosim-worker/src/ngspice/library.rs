// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! One foreground ngspice instance; native code and callback state share a lifetime.
use super::{
    abi,
    callbacks::{self, CallbackOwner},
    capability::SymbolAvailability,
};
use crate::error::WorkerError;
use libc::c_void;
use std::{
    ffi::{CStr, CString},
    os::unix::ffi::OsStrExt,
    path::Path,
    ptr::NonNull,
    sync::{
        atomic::{AtomicBool, Ordering},
        Mutex, MutexGuard, TryLockError,
    },
};
static INSTANCE: Mutex<()> = Mutex::new(());
static POISONED: AtomicBool = AtomicBool::new(false);
fn error(message: impl Into<String>) -> WorkerError {
    WorkerError::new("ngspice-abi", message)
}
struct Handle(Option<NonNull<c_void>>);
impl Handle {
    fn open(path: &Path) -> Result<Self, WorkerError> {
        let path =
            CString::new(path.as_os_str().as_bytes()).map_err(|_| error("NUL library path"))?;
        // SAFETY: a live NUL-terminated filename; all typed use waits for symbol checks.
        let handle = unsafe { libc::dlopen(path.as_ptr(), libc::RTLD_NOW | libc::RTLD_LOCAL) };
        NonNull::new(handle)
            .map(|h| Self(Some(h)))
            .ok_or_else(|| error(format!("cannot load ngspice library: {}", dl_error())))
    }
    fn pointer(&self) -> *mut c_void {
        self.0.unwrap().as_ptr()
    }
    fn close(&mut self) -> Result<(), WorkerError> {
        if let Some(h) = self.0.take() {
            if unsafe { libc::dlclose(h.as_ptr()) } != 0 {
                return Err(error(dl_error()));
            }
        }
        Ok(())
    }
}
impl Drop for Handle {
    fn drop(&mut self) {
        let _ = self.close();
    }
}
fn dl_error() -> String {
    unsafe {
        let p = libc::dlerror();
        if p.is_null() {
            "unknown loader error".into()
        } else {
            CStr::from_ptr(p).to_string_lossy().into_owned()
        }
    }
}
unsafe fn symbol(
    handle: &Handle,
    name: &[u8],
    required: bool,
) -> Result<Option<*mut c_void>, WorkerError> {
    libc::dlerror();
    let p = libc::dlsym(handle.pointer(), name.as_ptr().cast());
    let label = String::from_utf8_lossy(&name[..name.len() - 1]);
    if p.is_null() {
        return if required {
            Err(error(format!("missing required symbol {label}")))
        } else {
            Ok(None)
        };
    }
    let mut info = std::mem::MaybeUninit::<libc::Dl_info>::uninit();
    let mut extra = std::ptr::null_mut();
    // RTLD_DL_SYMENT is 1 on the qualified GNU/Linux ELF ABI.
    if libc::dladdr1(p, info.as_mut_ptr(), &mut extra, 1) == 0 || extra.is_null() {
        return Err(error(format!("cannot inspect symbol {label}")));
    }
    let sym = &*extra.cast::<libc::Elf64_Sym>();
    if sym.st_info & 0xf != 2 || info.assume_init().dli_saddr != p {
        return Err(error(format!(
            "required ABI symbol {label} is not a plain ELF function"
        )));
    }
    Ok(Some(p))
}
struct Symbols {
    init: abi::Init,
    init_sync: abi::InitSync,
    command: abi::Command,
    circuit: abi::Circuit,
    running: abi::Running,
    breakpoint: Option<abi::Breakpoint>,
    discontinuity: Option<abi::Toggle>,
    clear_crossings: Option<abi::Toggle>,
    add_crossing: Option<abi::AddCrossing>,
    clear_source: Option<abi::Toggle>,
    add_source: Option<abi::AddCrossing>,
}
impl Symbols {
    fn read(handle: &Handle) -> Result<Self, WorkerError> {
        // Each target type below is fixed by sharedspice.h and its C-shim tests.
        unsafe {
            macro_rules! required {
                ($name:literal,$t:ty) => {
                    std::mem::transmute::<*mut c_void, $t>(
                        symbol(handle, concat!($name, "\0").as_bytes(), true)?.unwrap(),
                    )
                };
            }
            macro_rules! optional {
                ($name:literal,$t:ty) => {
                    symbol(handle, concat!($name, "\0").as_bytes(), false)?
                        .map(|p| std::mem::transmute::<*mut c_void, $t>(p))
                };
            }
            Ok(Self {
                init: required!("ngSpice_Init", abi::Init),
                init_sync: required!("ngSpice_Init_Sync", abi::InitSync),
                command: required!("ngSpice_Command", abi::Command),
                circuit: required!("ngSpice_Circ", abi::Circuit),
                running: required!("ngSpice_running", abi::Running),
                breakpoint: optional!("ngSpice_SetBkpt", abi::Breakpoint),
                discontinuity: optional!("ngSpice_NotifyExternalDiscontinuity", abi::Toggle),
                clear_crossings: optional!("ngSpice_ClearCrossings", abi::Toggle),
                add_crossing: optional!("ngSpice_AddCrossing", abi::AddCrossing),
                clear_source: optional!("ngSpice_ClearSourceCrossings", abi::Toggle),
                add_source: optional!("ngSpice_AddSourceCrossing", abi::AddCrossing),
            })
        }
    }
}
pub struct NgspiceLibrary {
    handle: Handle,
    symbols: Symbols,
    callbacks: Option<CallbackOwner>,
    _instance: MutexGuard<'static, ()>,
    closed: bool,
}
impl NgspiceLibrary {
    pub fn open(path: &Path, callbacks: CallbackOwner) -> Result<Self, WorkerError> {
        if POISONED.load(Ordering::Acquire) {
            return Err(error("native process has an unquiesced library"));
        }
        let instance = match INSTANCE.try_lock() {
            Ok(g) => g,
            Err(TryLockError::Poisoned(e)) => e.into_inner(),
            Err(TryLockError::WouldBlock) => {
                return Err(error("only one native library instance is allowed"))
            }
        };
        let handle = Handle::open(path)?;
        let symbols = Symbols::read(&handle)?;
        let mut this = Self {
            handle,
            symbols,
            callbacks: Some(callbacks),
            _instance: instance,
            closed: false,
        };
        let result = (|| {
            let owner = this.callbacks.as_mut().unwrap();
            let pointer = owner.pointer();
            let status = unsafe {
                (this.symbols.init)(
                    callbacks::message,
                    callbacks::status,
                    callbacks::controlled_exit,
                    callbacks::send_data,
                    callbacks::init_data,
                    callbacks::thread_running,
                    pointer,
                )
            };
            owner.check()?;
            if status != 0 {
                return Err(error(format!("ngSpice_Init failed with status {status}")));
            }
            let status = unsafe {
                (this.symbols.init_sync)(
                    callbacks::voltage,
                    callbacks::current,
                    callbacks::sync,
                    owner.ident(),
                    pointer,
                )
            };
            owner.check()?;
            if status != 0 {
                return Err(error(format!(
                    "ngSpice_Init_Sync failed with status {status}"
                )));
            }
            Ok(())
        })();
        if let Err(e) = result {
            this.owner().latch(e.clone());
            let _ = this.close();
            return Err(e);
        }
        Ok(this)
    }
    fn owner(&self) -> &CallbackOwner {
        self.callbacks.as_ref().unwrap()
    }
    fn ready(&self) -> Result<(), WorkerError> {
        if self.closed {
            return Err(error("native library is closed"));
        }
        self.owner().check()
    }
    fn result(&self, status: i32, operation: &str) -> Result<(), WorkerError> {
        self.owner().check()?;
        if status != 0 {
            let e = error(format!("{operation} failed with status {status}"));
            self.owner().latch(e.clone());
            return Err(e);
        }
        Ok(())
    }
    pub fn availability(&self) -> SymbolAvailability {
        SymbolAvailability {
            breakpoint: self.symbols.breakpoint.is_some(),
            external_discontinuity: self.symbols.discontinuity.is_some(),
            crossing_monitors: self.symbols.clear_crossings.is_some()
                && self.symbols.add_crossing.is_some(),
            source_crossing_monitors: self.symbols.clear_source.is_some()
                && self.symbols.add_source.is_some(),
        }
    }
    pub fn command(&mut self, text: &str) -> Result<(), WorkerError> {
        self.ready()?;
        if text.is_empty() {
            return Err(error("empty native command"));
        }
        if text.split_whitespace().next().is_some_and(|s| {
            ["bg_run", "bg_resume", "quit"].contains(&s.to_ascii_lowercase().as_str())
        }) {
            return Err(error(
                "background/quit commands require owned native control",
            ));
        }
        let c = CString::new(text).map_err(|_| error("NUL native command"))?;
        // ngspice accepts mutable C strings and may tokenize them in place.
        let mut bytes = c.into_bytes_with_nul();
        let status = unsafe { (self.symbols.command)(bytes.as_mut_ptr().cast()) };
        self.result(status, "ngSpice_Command")
    }
    pub fn circuit(&mut self, lines: &[String]) -> Result<(), WorkerError> {
        self.ready()?;
        if lines.is_empty() || !lines.iter().any(|s| s.trim().eq_ignore_ascii_case(".end")) {
            return Err(error("native circuit requires .end"));
        }
        let mut encoded: Vec<Vec<u8>> = lines
            .iter()
            .map(|s| {
                CString::new(s.as_bytes())
                    .map(CString::into_bytes_with_nul)
                    .map_err(|_| error("NUL native circuit line"))
            })
            .collect::<Result<_, _>>()?;
        let mut pointers: Vec<_> = encoded.iter_mut().map(|s| s.as_mut_ptr().cast()).collect();
        pointers.push(std::ptr::null_mut());
        let status = unsafe { (self.symbols.circuit)(pointers.as_mut_ptr()) };
        self.result(status, "ngSpice_Circ")
    }
    pub fn command_messages(&mut self, text: &str) -> Result<Vec<String>, WorkerError> {
        self.ready()?;
        self.callbacks.as_mut().unwrap().begin_capture()?;
        let result = self.command(text);
        let messages = self.callbacks.as_mut().unwrap().end_capture();
        result?;
        Ok(messages)
    }
    pub fn clear_command_history(&mut self) -> Result<(), WorkerError> {
        self.paused()?;
        let status = unsafe { (self.symbols.command)(std::ptr::null_mut()) };
        self.result(status, "native command history clear")
    }
    pub fn messages(&self) -> Vec<String> {
        self.owner().messages()
    }
    pub fn running(&self) -> Result<bool, WorkerError> {
        self.ready()?;
        Ok(unsafe { (self.symbols.running)() })
    }
    fn paused(&self) -> Result<(), WorkerError> {
        if self.running()? {
            Err(error("operation requires paused native library"))
        } else {
            Ok(())
        }
    }
    pub fn set_breakpoint(&mut self, time: f64) -> Result<(), WorkerError> {
        self.paused()?;
        if !time.is_finite() || time <= 0.0 {
            return Err(error("invalid forced breakpoint"));
        }
        let f = self
            .symbols
            .breakpoint
            .ok_or_else(|| error("forced-breakpoint capability unavailable"))?;
        let ok = unsafe { f(time) };
        self.result(i32::from(!ok), "ngSpice_SetBkpt")
    }
    pub fn notify_discontinuity(&mut self) -> Result<(), WorkerError> {
        self.paused()?;
        let f = self
            .symbols
            .discontinuity
            .ok_or_else(|| error("external-discontinuity capability unavailable"))?;
        self.result(
            i32::from(!unsafe { f() }),
            "ngSpice_NotifyExternalDiscontinuity",
        )
    }
    pub fn configure_crossings(
        &mut self,
        records: &[(String, f64, i32, f64)],
        source: bool,
    ) -> Result<(), WorkerError> {
        self.paused()?;
        if records.len() > 64
            || records
                .iter()
                .any(|(node, threshold, direction, resolution)| {
                    node.is_empty()
                        || node.contains('\0')
                        || !threshold.is_finite()
                        || !resolution.is_finite()
                        || *resolution <= 0.0
                        || !(-1..=1).contains(direction)
                        || !source && *direction == 0
                })
        {
            return Err(error("invalid native crossing registrations"));
        }
        let (clear, add) = if source {
            (self.symbols.clear_source, self.symbols.add_source)
        } else {
            (self.symbols.clear_crossings, self.symbols.add_crossing)
        };
        let (clear, add) = (
            clear.ok_or_else(|| error("crossing clear capability unavailable"))?,
            add.ok_or_else(|| error("crossing add capability unavailable"))?,
        );
        self.result(i32::from(!unsafe { clear() }), "native crossing clear")?;
        for (node, threshold, direction, resolution) in records {
            let name = CString::new(node.as_bytes()).unwrap();
            if !unsafe { add(name.as_ptr(), *threshold, *direction, *resolution) } {
                unsafe {
                    clear();
                }
                return self.result(1, "native crossing registration");
            }
        }
        self.owner().check()
    }
    pub fn close(&mut self) -> Result<(), WorkerError> {
        if self.closed {
            return self.owner().check();
        }
        self.owner().quitting();
        if unsafe { (self.symbols.running)() } {
            let mut halt = b"bg_halt\0".to_vec();
            unsafe {
                (self.symbols.command)(halt.as_mut_ptr().cast());
            }
        }
        if unsafe { (self.symbols.running)() } {
            self.owner()
                .latch(error("native execution did not quiesce"));
            return self.owner().check();
        }
        let mut quit = b"quit\0".to_vec();
        let status = unsafe { (self.symbols.command)(quit.as_mut_ptr().cast()) };
        if unsafe { (self.symbols.running)() } {
            self.owner().latch(error("native teardown did not quiesce"));
            return self.owner().check();
        }
        self.closed = true;
        if status != 0 && !self.owner().quit_acknowledged() {
            self.owner()
                .latch(error(format!("native quit failed with status {status}")));
        }
        // State remains owned while dlclose can run native destructors/callbacks.
        if let Err(e) = self.handle.close() {
            self.owner().latch(e);
        }
        self.owner().check()
    }
}
impl Drop for NgspiceLibrary {
    fn drop(&mut self) {
        if !self.closed {
            let _ = self.close();
        }
        if !self.closed {
            // Fatal native failure: retain both resources until process exit, never UAF.
            POISONED.store(true, Ordering::Release);
            if let Some(owner) = self.callbacks.take() {
                std::mem::forget(owner);
            }
            self.handle.0.take();
        }
    }
}

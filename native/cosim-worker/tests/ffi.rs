// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
use amsforge_cosim_worker::{
    contracts::{AcceptedObservation, AnalogObserver},
    error::WorkerError,
    ngspice::{abi, callbacks::CallbackOwner, library::NgspiceLibrary},
};
use std::{
    path::{Path, PathBuf},
    process::Command,
    sync::{
        atomic::{AtomicU64, Ordering},
        Arc, Mutex,
    },
};
static SERIAL: Mutex<()> = Mutex::new(());
static NEXT: AtomicU64 = AtomicU64::new(0);
struct Shim {
    dir: PathBuf,
    path: PathBuf,
}
impl Shim {
    fn new(mode: &str) -> Self {
        let dir = std::env::temp_dir().join(format!(
            "amsforge-ffi-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&dir).unwrap();
        let path = dir.join("shim.so");
        let mut command = Command::new("cc");
        command.args([
            "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror", "-pthread",
        ]);
        if mode == "wrong" {
            let c = dir.join("wrong.c");
            std::fs::write(&c, "int ngSpice_Init=1;\n").unwrap();
            command.arg(c);
        } else {
            command.arg("-I").arg(
                std::env::var("AMSFORGE_NGSPICE_INCLUDE")
                    .unwrap_or_else(|_| "/opt/amsforge/tools/ngspice-storage/include".into()),
            );
            if mode == "missing" {
                command.arg("-DOMIT_CIRCUIT");
            }
            if mode.starts_with("quit-") {
                command.arg("-DQUIT_STATUS_ONE");
            }
            if mode == "quit-missing-ack" {
                command.arg("-DMISSING_QUIT_ACK");
            }
            command.arg(
                Path::new(env!("CARGO_MANIFEST_DIR"))
                    .join("../../tests/backend/fixtures/native_cosim_abi.c"),
            );
        }
        let output = command.arg("-o").arg(&path).output().unwrap();
        assert!(
            output.status.success(),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
        Self { dir, path }
    }
}
impl Drop for Shim {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.dir);
    }
}
#[derive(Default)]
struct Shared {
    samples: Mutex<Vec<AcceptedObservation>>,
    messages: Mutex<Vec<String>>,
    names: Mutex<Vec<String>>,
}
struct Recorder {
    shared: Arc<Shared>,
    panic: bool,
    fail: bool,
    reenter: Option<unsafe extern "C" fn()>,
}
impl AnalogObserver for Recorder {
    fn accepted(&mut self, o: &AcceptedObservation) -> Result<(), WorkerError> {
        if self.panic {
            panic!("injected callback panic");
        }
        if self.fail {
            return Err(WorkerError::new("test", "sink failed"));
        }
        if let Some(f) = self.reenter {
            unsafe {
                f();
            }
        }
        self.shared.samples.lock().unwrap().push(o.clone());
        Ok(())
    }
    fn message(&mut self, message: &str) -> Result<(), WorkerError> {
        self.shared.messages.lock().unwrap().push(message.into());
        Ok(())
    }
    fn initialized(&mut self, names: &[String]) -> Result<(), WorkerError> {
        *self.shared.names.lock().unwrap() = names.to_vec();
        Ok(())
    }
    fn source(&mut self, kind: &str, _: &str, _: f64) -> Result<f64, WorkerError> {
        Ok(if kind == "voltage" { 2.0 } else { 3.0 })
    }
    fn sync(
        &mut self,
        _: f64,
        _: f64,
        _: f64,
        _: i32,
        _: i32,
        _: i32,
    ) -> Result<Option<f64>, WorkerError> {
        Ok(Some(0.1))
    }
}
fn recorder() -> (Recorder, Arc<Shared>) {
    let shared = Arc::new(Shared::default());
    (
        Recorder {
            shared: shared.clone(),
            panic: false,
            fail: false,
            reenter: None,
        },
        shared,
    )
}
unsafe fn handle(path: &Path) -> *mut libc::c_void {
    use std::os::unix::ffi::OsStrExt;
    let c = std::ffi::CString::new(path.as_os_str().as_bytes()).unwrap();
    let h = libc::dlopen(c.as_ptr(), libc::RTLD_NOW | libc::RTLD_LOCAL);
    assert!(!h.is_null());
    h
}
#[test]
fn callback_payload_is_owned() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let shim = Shim::new("");
    let (observer, shared) = recorder();
    let mut lib = NgspiceLibrary::open(&shim.path, CallbackOwner::new(Box::new(observer))).unwrap();
    assert_eq!(*shared.names.lock().unwrap(), vec!["v(out)"]);
    lib.command("sample").unwrap();
    let observations = shared.samples.lock().unwrap();
    let first = &observations[0];
    assert_eq!(first.native_time, 0.25);
    assert_eq!(first.native_hex, "0x1.0000000000000p-2");
    assert_eq!(first.voltages, vec![("v(out)".into(), 0.5)]);
    drop(observations);
    lib.command("source").unwrap();
    lib.command("sync").unwrap();
    lib.circuit(&["title".into(), ".end".into()]).unwrap();
    lib.close().unwrap();
    assert_eq!(
        *shared.messages.lock().unwrap(),
        vec!["initialization", "teardown", "unloaded"]
    );
}
#[test]
fn panic_is_latched_without_unwinding() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let shim = Shim::new("");
    let (mut observer, _) = recorder();
    observer.panic = true;
    let mut lib = NgspiceLibrary::open(&shim.path, CallbackOwner::new(Box::new(observer))).unwrap();
    assert!(lib.command("sample").unwrap_err().message.contains("panic"));
    assert!(lib.command("sample").is_err());
    assert!(lib.close().is_err());
}
#[test]
fn callback_after_error_prevents_success() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let shim = Shim::new("");
    let (observer, shared) = recorder();
    let mut lib = NgspiceLibrary::open(&shim.path, CallbackOwner::new(Box::new(observer))).unwrap();
    assert!(lib.command("after-error").is_err());
    assert!(shared.samples.lock().unwrap().is_empty());
    assert!(lib.command("sample").is_err());
    assert!(lib.close().is_err());
}
#[test]
fn missing_or_wrong_symbol_refused() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    for mode in ["missing", "wrong"] {
        let shim = Shim::new(mode);
        let (observer, _) = recorder();
        assert!(NgspiceLibrary::open(&shim.path, CallbackOwner::new(Box::new(observer))).is_err());
    }
}
#[test]
fn wrong_thread_and_reentrant_callbacks_are_latched() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    for mode in ["thread", "reentrant"] {
        let shim = Shim::new("");
        let (mut observer, _) = recorder();
        let h = unsafe { handle(&shim.path) };
        if mode == "reentrant" {
            let p = unsafe { libc::dlsym(h, b"shim_reenter\0".as_ptr().cast()) };
            assert!(!p.is_null());
            observer.reenter = Some(unsafe {
                std::mem::transmute::<*mut libc::c_void, unsafe extern "C" fn()>(p)
            });
        }
        let mut lib =
            NgspiceLibrary::open(&shim.path, CallbackOwner::new(Box::new(observer))).unwrap();
        let error = lib
            .command(if mode == "thread" { "thread" } else { "sample" })
            .unwrap_err();
        assert!(error.message.contains(if mode == "thread" {
            "thread"
        } else {
            "reentrant"
        }));
        unsafe {
            libc::dlclose(h);
        }
        assert!(lib.close().is_err());
        drop(lib);
    }
}
#[test]
fn errors_and_controlled_exit_prevent_success() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    for command in ["command-error", "controlled", "nonfinite", "teardown-data"] {
        let shim = Shim::new("");
        let (observer, _) = recorder();
        let mut lib =
            NgspiceLibrary::open(&shim.path, CallbackOwner::new(Box::new(observer))).unwrap();
        if command == "teardown-data" {
            lib.command(command).unwrap();
            assert!(lib.close().is_err());
        } else {
            assert!(lib.command(command).is_err());
        }
    }
}
#[test]
fn c_layout_matches_pinned_headers() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let shim = Shim::new("");
    unsafe {
        let h = handle(&shim.path);
        let p = libc::dlsym(h, b"shim_layout\0".as_ptr().cast());
        assert!(!p.is_null());
        let probe: unsafe extern "C" fn(*mut usize, usize) -> usize = std::mem::transmute(p);
        let mut c = [0usize; 24];
        assert_eq!(probe(c.as_mut_ptr(), c.len()), c.len());
        libc::dlclose(h);
        macro_rules! offset {
            ($t:ty,$f:ident) => {{
                let v = std::mem::MaybeUninit::<$t>::uninit();
                let p = v.as_ptr();
                std::ptr::addr_of!((*p).$f) as usize - p as usize
            }};
        }
        use std::mem::size_of;
        let rust = [
            size_of::<abi::VecValues>(),
            offset!(abi::VecValues, name),
            offset!(abi::VecValues, creal),
            offset!(abi::VecValues, cimag),
            offset!(abi::VecValues, is_scale),
            offset!(abi::VecValues, is_complex),
            size_of::<abi::VecValuesAll>(),
            offset!(abi::VecValuesAll, veccount),
            offset!(abi::VecValuesAll, vecindex),
            offset!(abi::VecValuesAll, vecsa),
            size_of::<abi::VecInfo>(),
            offset!(abi::VecInfo, number),
            offset!(abi::VecInfo, vecname),
            offset!(abi::VecInfo, is_real),
            offset!(abi::VecInfo, pdvec),
            offset!(abi::VecInfo, pdvecscale),
            size_of::<abi::VecInfoAll>(),
            offset!(abi::VecInfoAll, name),
            offset!(abi::VecInfoAll, title),
            offset!(abi::VecInfoAll, date),
            offset!(abi::VecInfoAll, kind),
            offset!(abi::VecInfoAll, veccount),
            offset!(abi::VecInfoAll, vecs),
            size_of::<bool>(),
        ];
        assert_eq!(rust, c);
    }
}

#[test]
fn malformed_payloads_are_latched_before_observation() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    for command in [
        "null-data",
        "bad-count",
        "null-item",
        "missing-time",
        "negative-time",
    ] {
        let shim = Shim::new("");
        let (observer, shared) = recorder();
        let mut lib =
            NgspiceLibrary::open(&shim.path, CallbackOwner::new(Box::new(observer))).unwrap();
        assert!(lib.command(command).is_err(), "{command}");
        assert!(shared.samples.lock().unwrap().is_empty());
        assert!(lib.close().is_err());
    }
    let shim = Shim::new("");
    let (observer, shared) = recorder();
    let mut owner = CallbackOwner::new(Box::new(observer));
    owner.select(Some(std::collections::BTreeSet::from(["v(out)".into()])));
    let mut lib = NgspiceLibrary::open(&shim.path, owner).unwrap();
    lib.command("unselected-nan").unwrap();
    assert_eq!(shared.samples.lock().unwrap().len(), 1);
    lib.close().unwrap();
}
#[test]
fn callback_failure_during_initialization_is_latched() {
    struct Fail;
    impl AnalogObserver for Fail {
        fn accepted(&mut self, _: &AcceptedObservation) -> Result<(), WorkerError> {
            Ok(())
        }
        fn message(&mut self, _: &str) -> Result<(), WorkerError> {
            panic!("initialization panic");
        }
    }
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    let shim = Shim::new("");
    let result = NgspiceLibrary::open(&shim.path, CallbackOwner::new(Box::new(Fail)));
    assert!(result.err().unwrap().message.contains("panic"));
    let (observer, _) = recorder();
    NgspiceLibrary::open(&shim.path, CallbackOwner::new(Box::new(observer)))
        .unwrap()
        .close()
        .unwrap();
}
#[test]
fn direct_pinned_library_accepts_foreground_callbacks() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    struct Observe(Arc<Shared>);
    impl AnalogObserver for Observe {
        fn accepted(&mut self, o: &AcceptedObservation) -> Result<(), WorkerError> {
            self.0.samples.lock().unwrap().push(o.clone());
            Ok(())
        }
    }
    let shared = Arc::new(Shared::default());
    let observer = Observe(shared.clone());
    let path = std::env::var("AMSFORGE_TEST_NGSPICE_LIBRARY")
        .unwrap_or_else(|_| "/opt/amsforge/tools/ngspice-storage/lib/libngspice.so".into());
    let mut lib =
        NgspiceLibrary::open(Path::new(&path), CallbackOwner::new(Box::new(observer))).unwrap();
    lib.command("set num_threads=1").unwrap();
    lib.circuit(&[
        "native ABI smoke".into(),
        "Vdrive in 0 1".into(),
        "R1 in out 1k".into(),
        "C1 out 0 1p".into(),
        ".tran 10p 1n uic".into(),
        ".end".into(),
    ])
    .unwrap();
    lib.command("run").unwrap();
    assert!(!lib.running().unwrap());
    let samples = shared.samples.lock().unwrap();
    assert!(!samples.is_empty());
    assert!(samples
        .iter()
        .all(|s| s.native_time.is_finite() && s.voltages.iter().all(|(_, v)| v.is_finite())));
    drop(samples);
    lib.close().unwrap();
}

#[test]
fn controlled_quit_acknowledgment_distinguishes_expected_status() {
    let _guard = SERIAL.lock().unwrap_or_else(|e| e.into_inner());
    for mode in ["quit-ack", "quit-missing-ack"] {
        let shim = Shim::new(mode);
        let (observer, _) = recorder();
        let mut lib =
            NgspiceLibrary::open(&shim.path, CallbackOwner::new(Box::new(observer))).unwrap();
        assert_eq!(lib.close().is_ok(), mode == "quit-ack");
    }
}

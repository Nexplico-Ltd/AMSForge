// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
//! Diagnostic-only attribution of simulation-loop wall time (M8.2 step 0).
//!
//! Every transition charges the time since the previous transition to the
//! category on top of the stack, so category totals sum to `loop_ns` exactly.
//! The recorder is thread-local and inert unless `begin` was called.
use crate::error::WorkerError;
use serde::Serialize;
use std::{
    io::Write,
    path::{Path, PathBuf},
    cell::{Cell, RefCell}, collections::BTreeMap, time::Instant};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Category {
    /// Coordinator time outside `advance` (base category; includes output writing).
    EventRuntime,
    /// `advance` self-time not otherwise attributed; its span count is the advance count.
    Other,
    /// Per-advance breakpoint, discontinuity and command-history round trips.
    HaltResume,
    /// Self-time inside the `resume` command, excluding callbacks.
    Solver,
    /// ngspice-invoked callbacks.
    Callback,
}

const ALL: [Category; 5] = [
    Category::EventRuntime,
    Category::Other,
    Category::HaltResume,
    Category::Solver,
    Category::Callback,
];

impl Category {
    pub fn name(self) -> &'static str {
        match self {
            Category::EventRuntime => "event_runtime",
            Category::Other => "other",
            Category::HaltResume => "halt_resume",
            Category::Solver => "solver",
            Category::Callback => "callback",
        }
    }
}

#[derive(Clone, Copy, Debug, Default, Serialize)]
pub struct CategoryTotals {
    pub ns: u64,
    pub count: u64,
}

#[derive(Clone, Debug, Serialize)]
pub struct BoundaryReport {
    pub schema_version: String,
    pub loop_ns: u64,
    pub categories: BTreeMap<String, CategoryTotals>,
    /// Self-time of kind-labelled spans (callback kinds); sums to the `callback` category.
    pub callback_kinds: BTreeMap<String, CategoryTotals>,
}

pub struct Recorder {
    clock: Box<dyn FnMut() -> u64>,
    start: u64,
    last: u64,
    stack: Vec<(Category, Option<&'static str>)>,
    totals: [CategoryTotals; 5],
    kinds: BTreeMap<&'static str, CategoryTotals>,
}

fn index(c: Category) -> usize {
    ALL.iter().position(|x| *x == c).expect("known category")
}

impl Recorder {
    pub fn new(mut clock: Box<dyn FnMut() -> u64>) -> Recorder {
        let start = clock();
        let mut totals = [CategoryTotals::default(); 5];
        totals[index(Category::EventRuntime)].count = 1;
        Recorder {
            clock,
            start,
            last: start,
            stack: vec![(Category::EventRuntime, None)],
            totals,
            kinds: BTreeMap::new(),
        }
    }
    fn charge(&mut self) {
        let now = (self.clock)();
        let (top, kind) = *self.stack.last().expect("base category present");
        let elapsed = now.saturating_sub(self.last);
        self.totals[index(top)].ns += elapsed;
        if let Some(kind) = kind {
            self.kinds.entry(kind).or_default().ns += elapsed;
        }
        self.last = now;
    }
    pub fn enter(&mut self, c: Category) {
        self.charge();
        self.totals[index(c)].count += 1;
        self.stack.push((c, None));
    }
    /// Enter a category with a kind label whose self-time is also reported per kind.
    pub fn enter_kind(&mut self, c: Category, kind: &'static str) {
        self.charge();
        self.totals[index(c)].count += 1;
        self.kinds.entry(kind).or_default().count += 1;
        self.stack.push((c, Some(kind)));
    }
    pub fn exit(&mut self) {
        if self.stack.len() > 1 {
            self.charge();
            self.stack.pop();
        }
    }
    pub fn finish(mut self) -> BoundaryReport {
        while self.stack.len() > 1 {
            self.exit();
        }
        self.charge();
        BoundaryReport {
            schema_version: "1.1".into(),
            loop_ns: self.last.saturating_sub(self.start),
            categories: ALL
                .iter()
                .map(|c| (c.name().to_string(), self.totals[index(*c)]))
                .collect(),
            callback_kinds: self.kinds.iter().map(|(k, v)| (k.to_string(), *v)).collect(),
        }
    }
}

thread_local! {
    static ACTIVE: RefCell<Option<Recorder>> = const { RefCell::new(None) };
    static ARMED: Cell<bool> = const { Cell::new(false) };
}

/// Request recording for the next `begin_if_armed` on this thread (diagnostic opt-in).
pub fn arm() {
    ARMED.with(|a| a.set(true));
}

/// Start recording only if `arm` was called; arming is consumed.
pub fn begin_if_armed() {
    if ARMED.with(|a| a.replace(false)) {
        begin();
    }
}

/// Start recording on this thread with a monotonic nanosecond clock.
pub fn begin() {
    let origin = Instant::now();
    let clock = Box::new(move || origin.elapsed().as_nanos() as u64);
    ACTIVE.with(|a| *a.borrow_mut() = Some(Recorder::new(clock)));
}

/// RAII span; inert when no recorder is active on this thread.
pub struct Span {
    live: bool,
}

pub fn span(c: Category) -> Span {
    let live = ACTIVE.with(|a| match a.borrow_mut().as_mut() {
        Some(r) => {
            r.enter(c);
            true
        }
        None => false,
    });
    Span { live }
}

/// Like `span`, additionally attributing self-time to a labelled kind.
pub fn span_kind(c: Category, kind: &'static str) -> Span {
    let live = ACTIVE.with(|a| match a.borrow_mut().as_mut() {
        Some(r) => {
            r.enter_kind(c, kind);
            true
        }
        None => false,
    });
    Span { live }
}

impl Drop for Span {
    fn drop(&mut self) {
        if self.live {
            ACTIVE.with(|a| {
                if let Some(r) = a.borrow_mut().as_mut() {
                    r.exit();
                }
            });
        }
    }
}

/// Environment variable naming the diagnostic report file (absent: diagnostics off).
pub const REPORT_ENV: &str = "AMSFORGE_BOUNDARY_TIMING_FILE";

/// Validate a requested report path: it must not exist and its parent must.
pub fn report_path(value: Option<&str>) -> Result<Option<PathBuf>, WorkerError> {
    let Some(value) = value else { return Ok(None) };
    let path = PathBuf::from(value);
    if std::fs::symlink_metadata(&path).is_ok() {
        return Err(WorkerError::new(
            "invocation",
            format!("{REPORT_ENV} target must not exist"),
        ));
    }
    let parent = path.parent().filter(|p| !p.as_os_str().is_empty());
    if !parent.map_or(true, Path::is_dir) {
        return Err(WorkerError::new(
            "invocation",
            format!("{REPORT_ENV} parent directory must exist"),
        ));
    }
    Ok(Some(path))
}

pub fn report_path_from_env() -> Result<Option<PathBuf>, WorkerError> {
    report_path(std::env::var(REPORT_ENV).ok().as_deref())
}

/// Write the report with `create_new`; sorted keys follow from `BTreeMap`.
pub fn write_report(path: &Path, report: &BoundaryReport) -> Result<(), WorkerError> {
    let mut bytes = serde_json::to_vec(report)?;
    bytes.push(b'\n');
    let mut file = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)?;
    file.write_all(&bytes)?;
    Ok(())
}

/// Stop recording and return the report, or `None` if recording was not active.
pub fn finish() -> Option<BoundaryReport> {
    ACTIVE.with(|a| a.borrow_mut().take().map(Recorder::finish))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn scripted(times: Vec<u64>) -> Box<dyn FnMut() -> u64> {
        let mut iter = times.into_iter();
        Box::new(move || iter.next().expect("scripted clock exhausted"))
    }
    fn nested_report() -> BoundaryReport {
        // new@0, Other@10, Solver@20, Callback@25, exit@30, exit@50, exit@60, finish@70
        let mut r = Recorder::new(scripted(vec![0, 10, 20, 25, 30, 50, 60, 70]));
        r.enter(Category::Other);
        r.enter(Category::Solver);
        r.enter(Category::Callback);
        r.exit();
        r.exit();
        r.exit();
        r.finish()
    }
    fn ns(r: &BoundaryReport, name: &str) -> u64 {
        r.categories[name].ns
    }

    #[test]
    fn nested_spans_charge_self_time_to_innermost() {
        let r = nested_report();
        assert_eq!(ns(&r, "callback"), 5);
        assert_eq!(ns(&r, "solver"), 25);
        assert_eq!(ns(&r, "other"), 20);
        assert_eq!(ns(&r, "event_runtime"), 20);
        assert_eq!(ns(&r, "halt_resume"), 0);
    }
    #[test]
    fn category_ns_sum_to_loop_ns() {
        let r = nested_report();
        assert_eq!(r.loop_ns, 70);
        assert_eq!(r.categories.values().map(|c| c.ns).sum::<u64>(), r.loop_ns);
    }
    #[test]
    fn counts_equal_spans_entered() {
        let r = nested_report();
        assert_eq!(r.categories["callback"].count, 1);
        assert_eq!(r.categories["solver"].count, 1);
        assert_eq!(r.categories["other"].count, 1);
        assert_eq!(r.categories["event_runtime"].count, 1);
        assert_eq!(r.categories["halt_resume"].count, 0);
    }
    #[test]
    fn exit_on_early_return_pops_via_guard() {
        fn failing() -> Result<(), ()> {
            let _outer = span(Category::Other);
            let _inner = span(Category::Solver);
            Err(())?;
            Ok(())
        }
        begin();
        assert!(failing().is_err());
        let r = finish().expect("recorder was active");
        assert_eq!(r.categories["other"].count, 1);
        assert_eq!(r.categories["solver"].count, 1);
        assert_eq!(r.categories.values().map(|c| c.ns).sum::<u64>(), r.loop_ns);
    }
    #[test]
    fn callback_kinds_split_the_callback_category() {
        // new@0, send_data@10..30 (20), source@40..45 (5), finish@50
        let mut r = Recorder::new(scripted(vec![0, 10, 30, 40, 45, 50]));
        r.enter_kind(Category::Callback, "send_data");
        r.exit();
        r.enter_kind(Category::Callback, "source");
        r.exit();
        let report = r.finish();
        assert_eq!(report.schema_version, "1.1");
        assert_eq!(report.callback_kinds["send_data"].ns, 20);
        assert_eq!(report.callback_kinds["send_data"].count, 1);
        assert_eq!(report.callback_kinds["source"].ns, 5);
        assert_eq!(report.categories["callback"].ns, 25);
    }
    #[test]
    fn span_kind_is_inert_without_begin_and_counts_when_active() {
        {
            let _s = span_kind(Category::Callback, "sync");
        }
        assert!(finish().is_none());
        begin();
        {
            let _s = span_kind(Category::Callback, "sync");
        }
        let r = finish().unwrap();
        assert_eq!(r.callback_kinds["sync"].count, 1);
        assert_eq!(r.categories["callback"].count, 1);
    }
    #[test]
    fn begin_if_armed_is_inert_unless_armed() {
        begin_if_armed();
        assert!(finish().is_none(), "unarmed begin_if_armed must not record");
        arm();
        begin_if_armed();
        {
            let _s = span(Category::Solver);
        }
        let r = finish().expect("armed recorder was active");
        assert_eq!(r.categories["solver"].count, 1);
        begin_if_armed();
        assert!(finish().is_none(), "arming is consumed by one begin");
    }
    fn scratch(name: &str) -> std::path::PathBuf {
        std::env::temp_dir().join(format!("m82-boundary-{}-{name}", std::process::id()))
    }
    #[test]
    fn report_path_absent_when_variable_unset() {
        assert!(report_path(None).unwrap().is_none());
    }
    #[test]
    fn existing_report_path_is_rejected_before_run() {
        let path = scratch("exists.json");
        std::fs::write(&path, b"x").unwrap();
        let err = report_path(path.to_str()).unwrap_err();
        std::fs::remove_file(&path).unwrap();
        assert!(err.message.contains("must not exist"), "{err}");
    }
    #[test]
    fn report_path_with_missing_parent_is_rejected() {
        let path = scratch("no-such-dir").join("report.json");
        assert!(report_path(path.to_str()).is_err());
    }
    #[test]
    fn write_report_refuses_overwrite_and_round_trips() {
        let path = scratch("write.json");
        let report = nested_report();
        write_report(&path, &report).unwrap();
        assert!(write_report(&path, &report).is_err());
        let parsed: serde_json::Value =
            serde_json::from_slice(&std::fs::read(&path).unwrap()).unwrap();
        std::fs::remove_file(&path).unwrap();
        assert_eq!(parsed["loop_ns"], 70);
        assert_eq!(parsed["categories"]["solver"]["ns"], 25);
    }
    #[test]
    fn span_is_inert_without_begin() {
        {
            let _s = span(Category::Solver);
        }
        assert!(finish().is_none());
    }
}

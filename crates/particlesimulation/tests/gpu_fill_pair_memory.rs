//! M1-025: in a `--fill-pair` run the second fill reports the peak device memory that the same fill
//! reports alone, with the larger fill second and with the smaller fill second. Runs the built command,
//! because the pair path is in `main.rs`. Needs a CUDA device (`--features gpu`).
//!
//! M1-046: the record's figure comes from the free memory of the whole card, so other processes move it.
//! The test therefore reads, through NVML, the memory of the run's own process at the two points the
//! record uses: while the fill is being prepared (its baseline) and while it runs (its peak). This is always
//! judged. The record's own figures are judged too if no other process changed its memory meanwhile;
//! otherwise the log says "not assessed: card shared" for them.
#![cfg(feature = "gpu")]
use std::ffi::{c_char, c_int, c_uint, c_void, CStr, CString};
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;
use std::time::Duration;

/// Declared in validation/runs/M1-025/NOTES.md before the fix.
const TOLERANCE_BYTES: u64 = 2 * 1024 * 1024;
const SAMPLE_INTERVAL: Duration = Duration::from_millis(1);

extern "C" {
    fn dlopen(name: *const c_char, flags: c_int) -> *mut c_void;
    fn dlsym(lib: *mut c_void, name: *const c_char) -> *mut c_void;
}

/// nvmlProcessInfo_t of the `_v3` call.
#[repr(C)]
#[derive(Clone, Copy, Default)]
struct ProcessInfo { pid: c_uint, used: u64, gpu_instance: c_uint, compute_instance: c_uint }

#[repr(C)]
#[derive(Default)]
struct MemoryInfo { total: u64, free: u64, used: u64 }

type ProcessesFn = unsafe extern "C" fn(*mut c_void, *mut c_uint, *mut ProcessInfo) -> c_int;
type MemoryFn = unsafe extern "C" fn(*mut c_void, *mut MemoryInfo) -> c_int;

/// The three NVML calls the test needs, from the library that comes with the driver.
struct Nvml { device: *mut c_void, processes: ProcessesFn, memory: MemoryFn }

impl Nvml {
    /// The card that the run will use: CUDA device 0 of this environment, found by its PCI address.
    fn new() -> Self {
        use cudarc::driver::{result, sys};
        result::init().unwrap();
        let dev = result::device::get(0).unwrap();
        let mut bus = [0 as c_char; 32];
        // SAFETY: the buffer length is passed; signatures are those of nvml.h.
        unsafe {
            sys::cuDeviceGetPCIBusId(bus.as_mut_ptr(), bus.len() as c_int, dev).result().unwrap();
            let lib = dlopen(c"libnvidia-ml.so.1".as_ptr(), 2 /* RTLD_NOW */);
            assert!(!lib.is_null(), "libnvidia-ml.so.1 not found");
            let sym = |name: &str| {
                let p = dlsym(lib, CString::new(name).unwrap().as_ptr());
                assert!(!p.is_null(), "NVML has no {name}");
                p
            };
            let init: unsafe extern "C" fn() -> c_int = std::mem::transmute(sym("nvmlInit_v2"));
            let by_bus: unsafe extern "C" fn(*const c_char, *mut *mut c_void) -> c_int = std::mem::transmute(sym("nvmlDeviceGetHandleByPciBusId_v2"));
            assert_eq!(init(), 0, "nvmlInit");
            let mut device = std::ptr::null_mut();
            assert_eq!(by_bus(bus.as_ptr(), &mut device), 0, "NVML does not know {:?}", CStr::from_ptr(bus.as_ptr()));
            Nvml {
                device,
                processes: std::mem::transmute::<*mut std::ffi::c_void, unsafe extern "C" fn(*mut std::ffi::c_void, *mut u32, *mut ProcessInfo) -> i32>(sym("nvmlDeviceGetComputeRunningProcesses_v3")),
                memory: std::mem::transmute::<*mut std::ffi::c_void, unsafe extern "C" fn(*mut std::ffi::c_void, *mut MemoryInfo) -> i32>(sym("nvmlDeviceGetMemoryInfo")),
            }
        }
    }
    /// Bytes that process `pid` uses on the card; None while the driver does not list it.
    fn own(&self, pid: u32) -> Option<u64> {
        let mut list = [ProcessInfo::default(); 128];
        let mut n = list.len() as c_uint;
        // SAFETY: n is the length of the list.
        let rc = unsafe { (self.processes)(self.device, &mut n, list.as_mut_ptr()) };
        assert_eq!(rc, 0, "nvmlDeviceGetComputeRunningProcesses");
        let used = list[..n as usize].iter().find(|p| p.pid == pid)?.used;
        assert_ne!(used, u64::MAX, "the driver does not report memory per process here");
        Some(used)
    }
    fn whole_card(&self) -> u64 {
        let mut m = MemoryInfo::default();
        // SAFETY: plain out-parameter.
        assert_eq!(unsafe { (self.memory)(self.device, &mut m) }, 0, "nvmlDeviceGetMemoryInfo");
        m.used
    }
}

struct Sample { phase: usize, own: u64, others: u64 }

/// Run the command and sample its memory. The phase is the number of fills allocated plus the number of
/// fills done, from the lines the command prints: fill i is prepared in phase 2 i and runs in phase 2 i + 1.
fn run(nvml: &Nvml, args: &[&str]) -> Vec<Sample> {
    let mut child = Command::new(env!("CARGO_BIN_EXE_particlesimulation")).arg("run").args(args)
        .stdout(Stdio::null()).stderr(Stdio::piped()).spawn().unwrap();
    let phase = Arc::new(AtomicUsize::new(0));
    let (lines, seen) = (BufReader::new(child.stderr.take().unwrap()).lines(), phase.clone());
    let reader = std::thread::spawn(move || {
        let mut log = String::new();
        for l in lines.map_while(Result::ok) {
            if ["gear_sump: fill ", "gear_sump fill ", "collector: "].iter().any(|m| l.starts_with(m)) { seen.fetch_add(1, Ordering::SeqCst); }
            log += &l;
            log.push('\n');
        }
        log
    });
    let mut samples = Vec::new();
    let status = loop {
        if let Some(s) = child.try_wait().unwrap() { break s; }
        let before = phase.load(Ordering::SeqCst);
        // Two equal readings around the card's figure, in one phase: otherwise the run changed its memory meanwhile.
        let (own, card) = (nvml.own(child.id()), nvml.whole_card());
        if let Some(own) = own {
            if nvml.own(child.id()) == Some(own) && phase.load(Ordering::SeqCst) == before {
                samples.push(Sample { phase: before, own, others: card.saturating_sub(own) });
            }
        }
        std::thread::sleep(SAMPLE_INTERVAL);
    };
    let log = reader.join().unwrap();
    assert!(status.success(), "run {args:?} failed: {log}");
    samples
}

/// What one fill used, seen from outside, and whether the rest of the card stood still meanwhile.
struct Usage { peak: u64, quiet: bool }

fn usage(samples: &[Sample], fill: usize) -> Usage {
    let (prepare, running) = (2 * fill, 2 * fill + 1);
    // The baseline is taken just before the host places the particles, which is nearly all of the phase: it is
    // the level held for most samples. The lowest level would hide the M1-025 fault, a baseline that is too high.
    let mut count = std::collections::BTreeMap::new();
    for s in samples.iter().filter(|s| s.phase == prepare) { *count.entry(s.own).or_insert(0usize) += 1; }
    let baseline = *count.iter().max_by_key(|(_, n)| **n).expect("no sample while the fill was prepared").0;
    let top = samples.iter().filter(|s| s.phase == running).map(|s| s.own).max().expect("no sample while the fill ran");
    let first = samples.iter().position(|s| s.phase == prepare && s.own == baseline).unwrap();
    let mut span = samples[first..].iter().filter(|s| s.phase <= running);
    Usage { peak: top.saturating_sub(baseline), quiet: span.all(|s| s.others == samples[first].others) }
}

fn recorded_peak(record: &Path) -> u64 {
    let r: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(record).unwrap()).unwrap();
    r["gear_sump"]["device_memory"]["peak_used_bytes"].as_u64().unwrap()
}

/// Straight to stderr: the test harness hides what a passing test prints with `eprintln!`.
#[allow(clippy::explicit_write)] // writes directly to stderr bypassing cargo test output capture
fn log(line: &str) { writeln!(std::io::stderr(), "{line}").unwrap(); }

#[test]
fn second_fill_of_a_pair_reports_the_peak_it_has_alone() {
    let nvml = Nvml::new();
    let dir = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join("fill_pair_memory");
    std::fs::create_dir_all(&dir).unwrap();
    // The committed case with a window of a few milliseconds: the buffers are allocated before the first step.
    let src = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../cases/gear_sump/gear_sump_collector.json");
    let mut case: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(src).unwrap()).unwrap();
    case["gear_sump"]["wcsph"]["end_time_s"] = 0.004.into();
    case["gear_sump"]["collector"]["observation_start_s"] = 0.002.into();
    case["gear_sump"]["collector"]["csv_interval_s"] = 0.001.into();
    let case_path = dir.join("case.json");
    std::fs::write(&case_path, case.to_string()).unwrap();
    let case_path = case_path.to_str().unwrap();

    for (first, second, name) in [("0.019", "0.027", "fill27"), ("0.027", "0.019", "fill19")] {
        let alone_record = dir.join(format!("alone_{name}.json"));
        let alone = usage(&run(&nvml, &[case_path, "--fill-height", second, "--out", alone_record.to_str().unwrap()]), 0);
        let pair_dir = dir.join(format!("pair_{name}_second"));
        let pair = usage(&run(&nvml, &[case_path, "--fill-pair", first, second, "--out-dir", pair_dir.to_str().unwrap()]), 1);
        log(&format!("{first} then {second}, own process: second fill {} B, alone {} B", pair.peak, alone.peak));
        assert!(alone.peak > 0 && alone.peak.abs_diff(pair.peak) <= TOLERANCE_BYTES,
            "{first} then {second}: the second fill's peak differs from the same fill alone by more than {TOLERANCE_BYTES} B");

        let (a, p) = (recorded_peak(&alone_record), recorded_peak(&pair_dir.join(format!("run_record_{name}.json"))));
        if alone.quiet && pair.quiet {
            log(&format!("{first} then {second}, run records: second fill {p} B, alone {a} B"));
            assert!(a > 0 && a.abs_diff(p) <= TOLERANCE_BYTES, "{first} then {second}: the recorded peaks differ by more than {TOLERANCE_BYTES} B");
        } else {
            log(&format!("{first} then {second}, run records: not assessed: card shared (second fill {p} B, alone {a} B). To assess \
                them, run `cargo test --features gpu --test gpu_fill_pair_memory` on a card that no other process uses"));
        }
    }
}

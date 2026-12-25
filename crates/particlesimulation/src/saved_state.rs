//! Saved state of a scene run (M1-063): write it at an interval, go on from it later.
//!
//! The file holds everything a step takes from the one before: the fluid slots (position, velocity, density, removal flag), the
//! particle pool (ids, free stack, counters, ledger, return schedule, log of excluded oil), the guard accumulators, and the rows the run loop has
//! collected. It leaves out what each step computes again: wall poses, wall velocities and accelerations, neighbour lists, rates,
//! per-body loads, and the step-start positions of the pool (stored and used within one step).
//!
//! Layout, little endian: [`MAGIC`], format (u32), header length (u64), header (JSON), then arrays, then the FNV-1a 64 checksum of
//! all bytes before it. An array is element size (u32), count (u64), values. Floats that are read back are stored as bits:
//! serde_json does not promise to read a float back exactly.
//!
//! Production caller: `scene::run_with`, for the CLI options `--save-every` and `--resume` (`main.rs`).
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::fs::File;
use std::io::{self, BufReader, BufWriter, Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};

use cudarc::driver::{CudaSlice, DeviceRepr};

use crate::scene::SceneCase;
use crate::wcsph::Solver;
use crate::{Gpu, CODE_REVISION};

type DynErr = Box<dyn std::error::Error>;

pub const MAGIC: &[u8; 8] = b"PSSTATE\0";
/// Raise it with every change of the header, the arrays or their order.
/// 2: rows of the excluded particles after the pool (M1-081).
pub const FORMAT: u32 = 2;
/// Saved states kept beside the record.
pub const KEEP: usize = 2;

/// FNV-1a 64-bit (finds damage and tells case texts apart; not cryptographic).
#[derive(Clone, Copy)]
pub struct Fnv(u64);

impl Default for Fnv { fn default() -> Self { Fnv(0xcbf29ce484222325) } }

impl Fnv {
    pub fn add(&mut self, b: &[u8]) { for &x in b { self.0 = (self.0 ^ x as u64).wrapping_mul(0x100000001b3); } }
    pub fn hex(&self) -> String { format!("{:016x}", self.0) }
}

/// Hash of a text, as written in run records (`case_fnv1a64`).
pub fn fnv1a64(b: &[u8]) -> String { let mut h = Fnv::default(); h.add(b); h.hex() }

/// Writer that keeps the checksum and the number of the bytes written.
struct Summed<W> { w: W, sum: Fnv, bytes: u64 }

impl<W: Write> Write for Summed<W> {
    fn write(&mut self, b: &[u8]) -> io::Result<usize> {
        let n = self.w.write(b)?;
        self.sum.add(&b[..n]);
        self.bytes += n as u64;
        Ok(n)
    }
    fn flush(&mut self) -> io::Result<()> { self.w.flush() }
}

/// Values stored bit for bit.
trait Element: Copy + Default + DeviceRepr {
    const SIZE: usize;
    fn put(self, out: &mut Vec<u8>);
    fn get(b: &[u8]) -> Self;
}
macro_rules! element { ($($t:ty),*) => { $(impl Element for $t {
    const SIZE: usize = size_of::<$t>();
    fn put(self, out: &mut Vec<u8>) { out.extend_from_slice(&self.to_le_bytes()); }
    fn get(b: &[u8]) -> Self { <$t>::from_le_bytes(b.try_into().expect("element size")) }
})* } }
element!(f64, u64, u32);

/// Elements converted at a time.
const CHUNK: usize = 1 << 16;

fn write_array<T: Element>(w: &mut impl Write, v: &[T]) -> io::Result<()> {
    w.write_all(&(T::SIZE as u32).to_le_bytes())?;
    w.write_all(&(v.len() as u64).to_le_bytes())?;
    let mut buf = Vec::with_capacity(CHUNK.min(v.len()) * T::SIZE);
    for c in v.chunks(CHUNK) {
        buf.clear();
        c.iter().for_each(|x| x.put(&mut buf));
        w.write_all(&buf)?;
    }
    Ok(())
}

/// Read one array; `want`: the count it must have.
fn read_array<T: Element>(r: &mut impl Read, want: Option<usize>) -> Result<Vec<T>, DynErr> {
    let (mut a, mut b) = ([0u8; 4], [0u8; 8]);
    r.read_exact(&mut a)?;
    r.read_exact(&mut b)?;
    let (size, n) = (u32::from_le_bytes(a) as usize, u64::from_le_bytes(b) as usize);
    if size != T::SIZE || want.is_some_and(|w| w != n) {
        return Err(format!("saved state: an array holds {n} values of {size} bytes, this run needs {want:?} of {}", T::SIZE).into());
    }
    let (mut v, mut buf) = (Vec::with_capacity(n), vec![0u8; CHUNK.min(n) * T::SIZE]);
    while v.len() < n {
        let b = &mut buf[..CHUNK.min(n - v.len()) * T::SIZE];
        r.read_exact(b)?;
        v.extend(b.chunks_exact(T::SIZE).map(T::get));
    }
    Ok(v)
}

/// Program and card of one part of a run.
pub fn whoami(gpu: &Gpu) -> Value {
    json!({"code_revision": CODE_REVISION, "device": gpu.device_name(), "pci_bus_id": gpu.pci_bus_id(), "unix_time_s": unix_s()})
}

fn unix_s() -> u64 { std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0, |d| d.as_secs()) }

/// Hash of a case as it runs (command-line changes included), without its end time and the interval of the cell order.
pub fn case_hash(case: &SceneCase) -> Result<String, DynErr> { Ok(fnv1a64(without_end(case)?.to_string().as_bytes())) }

fn without_end(case: &SceneCase) -> Result<Value, DynErr> {
    // The reach test of the wall maps (M1-115) changes no number: a run may go on with or without it.
    let case = &SceneCase { wcsph: crate::wcsph::WcsphParams { wall_map_reach_test: false, ..case.wcsph.clone() }, ..case.clone() };
    let mut v = serde_json::to_value(case)?;
    let w = v["wcsph"].as_object_mut().ok_or("case without wcsph")?;
    w.remove("end_time_s");
    // M1-115: where the particles lie in memory is no part of the case; a run may go on with another interval, or with none.
    w.remove("reorder_every");
    Ok(v)
}

/// Strip M1-123 Stage 1 retired `wcsph` keys from an archived saved-state header when and only when
/// their value equals the retired default-off value, so older `.bin` checkpoints (such as
/// `base_2mm_3s.bin`) resume cleanly while any non-default retired setting is still refused.
fn strip_retired_default_off_wcsph_keys(case: &mut Value) {
    let Some(w) = case.get_mut("wcsph").and_then(Value::as_object_mut) else { return };
    const RETIRED_BOOL_FALSE: &[&str] = &[
        "no_shift_at_walls",
        "shift_tangent_at_walls",
        "shift_wall_tangent_symmetric",
        "wall_density_prescribed_velocity",
        "wall_no_penetration",
        "wall_map_inward_damping",
        "tension_control",
    ];
    const RETIRED_F64_ZERO: &[&str] = &[
        "riemann_dissipation_low_mach_cut",
        "density_reset_two_sided_below_ksum",
        "no_suction_below_kernel_sum",
        "wall_density_ghost_within_spacings",
        "wall_density_ghost_ramp_spacings",
        "wall_density_ghost_impact_mach",
        "wall_barrier_spacings",
        "wall_barrier_stiffness",
        "wall_barrier_damping",
    ];
    for &k in RETIRED_BOOL_FALSE {
        if w.get(k) == Some(&Value::Bool(false)) { w.remove(k); }
    }
    for &k in RETIRED_F64_ZERO {
        if w.get(k).and_then(Value::as_f64) == Some(0.0) { w.remove(k); }
    }
    if w.get("wall_barrier_exponent").and_then(Value::as_u64) == Some(2) {
        w.remove("wall_barrier_exponent");
    }
    if w.get("scheme_profile").is_some_and(Value::is_null) {
        w.remove("scheme_profile");
    }
    if w.get("density_follows_shift").and_then(Value::as_str) == Some("none") {
        w.remove("density_follows_shift");
    }
}

/// Names of the settings that differ.
fn differing(a: &Value, b: &Value, at: &str, out: &mut Vec<String>) {
    let name = |k: &str| if at.is_empty() { k.to_string() } else { format!("{at}.{k}") };
    match (a, b) {
        (Value::Object(x), Value::Object(y)) => {
            for k in x.keys().chain(y.keys().filter(|k| !x.contains_key(*k))) {
                differing(x.get(k).unwrap_or(&Value::Null), y.get(k).unwrap_or(&Value::Null), &name(k), out);
            }
        }
        (Value::Array(x), Value::Array(y)) if x.len() == y.len() => x.iter().zip(y).enumerate().for_each(|(k, (p, q))| differing(p, q, &name(&k.to_string()), out)),
        _ => if a != b { out.push(at.to_string()) },
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Header {
    /// The case without its end time and the interval of the cell order, and its hash ([`case_hash`]).
    pub case: Value,
    pub case_fnv1a64: String,
    /// Who saved it ([`whoami`]).
    pub saved_by: Value,
    /// Steps done.
    pub step: u64,
    pub time_s: f64,
    /// Steps of the whole run, its end time and its step size (bits).
    pub steps: u64,
    pub end_time_bits: u64,
    pub dt_bits: u64,
    /// Number of rows of the run loop's arrays, which follow the header.
    pub host_arrays: usize,
    /// Earlier resumes of this run, oldest first.
    pub resumes: Vec<Value>,
    /// Intervals of the cell order so far (M1-115); absent if it has never been on, and in older files. No step depends on it, so the format stays.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub cell_order: Vec<crate::cell_order::Part>,
}

/// A saved state whose checksum is right. The particle arrays stay in the file until [`SavedState::restore`].
pub struct SavedState {
    pub path: PathBuf,
    pub header: Header,
    /// Rows of the run loop (`scene::RunLog`).
    pub host: Vec<Vec<f64>>,
    arrays_at: u64,
}

impl SavedState {
    /// Open a file: refuses another format and any damage.
    pub fn open(path: &Path) -> Result<Self, DynErr> {
        let name = path.display();
        let damaged = |what: &str| -> DynErr { format!("{name} is damaged ({what}); use the other saved state beside it").into() };
        let file = File::open(path).map_err(|e| format!("cannot read the saved state {name}: {e}"))?;
        let len = file.metadata()?.len();
        let mut r = BufReader::with_capacity(1 << 20, file);
        let mut head = [0u8; 20];
        if len < 28 { return Err(damaged("it is too short")); }
        r.read_exact(&mut head)?;
        if &head[..8] != MAGIC { return Err(format!("{name} is not a saved state of particlesimulation").into()); }
        let format = u32::from_le_bytes(head[8..12].try_into()?);
        if format != FORMAT { return Err(format!("{name} has format {format}; this program reads format {FORMAT}").into()); }
        let (mut sum, mut left, mut buf) = (Fnv::default(), len - 28, vec![0u8; 1 << 20]);
        sum.add(&head);
        while left > 0 {
            let n = left.min(buf.len() as u64) as usize;
            r.read_exact(&mut buf[..n])?;
            sum.add(&buf[..n]);
            left -= n as u64;
        }
        let mut end = [0u8; 8];
        r.read_exact(&mut end)?;
        if u64::from_le_bytes(end) != sum.0 { return Err(damaged("its checksum is wrong")); }
        // The bytes are the ones written, so the lengths in them can be trusted.
        r.seek(SeekFrom::Start(20))?;
        let mut text = vec![0u8; u64::from_le_bytes(head[12..20].try_into()?) as usize];
        r.read_exact(&mut text)?;
        let header: Header = serde_json::from_slice(&text)?;
        let host = (0..header.host_arrays).map(|_| read_array(&mut r, None)).collect::<Result<_, _>>()?;
        let arrays_at = r.stream_position()?;
        Ok(SavedState { path: path.to_path_buf(), header, host, arrays_at })
    }

    pub fn dt_s(&self) -> f64 { f64::from_bits(self.header.dt_bits) }
    pub fn end_time_s(&self) -> f64 { f64::from_bits(self.header.end_time_bits) }

    /// Whether `case` may go on from this state: the same case but for a later end, and the same code revision.
    /// A revision with uncommitted changes ("-dirty") or an unknown one is never the same.
    pub fn check(&self, case: &SceneCase, allow_other_revision: bool) -> Result<(), DynErr> {
        self.check_with_options(case, allow_other_revision, false)
    }

    /// As [`SavedState::check`], with opt-in `allow_other_cfl` (`--allow-other-cfl`, default `false`):
    /// when enabled, a case that differs ONLY in `wcsph.cfl` is accepted so a run may continue with a
    /// new step size (`time_offset_s` / `step_offset` in `scene::run_timed`). Any other difference is still refused.
    pub fn check_with_options(&self, case: &SceneCase, allow_other_revision: bool, allow_other_cfl: bool) -> Result<(), DynErr> {
        let (h, name) = (&self.header, self.path.display());
        if h.case_fnv1a64 != case_hash(case)? {
            // Both sides through text: serde_json may read a float back one bit off.
            let mut saved_case = h.case.clone();
            strip_retired_default_off_wcsph_keys(&mut saved_case);
            let (mut d, now) = (Vec::new(), serde_json::from_str(&without_end(case)?.to_string())?);
            differing(&saved_case, &now, "", &mut d);
            if !d.is_empty() && !(allow_other_cfl && d.len() == 1 && d[0] == "wcsph.cfl") {
                return Err(format!("{name} belongs to another case; different: {}", d.join(", ")).into());
            }
        }
        let end = case.wcsph.end_time_s;
        if end < self.end_time_s() {
            return Err(format!("{name} belongs to a run to {} s, this one ends at {end} s; only a later end is allowed (--end-time)", self.end_time_s()).into());
        }
        let theirs = h.saved_by["code_revision"].as_str().unwrap_or("unknown");
        if !allow_other_revision && !same_revision(theirs, CODE_REVISION) {
            return Err(format!("{name} was saved by code revision {theirs}, this is {CODE_REVISION}; add --allow-other-revision to go on all the same").into());
        }
        Ok(())
    }

    /// Steps of the run to `end` with the step size of the first run. A later end is met at the first whole step at or after it.
    pub fn steps_to(&self, end: f64) -> u64 {
        if end == self.end_time_s() { self.header.steps } else { (end / self.dt_s() - 1e-6).ceil() as u64 }
    }

    /// Put the state on the device, into a solver just built for the same case.
    pub fn restore(&self, gpu: &Gpu, solver: &mut Solver) -> Result<(), DynErr> {
        let mut r = BufReader::with_capacity(1 << 20, File::open(&self.path)?);
        r.seek(SeekFrom::Start(self.arrays_at))?;
        visit(gpu, solver, &mut Restore(&mut r))?;
        solver.steps_done = self.header.step;
        solver.time_s = solver.steps_done as f64 * solver.d.dt_s;
        Ok(())
    }
}

fn same_revision(a: &str, b: &str) -> bool { a == b && a != "unknown" && !a.ends_with("-dirty") }

/// What to do with each array a step takes from the one before: one order for writing and reading.
trait Visitor {
    fn device<T: Element>(&mut self, gpu: &Gpu, b: &mut CudaSlice<T>, n: usize) -> Result<(), DynErr>;
    fn host(&mut self, v: &mut Vec<u64>) -> Result<(), DynErr>;
}

struct Store<'a, W>(&'a mut W);
impl<W: Write> Visitor for Store<'_, W> {
    fn device<T: Element>(&mut self, gpu: &Gpu, b: &mut CudaSlice<T>, n: usize) -> Result<(), DynErr> {
        Ok(write_array(self.0, &gpu.stream.clone_dtoh(&b.slice(..n))?)?)
    }
    fn host(&mut self, v: &mut Vec<u64>) -> Result<(), DynErr> { Ok(write_array(self.0, v)?) }
}

struct Restore<'a, R>(&'a mut R);
impl<R: Read> Visitor for Restore<'_, R> {
    fn device<T: Element>(&mut self, gpu: &Gpu, b: &mut CudaSlice<T>, n: usize) -> Result<(), DynErr> {
        Ok(gpu.stream.memcpy_htod(&read_array::<T>(self.0, Some(n))?, &mut b.slice_mut(..n))?)
    }
    fn host(&mut self, v: &mut Vec<u64>) -> Result<(), DynErr> { *v = read_array(self.0, Some(v.len()))?; Ok(()) }
}

/// One array at a time is in host memory.
fn visit(gpu: &Gpu, solver: &mut Solver, v: &mut impl Visitor) -> Result<(), DynErr> {
    let n = solver.n_fluid as usize;
    let c = solver.carried()?;
    for b in c.fluid { v.device(gpu, b, n)?; }
    v.device(gpu, c.removed, n)?;
    v.device(gpu, c.max_u2, 1)?;
    v.device(gpu, c.non_finite, 1)?;
    v.device(gpu, c.first_over, 2)?;
    let mut last = vec![c.last_umax.to_bits()];
    v.host(&mut last)?;
    *c.last_umax = f64::from_bits(last[0]);
    if let Some(pool) = c.pool {
        let [ids, cnt, led] = pool.carried_u64();
        for b in [ids, cnt, led] { let n = b.len(); v.device(gpu, b, n)?; }
        let k = pool.free_stack.len();
        v.device(gpu, &mut pool.free_stack, k)?;
        let mut s = pool.schedules();
        v.host(&mut s)?;
        pool.set_schedules(&s);
        // The counters above are in place, so the number of rows is the right one in both directions.
        let mut rows: Vec<u64> = pool.excluded_rows(gpu)?.iter().flatten().map(|v| v.to_bits()).collect();
        v.host(&mut rows)?;
        pool.set_excluded_rows(gpu, &rows.iter().map(|b| f64::from_bits(*b)).collect::<Vec<_>>())?;
    }
    Ok(())
}

/// Hash of the state a next step would start from: equal hashes mean the same state bit for bit.
pub fn state_hash(gpu: &Gpu, solver: &mut Solver) -> Result<String, DynErr> {
    let mut w = Summed { w: io::sink(), sum: Fnv::default(), bytes: 0 };
    visit(gpu, solver, &mut Store(&mut w))?;
    Ok(w.sum.hex())
}

/// Writes the states of one run: `<stem>.state_<step>.bin` beside its record, the last [`KEEP`] of them.
pub struct Saver {
    dir: PathBuf,
    stem: String,
    every_s: f64,
    /// Files of this run, the next to be deleted first.
    kept: Vec<PathBuf>,
    written: u64,
    bytes: u64,
    seconds: Vec<f64>,
    errors: Vec<String>,
}

impl Saver {
    /// `record`: path of the run record. Refuses when states of another run lie there, so that a run started again by mistake
    /// deletes none; `resumed` is the state this run goes on from.
    pub fn new(record: &Path, every_s: f64, resumed: Option<&Path>) -> Result<Self, DynErr> {
        if !(every_s.is_finite() && every_s > 0.0) { return Err(format!("--save-every takes a simulated time above 0 s (got {every_s})").into()); }
        let stem = record.file_stem().and_then(|s| s.to_str()).ok_or("--out needs a file name")?.to_string();
        let dir = match record.parent() { Some(p) if p != Path::new("") => p.to_path_buf(), _ => PathBuf::from(".") };
        std::fs::create_dir_all(&dir)?;
        let mut s = Saver { dir, stem, every_s, kept: Vec::new(), written: 0, bytes: 0, seconds: Vec::new(), errors: Vec::new() };
        let mut found: Vec<(u64, PathBuf)> = Vec::new();
        for e in std::fs::read_dir(&s.dir)? {
            let p = e?.path();
            if let Some(step) = p.file_name().and_then(|n| n.to_str()).and_then(|n| s.step_of(n)) { found.push((step, p)); }
        }
        found.sort();
        s.kept = found.into_iter().map(|f| f.1).collect();
        if !s.kept.is_empty() {
            let from = resumed.and_then(|p| p.canonicalize().ok());
            let Some(k) = s.kept.iter().position(|p| from.is_some() && p.canonicalize().ok() == from) else {
                return Err(format!("{} already holds saved states of a run {}; go on from one with --resume, move them, or choose another --out", s.dir.display(), s.stem).into());
            };
            // A newer file than the one resumed from is of no use (damaged, or left behind on purpose): it goes first.
            let from = s.kept.remove(k);
            s.kept.push(from);
        }
        Ok(s)
    }

    fn step_of(&self, name: &str) -> Option<u64> {
        let d = name.strip_prefix(&self.stem)?.strip_prefix(".state_")?.strip_suffix(".bin")?;
        d.bytes().all(|b| b.is_ascii_digit()).then(|| d.parse().ok())?
    }

    /// Whether to save after step `k` of `steps`: at the interval, and before the last step. That one reads and returns more than
    /// others do, so a run that goes on to a later end must do it again as an ordinary step.
    pub fn due(&self, k: u64, steps: u64, dt: f64) -> bool {
        k < steps && (k + 1 == steps || k % self.every_steps(dt) == 0)
    }
    fn every_steps(&self, dt: f64) -> u64 { ((self.every_s / dt - 1e-6).ceil() as u64).max(1) }

    /// Save; a failure is reported and kept for the record, and the run goes on.
    #[allow(clippy::too_many_arguments)]
    pub fn save(&mut self, gpu: &Gpu, case: &SceneCase, solver: &mut Solver, host: &[Vec<f64>], resumes: &[Value], cell_order: &[crate::cell_order::Part]) {
        let t = std::time::Instant::now();
        match self.write(gpu, case, solver, host, resumes, cell_order) {
            Ok(b) => { self.written += 1; self.bytes = b; self.seconds.push(t.elapsed().as_secs_f64()); }
            Err(e) => {
                eprintln!("warning: state not saved at step {}: {e}", solver.steps_done);
                self.errors.push(format!("step {}: {e}", solver.steps_done));
            }
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn write(&mut self, gpu: &Gpu, case: &SceneCase, solver: &mut Solver, host: &[Vec<f64>], resumes: &[Value], cell_order: &[crate::cell_order::Part]) -> Result<u64, DynErr> {
        let header = Header {
            case: without_end(case)?, case_fnv1a64: case_hash(case)?, saved_by: whoami(gpu), step: solver.steps_done, time_s: solver.time_s,
            steps: solver.d.steps, end_time_bits: case.wcsph.end_time_s.to_bits(), dt_bits: solver.d.dt_s.to_bits(),
            host_arrays: host.len(), resumes: resumes.to_vec(), cell_order: cell_order.to_vec(),
        };
        let path = self.dir.join(format!("{}.state_{:010}.bin", self.stem, solver.steps_done));
        let tmp = path.with_extension("bin.tmp");
        let bytes = write_file(&tmp, &header, host, |w| visit(gpu, solver, &mut Store(w)))
            .inspect_err(|_| { let _ = std::fs::remove_file(&tmp); })?;
        std::fs::rename(&tmp, &path)?;
        File::open(&self.dir)?.sync_all()?; // the new name is on disk before an older file goes
        self.kept.retain(|p| p.file_name() != path.file_name());
        self.kept.push(path);
        while self.kept.len() > KEEP { std::fs::remove_file(self.kept.remove(0))?; }
        Ok(bytes)
    }

    /// Record block `saved_states`.
    pub fn report(&self, dt: f64, particles: u64) -> Value {
        let n = self.seconds.len().max(1) as f64;
        json!({"every_s": self.every_s, "every_steps": self.every_steps(dt), "written": self.written, "errors": self.errors,
            "kept": self.kept.iter().filter_map(|p| p.file_name()?.to_str()).collect::<Vec<_>>(),
            "bytes_per_file": self.bytes, "liquid_slots": particles, "seconds_per_save_mean": self.seconds.iter().sum::<f64>() / n,
            "seconds_per_save_max": self.seconds.iter().copied().fold(0.0, f64::max),
            "note": "also saved before the last step; counts and times are those since the last start"})
    }
}

/// Write a state to `path` and wait until it is on disk; returns its size.
fn write_file(path: &Path, header: &Header, host: &[Vec<f64>], arrays: impl FnOnce(&mut Summed<BufWriter<File>>) -> Result<(), DynErr>) -> Result<u64, DynErr> {
    let mut w = Summed { w: BufWriter::with_capacity(1 << 20, File::create(path)?), sum: Fnv::default(), bytes: 0 };
    let text = serde_json::to_vec(header)?;
    w.write_all(MAGIC)?;
    w.write_all(&FORMAT.to_le_bytes())?;
    w.write_all(&(text.len() as u64).to_le_bytes())?;
    w.write_all(&text)?;
    for a in host { write_array(&mut w, a)?; }
    arrays(&mut w)?;
    let sum = w.sum.0;
    w.write_all(&sum.to_le_bytes())?;
    w.flush()?;
    w.w.get_ref().sync_all()?;
    Ok(w.bytes)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::case::CaseFile;

    fn case() -> SceneCase {
        let CaseFile::Scene(c) = CaseFile::parse(include_str!("../../../cases/splash_collector/splash_collector.json")).unwrap() else { panic!("scene") };
        c
    }
    fn dir(name: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("ps_saved_state_{}_{name}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        d
    }
    fn header(c: &SceneCase, revision: &str) -> Header {
        Header { case: without_end(c).unwrap(), case_fnv1a64: case_hash(c).unwrap(), saved_by: json!({"code_revision": revision}), step: 10, time_s: 1e-4,
            steps: 100, end_time_bits: c.wcsph.end_time_s.to_bits(), dt_bits: (c.wcsph.end_time_s / 100.0).to_bits(), host_arrays: 2, resumes: vec![], cell_order: vec![] }
    }
    fn text<T>(r: Result<T, DynErr>) -> String { r.err().expect("must be refused").to_string() }

    /// M1-115: half floats in the wall map change the walls by their rounding, so the setting is part of the case, in both directions.
    #[test]
    fn a_state_goes_on_only_with_the_storage_of_the_wall_map_it_was_made_with() {
        let (mut off, mut on) = (case(), case());
        (off.wcsph.exact_wall_map, on.wcsph.exact_wall_map, on.wcsph.wall_map_half) = (true, true, true);
        for (saved, other) in [(&off, &on), (&on, &off)] {
            let h: Header = serde_json::from_slice(&serde_json::to_vec(&header(saved, "r")).unwrap()).unwrap();
            assert_eq!(h.case["wcsph"].get("wall_map_half").is_some(), saved.wcsph.wall_map_half, "the state names the option, and only when it is on");
            let s = SavedState { path: "s.bin".into(), header: h, host: vec![], arrays_at: 0 };
            s.check(saved, true).unwrap();
            let e = text(s.check(other, true));
            assert!(e.contains("another case") && e.ends_with("different: wcsph.wall_map_half"), "{e}");
        }
    }

    /// M1-115: the shift in single precision changes every shift by its rounding, so the setting is part of the case, in both directions.
    #[test]
    fn a_state_goes_on_only_with_the_precision_of_the_shift_it_was_made_with() {
        let (mut off, mut on) = (case(), case());
        for c in [&mut off, &mut on] { (c.wcsph.particle_shifting, c.wcsph.precision) = (2.0, crate::wcsph::Precision::F32); }
        on.wcsph.shift_single_precision = true;
        for (saved, other) in [(&off, &on), (&on, &off)] {
            let h: Header = serde_json::from_slice(&serde_json::to_vec(&header(saved, "r")).unwrap()).unwrap();
            assert_eq!(h.case["wcsph"].get("shift_single_precision").is_some(), saved.wcsph.shift_single_precision, "the state names the option, and only when it is on");
            let s = SavedState { path: "s.bin".into(), header: h, host: vec![], arrays_at: 0 };
            s.check(saved, true).unwrap();
            let e = text(s.check(other, true));
            assert!(e.contains("another case") && e.ends_with("different: wcsph.shift_single_precision"), "{e}");
        }
    }

    /// M1-118: `wall_map_corner_convex_only` and `riemann_dissipation_min_beta` change physics, so both are part of the case hash in both directions.
    #[test]
    fn a_state_goes_on_only_with_the_tank_h40_cure_settings_it_was_made_with() {
        let base = || {
            let mut c = case();
            c.wcsph.exact_wall_map = true;
            c.wcsph.wall_map_corner_exact_normal = true;
            c.wcsph.riemann_dissipation_limiter = true;
            c
        };
        let off = base();
        let mut convex = base();
        convex.wcsph.wall_map_corner_convex_only = true;
        let mut floor = base();
        floor.wcsph.riemann_dissipation_min_beta = 0.05;

        for (other, field) in [(&convex, "wall_map_corner_convex_only"), (&floor, "riemann_dissipation_min_beta")] {
            assert_ne!(case_hash(&off).unwrap(), case_hash(other).unwrap(), "{field} must change case_hash");
            for (saved, resumed) in [(&off, other), (other, &off)] {
                let h: Header = serde_json::from_slice(&serde_json::to_vec(&header(saved, "r")).unwrap()).unwrap();
                assert_eq!(h.case["wcsph"].get(field).is_some(), std::ptr::eq(saved, other), "{field} present iff non-default");
                let s = SavedState { path: "s.bin".into(), header: h, host: vec![], arrays_at: 0 };
                s.check(saved, true).unwrap();
                let e = text(s.check(resumed, true));
                assert!(e.contains("another case") && e.ends_with(&format!("different: wcsph.{field}")), "{e}");
            }
        }

        // Bidirectional case-hash coverage for riemann_dissipation_gravity_cut
        // and riemann_dissipation_froude_scale
        for (field, set) in [
            ("riemann_dissipation_gravity_cut", (|c: &mut SceneCase| c.wcsph.riemann_dissipation_gravity_cut = 0.018) as fn(&mut SceneCase)),
            ("riemann_dissipation_froude_scale", (|c: &mut SceneCase| c.wcsph.riemann_dissipation_froude_scale = 40.0) as fn(&mut SceneCase)),
        ] {
            let mut gated = floor.clone();
            set(&mut gated);
            assert_ne!(case_hash(&floor).unwrap(), case_hash(&gated).unwrap(), "{field} must change case_hash");
            for (saved, resumed) in [(&floor, &gated), (&gated, &floor)] {
                let h: Header = serde_json::from_slice(&serde_json::to_vec(&header(saved, "r")).unwrap()).unwrap();
                assert_eq!(
                    h.case["wcsph"].get(field).is_some(),
                    std::ptr::eq(saved, &gated),
                    "{field} present iff non-default"
                );
                let s = SavedState { path: "s.bin".into(), header: h, host: vec![], arrays_at: 0 };
                s.check(saved, true).unwrap();
                let e = text(s.check(resumed, true));
                assert!(e.contains("another case") && e.ends_with(&format!("different: wcsph.{field}")), "{e}");
            }
        }
    }

    /// M1-123 Stage 1: archived saved-state headers that contain retired `WcsphParams` keys at their
    /// retired default-off values resume cleanly, while any non-default retired value or active physics
    /// difference is still refused.
    #[test]
    fn older_state_with_retired_default_off_keys_resumes_and_non_default_is_refused() {
        let c = case();
        let mut h = header(&c, "r");
        let w = h.case["wcsph"].as_object_mut().unwrap();
        // The 5 keys previously serialized unconditionally (as in base_2mm_3s.bin) plus other retired defaults.
        w.insert("no_shift_at_walls".into(), json!(false));
        w.insert("wall_no_penetration".into(), json!(false));
        w.insert("wall_density_prescribed_velocity".into(), json!(false));
        w.insert("no_suction_below_kernel_sum".into(), json!(0.0));
        w.insert("wall_density_ghost_within_spacings".into(), json!(0.0));
        w.insert("density_follows_shift".into(), json!("none"));
        w.insert("scheme_profile".into(), Value::Null);
        w.insert("wall_barrier_exponent".into(), json!(2));
        h.case_fnv1a64 = fnv1a64(h.case.to_string().as_bytes());
        assert_ne!(h.case_fnv1a64, case_hash(&c).unwrap());
        let s = SavedState { path: "legacy.bin".into(), header: h.clone(), host: vec![], arrays_at: 0 };
        s.check(&c, true).unwrap();
        // Also works with --allow-other-cfl when only cfl differs.
        let mut c_cfl = c.clone();
        c_cfl.wcsph.cfl = 0.41;
        assert!(s.check(&c_cfl, true).is_err());
        s.check_with_options(&c_cfl, true, true).unwrap();
        // Still refuses any genuinely different active physics parameter.
        let mut c_f32 = c.clone();
        c_f32.wcsph.precision = crate::wcsph::Precision::F32;
        let e_active = text(s.check(&c_f32, true));
        assert!(e_active.contains("another case") && e_active.ends_with("different: wcsph.precision"), "{e_active}");
        // Still refuses any retired key that was non-default in the saved state.
        for (k, bad_val) in [
            ("wall_no_penetration", json!(true)),
            ("no_suction_below_kernel_sum", json!(0.7)),
            ("density_follows_shift", json!("first_term")),
            ("wall_barrier_exponent", json!(3)),
        ] {
            let mut h_bad = h.clone();
            h_bad.case["wcsph"].as_object_mut().unwrap().insert(k.into(), bad_val);
            h_bad.case_fnv1a64 = fnv1a64(h_bad.case.to_string().as_bytes());
            let s_bad = SavedState { path: "legacy_bad.bin".into(), header: h_bad, host: vec![], arrays_at: 0 };
            let e = text(s_bad.check(&c, true));
            assert!(e.contains("another case") && e.ends_with(&format!("different: wcsph.{k}")), "{k}: {e}");
        }
    }

    /// M1-115 Tier-1 Step 2: `listless_float4` changes rounding by ~1e-6, so it is part of the case hash in both directions.
    #[test]
    fn a_state_goes_on_only_with_the_listless_float4_setting_it_was_made_with() {
        let (mut off, mut on) = (case(), case());
        for c in [&mut off, &mut on] {
            c.wcsph.exact_wall_map = true;
            c.wcsph.wall_map_reach_test = true;
            c.wcsph.particle_shifting = 2.0;
            c.wcsph.precision = crate::wcsph::Precision::F32;
            c.wcsph.shift_single_precision = true;
        }
        on.wcsph.listless_float4 = true;
        for (saved, other) in [(&off, &on), (&on, &off)] {
            let h: Header = serde_json::from_slice(&serde_json::to_vec(&header(saved, "r")).unwrap()).unwrap();
            assert_eq!(h.case["wcsph"].get("listless_float4").is_some(), saved.wcsph.listless_float4, "the state names the option, and only when it is on");
            let s = SavedState { path: "s.bin".into(), header: h, host: vec![], arrays_at: 0 };
            s.check(saved, true).unwrap();
            let e = text(s.check(other, true));
            assert!(e.contains("another case") && e.ends_with("different: wcsph.listless_float4"), "{e}");
        }
    }

    #[test]
    fn rows_come_back_bit_for_bit_and_damage_is_refused() {
        let d = dir("damage");
        let p = d.join("a.state_0000000010.bin");
        let rows = vec![vec![0.1 + 0.2, f64::INFINITY, -0.0, 5e-324], vec![]];
        write_file(&p, &header(&case(), "r"), &rows, |w| Ok(write_array(w, &[7u32; 100_000])?)).unwrap();
        let s = SavedState::open(&p).unwrap();
        assert_eq!(s.host.iter().flatten().map(|v| v.to_bits()).collect::<Vec<_>>(), rows.iter().flatten().map(|v| v.to_bits()).collect::<Vec<_>>());
        let good = std::fs::read(&p).unwrap();
        let refuse = |b: &[u8]| { std::fs::write(&p, b).unwrap(); text(SavedState::open(&p)) };
        for at in [25, good.len() / 2, good.len() - 1] {
            let mut b = good.clone();
            b[at] ^= 4;
            let e = refuse(&b);
            assert!(e.contains("damaged") && e.contains("checksum"), "byte {at}: {e}");
        }
        assert!(refuse(&good[..good.len() - 1000]).contains("damaged"));
        assert!(refuse(&good[..10]).contains("damaged"));
        let mut other = good.clone();
        other[8] = 9;
        assert!(refuse(&other).contains("format 9"));
        assert!(refuse(&[b'{'; 200]).contains("not a saved state"));
        std::fs::remove_dir_all(d).unwrap();
    }

    /// M1-118: the viscosity form at the wall map is part of the case, in both directions; the state names it.
    #[test]
    fn a_state_goes_on_only_with_the_viscosity_form_it_was_made_with() {
        use crate::wcsph::ViscosityForm::{MonaghanCentral, Morris};
        let with = |form| { let mut c = case(); (c.wcsph.exact_wall_map, c.wcsph.viscous_cfl, c.wcsph.viscosity_form) = (true, 0.05, form); crate::wcsph::validate_run_controls(&c.wcsph).unwrap(); c };
        for (saved, other, name) in [(with(Morris), with(MonaghanCentral), "morris"), (with(MonaghanCentral), with(Morris), "monaghan_central")] {
            let s = SavedState { path: "s.bin".into(), header: header(&saved, "r"), host: vec![], arrays_at: 0 };
            assert_eq!(s.header.case["wcsph"]["viscosity_form"], name);
            s.check(&saved, true).unwrap();
            let e = text(s.check(&other, true));
            assert!(e.contains("another case") && e.ends_with("different: wcsph.viscosity_form"), "{e}");
        }
    }

    #[test]
    fn another_case_precision_revision_or_an_earlier_end_is_refused() {
        let c = case();
        let state = |rev: &str| SavedState { path: "s.bin".into(), header: header(&c, rev), host: vec![], arrays_at: 0 };
        let s = state(CODE_REVISION);
        s.check(&c, true).unwrap();
        let refuse = |f: &dyn Fn(&mut SceneCase)| { let mut c = c.clone(); f(&mut c); text(s.check(&c, true)) };
        let e = refuse(&|c| c.bodies[0].omega_rad_s = Some(100.0));
        assert!(e.contains("another case") && e.ends_with("different: bodies.0.omega_rad_s"), "{e}");
        assert!(refuse(&|c| c.wcsph.precision = crate::wcsph::Precision::F32).ends_with("different: wcsph.precision"));
        assert!(refuse(&|c| c.wcsph.end_time_s *= 0.5).contains("only a later end"));
        // A later end is allowed and keeps the step size.
        let mut longer = c.clone();
        longer.wcsph.end_time_s *= 1.5;
        s.check(&longer, true).unwrap();
        assert_eq!((s.steps_to(c.wcsph.end_time_s), s.steps_to(longer.wcsph.end_time_s), s.steps_to(1.501 * c.wcsph.end_time_s)), (100, 150, 151));
        let e = text(state("0123abc").check(&c, false));
        assert!(e.contains("0123abc") && e.contains("--allow-other-revision"), "{e}");
        state("0123abc").check(&c, true).unwrap();
        assert!(same_revision("a", "a") && !same_revision("a", "b") && !same_revision("a-dirty", "a-dirty") && !same_revision("unknown", "unknown"));
    }

    /// M1-115: the interval of the cell order is not part of the case, in both directions, and a state without it reads as before.
    #[test]
    fn a_run_may_go_on_with_another_cell_order() {
        let (off, mut on) = (case(), case());
        on.wcsph.reorder_every = 1000;
        assert_eq!(case_hash(&off).unwrap(), case_hash(&on).unwrap());
        for (saved, resumed) in [(&off, &on), (&on, &off)] {
            SavedState { path: "s.bin".into(), header: header(saved, "r"), host: vec![], arrays_at: 0 }.check(resumed, true).unwrap();
        }
        let old = serde_json::to_value(header(&off, "r")).unwrap();
        assert!(old.get("cell_order").is_none() && old["case"]["wcsph"].get("reorder_every").is_none(), "off: the header is as before");
        let mut h: Header = serde_json::from_value(old).unwrap();
        crate::cell_order::note_part(&mut h.cell_order, 440_000, 1000);
        let back: Header = serde_json::from_slice(&serde_json::to_vec(&h).unwrap()).unwrap();
        assert_eq!(back.cell_order, [crate::cell_order::Part { from_step: 440_000, every: 1000 }]);
    }

    /// M1-115 Lever 2A: `shift_interval_steps` default 1 is omitted from serialized JSON (keeping
    /// every existing `case_hash` bit-identical), while `> 1` changes `case_hash` in both directions.
    #[test]
    fn a_state_goes_on_only_with_the_shift_interval_steps_it_was_made_with() {
        let mut base = case();
        base.wcsph.particle_shifting = 2.0;
        assert_eq!(base.wcsph.shift_interval_steps, 1);
        let h_default: Header = serde_json::from_slice(&serde_json::to_vec(&header(&base, "r")).unwrap()).unwrap();
        assert!(h_default.case["wcsph"].get("shift_interval_steps").is_none(), "default 1 must be omitted from JSON");

        let mut m3 = base.clone();
        m3.wcsph.shift_interval_steps = 3;
        assert_ne!(case_hash(&base).unwrap(), case_hash(&m3).unwrap(), "shift_interval_steps=3 must change case_hash");
        for (saved, other) in [(&base, &m3), (&m3, &base)] {
            let h: Header = serde_json::from_slice(&serde_json::to_vec(&header(saved, "r")).unwrap()).unwrap();
            assert_eq!(h.case["wcsph"].get("shift_interval_steps").is_some(), saved.wcsph.shift_interval_steps != 1);
            let s = SavedState { path: "s.bin".into(), header: h, host: vec![], arrays_at: 0 };
            s.check(saved, true).unwrap();
            let e = text(s.check(other, true));
            assert!(e.contains("another case") && e.ends_with("different: wcsph.shift_interval_steps"), "{e}");
        }
    }

    /// M1-115 Lever 2D: `--allow-other-cfl` is opt-in (default `false`); when `true`, accepts a
    /// changed `wcsph.cfl` alone and still refuses if any other field also differs.
    #[test]
    fn allow_other_cfl_accepts_only_cfl_change_and_default_refuses() {
        let base = case();
        let mut c_034 = base.clone();
        c_034.wcsph.cfl = 0.34;
        let s = SavedState { path: "s.bin".into(), header: header(&base, "r"), host: vec![], arrays_at: 0 };
        // Default (allow_other_cfl = false) refuses changed cfl.
        let e = text(s.check(&c_034, true));
        assert!(e.contains("another case") && e.ends_with("different: wcsph.cfl"), "{e}");
        assert!(s.check_with_options(&c_034, true, false).is_err());
        // Opt-in allow_other_cfl = true accepts when ONLY wcsph.cfl differs.
        s.check_with_options(&c_034, true, true).unwrap();
        // Still refuses if any other field also differs.
        let mut c_both = c_034.clone();
        c_both.wcsph.precision = crate::wcsph::Precision::F32;
        let e2 = text(s.check_with_options(&c_both, true, true));
        assert!(e2.contains("another case") && e2.contains("wcsph.precision"), "{e2}");
    }

    /// M1-115 CUDA floor sprint Lane 1: `wall_map_fast_f32` default `false` is omitted from serialized JSON
    /// (preserving all existing `case_hash` values), while `true` changes `case_hash` in both directions.
    #[test]
    fn a_state_goes_on_only_with_the_wall_map_fast_f32_setting_it_was_made_with() {
        let mut base = case();
        base.wcsph.exact_wall_map = true;
        base.wcsph.wall_map_reach_test = true;
        base.wcsph.shift_single_precision = true;
        base.wcsph.precision = crate::wcsph::Precision::F32;
        base.wcsph.listless_float4 = true;
        assert!(!base.wcsph.wall_map_fast_f32);
        let h_default: Header = serde_json::from_slice(&serde_json::to_vec(&header(&base, "r")).unwrap()).unwrap();
        assert!(h_default.case["wcsph"].get("wall_map_fast_f32").is_none(), "default false must be omitted from JSON");

        let mut fast = base.clone();
        fast.wcsph.wall_map_fast_f32 = true;
        assert_ne!(case_hash(&base).unwrap(), case_hash(&fast).unwrap(), "wall_map_fast_f32=true must change case_hash");
        for (saved, other) in [(&base, &fast), (&fast, &base)] {
            let h: Header = serde_json::from_slice(&serde_json::to_vec(&header(saved, "r")).unwrap()).unwrap();
            assert_eq!(h.case["wcsph"].get("wall_map_fast_f32").is_some(), saved.wcsph.wall_map_fast_f32);
            let s = SavedState { path: "s.bin".into(), header: h, host: vec![], arrays_at: 0 };
            s.check(saved, true).unwrap();
            let e = text(s.check(other, true));
            assert!(e.contains("another case") && e.ends_with("different: wcsph.wall_map_fast_f32"), "{e}");
        }
    }

    /// M1-115 CUDA floor sprint Lane 2: `listless_slim_f32` default `false` is omitted from serialized JSON
    /// (preserving all existing `case_hash` values), while `true` changes `case_hash` in both directions.
    #[test]
    fn a_state_goes_on_only_with_the_listless_slim_f32_setting_it_was_made_with() {
        let mut base = case();
        base.wcsph.exact_wall_map = true;
        base.wcsph.wall_map_reach_test = true;
        base.wcsph.shift_single_precision = true;
        base.wcsph.precision = crate::wcsph::Precision::F32;
        base.wcsph.listless_float4 = true;
        assert!(!base.wcsph.listless_slim_f32);
        let h_default: Header = serde_json::from_slice(&serde_json::to_vec(&header(&base, "r")).unwrap()).unwrap();
        assert!(h_default.case["wcsph"].get("listless_slim_f32").is_none(), "default false must be omitted from JSON");

        let mut slim = base.clone();
        slim.wcsph.listless_slim_f32 = true;
        assert_ne!(case_hash(&base).unwrap(), case_hash(&slim).unwrap(), "listless_slim_f32=true must change case_hash");
        for (saved, other) in [(&base, &slim), (&slim, &base)] {
            let h: Header = serde_json::from_slice(&serde_json::to_vec(&header(saved, "r")).unwrap()).unwrap();
            assert_eq!(h.case["wcsph"].get("listless_slim_f32").is_some(), saved.wcsph.listless_slim_f32);
            let s = SavedState { path: "s.bin".into(), header: h, host: vec![], arrays_at: 0 };
            s.check(saved, true).unwrap();
            let e = text(s.check(other, true));
            assert!(e.contains("another case") && e.ends_with("different: wcsph.listless_slim_f32"), "{e}");
        }
    }

    /// M1-116 Phase 1: `wall_map_sparse` default `false` is omitted from serialized JSON
    /// (preserving all existing `case_hash` values), while `true` changes `case_hash` in both directions.
    #[test]
    fn a_state_goes_on_only_with_the_wall_map_sparse_setting_it_was_made_with() {
        let mut base = case();
        base.wcsph.exact_wall_map = true;
        assert!(!base.wcsph.wall_map_sparse);
        let h_default: Header = serde_json::from_slice(&serde_json::to_vec(&header(&base, "r")).unwrap()).unwrap();
        assert!(h_default.case["wcsph"].get("wall_map_sparse").is_none(), "default false must be omitted from JSON");

        let mut sparse = base.clone();
        sparse.wcsph.wall_map_sparse = true;
        assert_ne!(case_hash(&base).unwrap(), case_hash(&sparse).unwrap(), "wall_map_sparse=true must change case_hash");
        for (saved, other) in [(&base, &sparse), (&sparse, &base)] {
            let h: Header = serde_json::from_slice(&serde_json::to_vec(&header(saved, "r")).unwrap()).unwrap();
            assert_eq!(h.case["wcsph"].get("wall_map_sparse").is_some(), saved.wcsph.wall_map_sparse);
            let s = SavedState { path: "s.bin".into(), header: h, host: vec![], arrays_at: 0 };
            s.check(saved, true).unwrap();
            let e = text(s.check(other, true));
            assert!(e.contains("another case") && e.ends_with("different: wcsph.wall_map_sparse"), "{e}");
        }
    }

    #[test]
    fn states_of_another_run_are_not_touched() {
        let d = dir("names");
        let rec = d.join("run.json");
        assert!(Saver::new(&rec, 0.0, None).is_err());
        let mut s = Saver::new(&rec, 1.0, None).unwrap();
        assert!(s.due(10, 100, 0.1) && !s.due(11, 100, 0.1) && s.due(99, 100, 0.1) && !s.due(100, 100, 0.1));
        for n in ["run.state_0000000010.bin", "run.state_0000000020.bin", "run2.state_0000000010.bin", "run.state_x.bin"] { std::fs::write(d.join(n), "x").unwrap(); }
        assert!(text(Saver::new(&rec, 1.0, None)).contains("already holds saved states"));
        assert!(Saver::new(&rec, 1.0, Some(&d.join("run2.state_0000000010.bin"))).is_err());
        // Resumed from the older file: the newer one is the first to go.
        s = Saver::new(&rec, 1.0, Some(&d.join("run.state_0000000010.bin"))).unwrap();
        assert_eq!(s.kept, ["run.state_0000000020.bin", "run.state_0000000010.bin"].map(|n| d.join(n)));
        std::fs::remove_dir_all(d).unwrap();
    }
}

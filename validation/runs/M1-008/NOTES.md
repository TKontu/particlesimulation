# M1-008: fresh-checkout reproduction of the fill comparison (run notes)

LLM-built (R25/A7 executor): the run, the comparison and this text. No expert has reviewed them.

## Declared before the runs

- **Revision under test:** 2ebf53a, cloned from the public GitHub URL into a new directory. No file copied in, no code edit.
- **Case:** `cases/gear_sump/gear_sump_collector.json` with its defaults (f64, guard interval 1, stored neighbour list),
  through the `--fill-pair 0.019 0.027` command in `cases/gear_sump/README.md`.
- **Primary reference:** `validation/runs/M1-007/full/collector_fill{19,27}_f64_n1.json` and their CSVs (revision 2f27072). This is the
  newest committed full-length pair of this case at default settings. M1-011 has a newer 19 mm record (25cc134, also 242 captured) but
  no 27 mm record; the M1-014 records of this case stop at 0.12 s.
- **Second reference:** `validation/runs/M1-004/fill_pair/` (revision 81788d7), the original comparison.
- **Fields, compared exactly:** case digest, particle count (total and fluid), steps, revolutions in the window, captured count and
  mass, remaining count, count and mass balance errors, the run's pass flag, the 27 − 19 mm difference in particles, and the
  capture CSV byte for byte.
- **Reported, not compared:** device, elapsed time, peak device memory. The device is shared, so the time is not a benchmark.
- **Mass balance:** initial = remaining + captured, exactly in particles and within the case's 1e-12 kg.
- A difference is reported as it is. Nothing is tuned and no run is repeated to remove one.

## Result

**The comparison reproduces exactly from a fresh public clone.** Every declared field and both capture CSVs are identical to the M1-007
and M1-004 references (`comparison.json`). The later merges did not change this case at its default settings.

| | 19 mm | 27 mm | basis |
| --- | --- | --- | --- |
| particles (fluid + wall) | 99 318 (29 000 + 70 318) | 108 566 (38 248 + 70 318) | run record |
| captured particles | 242 | 4 486 | end of window, 0.6027 s |
| captured mass | 2.178e-4 kg | 4.0374e-3 kg | count × 9e-7 kg |
| remaining + captured − initial | 0 particles, 0 kg | 0 particles, 0 kg | tolerance 0 particles, 1e-12 kg |
| revolutions | 2.00 | 2.00 | in the capture window, 0.1–0.6027 s |
| elapsed time | 296.5 s | 478.8 s | shared device, not a benchmark |
| peak device memory | 102 825 984 B | 136 314 880 B | 27 mm from a separate run, see below |

Device: NVIDIA RTX A2000 12GB, driver 595.112.07, CUDA 12.8, Rust 1.100.1, revision 2ebf53a (clean).
Endpoint difference, 27 − 19 mm: 4 244 particles (3.8196e-3 kg), the same as both references.
These are counts for one start-up window at 1 mm spacing. They show that the run repeats, not that the capture is converged (decision 0007).

**The 27 mm record understates its peak memory.** `fill_pair/run_record_fill27.json` says 33 554 432 B, as the M1-004 record does. The
figure is measured from the free memory at the start of each fill, and in a pair the second fill starts while the driver still holds
memory from the first. Each fill run alone in its own process to 0.12 s used 102 760 448 B (19 mm) and 136 314 880 B (27 mm); M1-007
measured the same 136 314 880 B for a full 27 mm run. This is an existing defect in the `--fill-pair` record. It is not fixed here because code changes are out of scope.

## Steps followed at 2ebf53a

| step | documented at 2ebf53a? | outcome |
| --- | --- | --- |
| find where to start | no: no top-level README | went to `cases/gear_sump/README.md` |
| install Rust, CUDA toolkit, driver | partly, only in `cases/tank/README.md` | already on the host, so not tested |
| `git clone`, check out 2ebf53a | no | ok |
| `cargo build --release` | yes | ok, 24 s with an empty Cargo cache |
| `run gear_sump.json --init-only` | yes | ok, no GPU used: 29 000 and 38 248 fluid particles |
| `run gear_sump_collector.json --fill-pair 0.019 0.027 …` | yes | ok after changing the GPU number, exit 0 |
| `render.py frames`, `render.py curves` | yes, but not that they need matplotlib | ok, tracked PNGs unchanged |

Deviations: `CUDA_VISIBLE_DEVICES` was changed from 2 to the leased GPU, and `CARGO_HOME` pointed to an empty directory so that no cached crate was used.

## Gaps and fixes

| gap | fix |
| --- | --- |
| no top-level README: no start point, clone step or single run command | `README.md` added |
| prerequisites only in the tank case README; C++ compiler, Rust version, GPU generation and driver not named | listed in `README.md`; the tank README links there |
| the documented commands select GPU 1 or 2; on a machine without that GPU they stop with `CUDA_ERROR_NO_DEVICE` | `README.md` uses the default GPU; note added to the gear-sump README |
| the documented commands write over committed records, which leaves the checkout modified | `README.md` writes to `out/`, now git-ignored; note added to the gear-sump README |
| plotting needs matplotlib, not stated | stated in `README.md` |
| no expected result next to the command | table in `README.md` |

The Rust 1.88 minimum is the highest version declared by a locked dependency (libloading 0.9.1). It was not tested with 1.88.
The GPU generation follows from the build targets (`compute_80`, `sm_86`); only the RTX A2000 was run here.

Found, not fixed (for the planner):
- The peak-memory figure of the second fill in a pair (above).
- The repository has no licence file. `Cargo.toml` says MIT, and `AGENTS.md` refers to `LICENSE.reconcile-loop`, which is not in the repository. Adding a licence is the owner's decision.
- The Couette and hydrostatic case READMEs also name a fixed GPU and write over committed records.

## Residuals

- The host already had Rust, the CUDA toolkit, a compiler and a driver. This does not show that the prerequisites install cleanly on a new machine.
- One host, one GPU model, one toolkit version.

## The new text, exercised

A second fresh clone, of the pushed branch at 15039d8, ran the "Build and check" block of `README.md` as written, with an empty Cargo
cache. The only change was `-b task/m1-008-fresh-checkout` on the clone line. All commands exited 0, `--init-only` gave 29 000 and 38 248
fluid particles, and the checkout stayed clean (`second_clone.log`, without the compile lines). The links between the three READMEs resolve.

The comparison command in `README.md` was not run again on a GPU. It is the command run above with another output directory, without
`--frames` and without the GPU selection. With no GPU visible it was accepted and stopped at device start, as expected.

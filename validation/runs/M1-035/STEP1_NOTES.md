# M1-035 Step 1: First leg to 0.30 s + planner look (`base_3mm`, `base_2mm`, `base_1.5mm`)

LLM-built (R26/A40 executor), not expert-reviewed. Executed Step 1 of [RUNPLAN.md](RUNPLAN.md) with **zero solver code changes** (no edits under `crates/`, `kernels/`, `Cargo.toml`, or `Cargo.lock`; [M1-050/RULES.md](../M1-050/RULES.md) untouched) using the locked [SCHEME.json](SCHEME.json) (the M1-109 8/8 validated `@100, beta = 0.02` `wcsph` block, committed at `601d43c` before any live GPU run). Executed on leased RTX A2000 #2 (GPU 3 paused, never used; strictly 1 simulation per card). Total active GPU time: **`1.377 h`** (`0.207 h` + `1.170 h`, well within the `10.0 h` cap).

> **No flow comparison verdict at `0.30 s`:** `0.30 s` is start-up only (disk ramp ends at `0.10 s`); the steady flow window is `1.0–3.0 s` in Step 2. No comparison against the `177.5 mL/s` measured target is claimed here.

## Planner Look Verdict

1. **`base_3mm` and `base_2mm` PASS every `0.30 s` look check cleanly:**
   - Both ran to `0.30 s` without stopping (`29 334` and `44 000` steps), with the particle ledger closed on every step (`max_abs_residual = 0`, `steps_not_closing = 0`, `ids_unique = true`, `emit_deficit = 0`, `max_escaped = 0`).
   - **`0` excluded runaways** (`0.0 %`) in both runs; peak oil speed stays below the `10.0 m/s` limit (`8.34 m/s` at 3 mm, `9.34 m/s` at 2 mm).
   - **`M1-084/check.py` on `look_base_2mm.json`:** **`BETTER` (exit code 0)** — `0` removed (`0 kg`) vs M1-081's `18`-particle reference (`2 516` collected = `0.01781 kg`, `removed / collected = 0`).
   - **`0` particles inside housing walls** (`max_depth_m = 0.00 mm`) in both runs; at 2 mm, `0` particles inside `collector_tank` and `10` inside `disk` (`0` deeper than one spacing); at 3 mm, `1` inside `collector_tank` and `1` inside `disk` (`0` deeper than one spacing).
   - `verdict.py` returns `VERDICT: cannot be told` on both `look_base_3mm.json` and `look_base_2mm.json` as expected at `0.30 s` (series ends before the `1–3 s` window).
   - 2D spatial particle slices at `t = 0.30 s` ([step1_slices_030s.png](step1_slices_030s.png)) confirm coherent sump bath, oil film on the rotating disk, clean solid boundaries, collector jet reaching the window, and return flow behind `collector_tank` at 2 mm.
   - `RAW/program` and all `*.state_*.bin` checkpoints (`base_3mm.state_0000029333.bin`, `base_2mm.state_0000043999.bin`) are preserved intact in `/work/particlesimulation/.agent-runs/R26/M1-035-out` for Step 2 (`3.0 s`) resume.
2. **`base_1.5mm` is BLOCKED before step 0 by `wall_map.rs` `MAX_MAP_NODES`:**
   - `--init-only` preflight passed (`807 514` fluid particles, `rest_check.ok = true`, `fill_height_m = 0.078`, `0` liquid inside walls).
   - On GPU launch, the solver immediately refused `base_1.5mm` at wall-map construction:
     ```
     error: wcsph.exact_wall_map: one body needs a map of 541 x 371 x 155 = 31110205 nodes, 1.7 GB; the bound is 19173961 nodes, 1.1 GB (dense map; a sparse one is a later step). Use a larger spacing or wall particles
     ```
   - Root cause: `crates/particlesimulation/src/wall_map.rs:26,349-352` hard-codes `MAX_MAP_NODES = (1u64 << 30) / (FIELDS as u64 * 4) = 19_173_961` (`1.074 GB` dense table per body). The `394 x 266 x 104 mm` housing at `dp = 1.5 mm` (`step = 0.75 mm` + `2*h` padding) needs `541 x 371 x 155 = 31_110_205` nodes (`1.742 GB`), which is `1.62x` the current cap yet fits comfortably inside the 12 GB RTX A2000 VRAM alongside `807 514` fluid particles.
   - **Recommended next step for planner:** Authorize a small solver follow-up to raise `MAX_MAP_NODES` (e.g. to `2.5–4 GiB`) or implement sparse wall maps, then run `base_1.5mm` to `0.30 s` before committing 60–100+ device hours to Step 2 (`3.0 s`). Step 2 was NOT started.

seen: [step1_summary.json](step1_summary.json), [step1_results.png](step1_results.png), [step1_slices_030s.png](step1_slices_030s.png), [step1_raw_sha256.txt](step1_raw_sha256.txt), [SCHEME.json](SCHEME.json).

![M1-035 Step 1 0.30 s summary](step1_results.png)

![M1-035 Step 1 2D xy mid-plane oil speed slices at t = 0.30 s](step1_slices_030s.png)

## 1. CPU `--init-only` Preflight (4 / 4 PASS)

| Case | Spacing | Fill height | Fluid particles | Inside bodies | Outside housing | `rest_check.ok` |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `base_3mm` | `3.0 mm` | `0.078 m` | `98 731` | `0` | `0` | **PASS** |
| `base_2mm` | `2.0 mm` | `0.078 m` | `344 068` | `0` | `0` | **PASS** |
| `base_1.5mm` | `1.5 mm` | `0.078 m` | `807 514` | `0` | `0` | **PASS** |
| `housing_2mm` | `2.0 mm` | `0.078 m` | `305 292` | `0` | `0` | **PASS** |

## 2. Step 1 (`0.30 s`) Look Table (`601d43c`, RTX A2000 #2)

| Metric | `base_3mm` | `base_2mm` | `base_1.5mm` |
| --- | ---: | ---: | --- |
| Status | **Completed (`0.30 s`)** | **Completed (`0.30 s`)** | **Refused before step 0** (`MAX_MAP_NODES`) |
| Stopped by solver? | No (`null`) | No (`null`) | Refused at wall-map build (`31.11M > 19.17M` nodes) |
| Steps done / target | `29 334 / 29 334` | `44 000 / 44 000` | `0` |
| Wall time / active GPU | `745.8 s` (`0.2072 h`) | `4 211.3 s` (`1.1698 h`) | `0.0 h` |
| Peak device memory | `418 MiB` (`wall_map`: `333 MB`) | `1 218 MiB` (`wall_map`: `956 MB`) | Housing map alone needs `1.74 GB > 1.07 GB` cap |
| Initial fluid particles | `98 731` | `344 068` | `807 514` (from `--init-only`) |
| Ledger closes every step | **Yes** (`res=0`, `ids_unique`, `deficit=0`, `escaped=0`) | **Yes** (`res=0`, `ids_unique`, `deficit=0`, `escaped=0`) | — |
| Peak oil speed vs `10 m/s` | `8.34 m/s` | `9.34 m/s` | — |
| Excluded runaways | **`0` (`0.0 %`)** | **`0` (`0.0 %`)** | — |
| Inside `collector_tank` / `disk` (`0.30 s`) | `1` / `1` (`0` > 1 dp) | `0` / `10` (`0` > 1 dp) | — |
| Inside housing walls (`0.30 s`) | **`0`** (`0.00 mm`) | **`0`** (`0.00 mm`) | — |
| `wall_map_guard` uses / step | `0.494` (`0.00050 %/step`) | `7.639` (`0.00222 %/step`) | — |
| `wall_map_guard` ever put back | `210` (`0.2127 %`) | `608` (`0.1767 %`) | — |
| `wall_map_guard` by group (h / d / t) | `2 290` / `12 112` / `78` | `2 152` / `329 967` / `4 008` | — |
| `wall_map_guard` impulse (vs bath weight) | `0.00452 N s` (`0.0650 %`) | `0.00455 N s` (`0.0635 %`) | — |
| Oil at window (`0–0.30 s` start-up only) | `1.485 mL` (`55` pts, `0.001314 kg`) | `20.128 mL` (`2 516` pts, `0.017813 kg`) | — |
| Churning torque (`0.15–0.30 s` mean) | `0.1301 N m` (`0.10–0.30 s`: `0.1384`) | `0.1371 N m` (`0.10–0.30 s`: `0.1368`) | — |
| `verdict.py` | `cannot be told` (ends at `0.3 s`) | `cannot be told` (ends at `0.3 s`) | — |
| `M1-084/check.py` (2 mm vs 18 ref) | — | **`BETTER`** (`0` vs `18`, exit `0`) | — |

## 3. Preserved Artifacts & Reproducibility

- **Raw outputs (outside git):** `/work/particlesimulation/.agent-runs/R26/M1-035-out` — contains `program`, `cases/`, `init_*.json`, `base_{3,2}mm.json`, `look_base_{3,2}mm.json`, `look_base_{3,2}mm/frame_*.csv`, `base_3mm.state_000002{4445,9333}.bin`, `base_2mm.state_00000{36670,43999}.bin`, and `run_base_*.log`. All SHA-256 checksums are recorded in [step1_raw_sha256.txt](step1_raw_sha256.txt).
- **Reproducibility:** Running `python3 validation/runs/M1-035/step1_analyse.py /work/particlesimulation/.agent-runs/R26/M1-035-out` twice produces byte-identical `step1_summary.json`, `step1_raw_sha256.txt`, and `step1_results.png`.

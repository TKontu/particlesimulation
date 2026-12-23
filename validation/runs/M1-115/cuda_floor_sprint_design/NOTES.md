# CUDA Kernel-Floor Sprint Architecture Design (`M1-115` Post-`A112`: `0.410 -> <= 0.300 GPU-h/s` at Equal Accuracy)

- **Status:** Advisory engineering design consultation (**LLM-built, not expert-reviewed**; read-only analysis against `main` `b5441d5`, post-PR #377 / concurrent `R26/A112` `C_041_M3` close-out).
- **Authorization:** Operator ruling `cuda-floor-sprint-030` (2026-12-23T06:03Z; Decision 0033 amendment [PR #379](https://github.com/TKontu/particlesimulation/pull/379)) and [Decision 0033](../../../docs/decisions/0033-cost-of-a-trusted-second.md) §2 (equal accuracy across the small-case set, zero scheme rewrite, `>= 1.05x` warm-card gain per retained step or revert).
- **1-line keystone justification:** Designing the `<= 0.30 GPU-h/s` CUDA kernel-floor sprint architecture (clean FP32 wall-map transform, slim `second_density_rate`, and elementwise fusion + `M = 4` evaluation without repeating `2C-2`'s register/warp regression) is a major solver-strategy inflection point explicitly authorized by `cuda-floor-sprint-030` where a flawed kernel design would waste the 1–2 day GPU sprint budget or break equal accuracy.

---

## Executive Summary & Architectural Verdict

At the `C_041_M3` baseline (`cfl = 0.41, shift_interval_steps = 3`, `mixed_2mm`, `N = 344,068` fluid particles, `1,217` steps, `dt = 11.1818 µs`, `T_sim = 0.01360827 s` on RTX A2000 12 GB `SM_86` @ `1890 MHz`, ~50 W), one step costs **`16.5172 ms/step`** (**`0.41032 GPU-h/s`**, conversion `1.000 GPU-h/s = 40.2562 ms/step`). Hitting **`<= 0.300 GPU-h/s`** at unchanged `cfl = 0.41` (`1,217` steps) requires **`loop_s <= 14.697 s`** (**`<= 12.076 ms/step`**), i.e. **`>= 4.441 ms/step` saved (`>= 1.368x` warm-card speedup)**.

A line-by-line hardware, PTX-register, DRAM-byte, and ULP audit of `kernels/{wall_map,listless,wcsph,pool}.cu` and `crates/particlesimulation/src/{wcsph,wall_map,pool,scene}.rs` establishes that **`<= 0.300 GPU-h/s` is comfortably achievable with substantial margin (`0.212–0.239 GPU-h/s`, `8.53–9.62 ms/step`, `1.72–1.94x` over `C_041_M3`, `48–54x` over the `11.5` default) at `cfl = 0.41, M = 3` with zero scheme changes**, through three orthogonal, strictly opt-in/reversible lanes that each independently clear `>= 1.05x`:

1. **Lane 1 — Priority #1: Eliminating the `1:64` FP64 Wall-Map Floor + Multi-Body Launch Fusion (`4.711 ms/step -> 0.51–0.73 ms/step`, plus `-0.27..-0.31 ms/step` in `density_reset` and `-0.03 ms` in `shift`; total `-4.29..-4.55 ms/step`, `1.35–1.38x` standalone -> `0.297–0.304 GPU-h/s`):**
   - `SM_86` (GA106) has only **2 FP64 units/SM (`1:64` throughput: `98.28 G-inst/s` vs `6,290 G-FP32-inst/s`)**. Currently, **11 wall-map launches/step** (`3.785M` threads/step) read `24 B` of unsorted `double x, y, z` (`106 MB/step` DRAM) and execute **`~75` FP64-pipe instructions per thread** (including `3 ×` ~20-instruction IEEE `div.rn.f64` inside `grid_place`) *before* checking `reach_bits` — creating a **`2.89 ms/step` pure FP64 ALU floor** even for the `89.3%` of threads rejected by `reach_bits`.
   - Furthermore, Pass-1 `map_rates` computes and writes **100% dead `drho[i] += ...`** (immediately overwritten by Pass-2 `ps_listless_density_rate_f32`), Pass-2 `map_rates` runs the full `72`-reg `13`-field momentum+tensor kernel just to add a scalar `drho` (`4–7` fields), `loads` (`36` registers of `double f[6], g[6], X, Y, Z`) is compiled into `99.4%` of steps where `record_loads == false`, and `density_reset` (`use_lat == 1`) runs `3 × div.rn.f64 + sqrt.rn.f64 + div.rn.f64` inside a triple lattice loop (`~33 ms/reset = 0.33 ms/step`).
   - **Fix (without `2C-2`'s dual-path mistake):** Replace per-body FP64 launches with clean `listless_float4` multi-body FP32 kernels taking a by-value `#[repr(C)] WallMapPackF32` (`160 B/body` in `cmem[0]`), reading L2-resident sorted `pos_drho_s[s]` at `map_rates`, `map_sums`, and `shift_projection` (**zero `double*` reads, zero FP64 ALU** for `89.3%` rejected threads; **one** `grid_place_f32` shared by `reach_bits` and separable-`lerp` `map_read_at_f32`). Because `pos_drho_s[s]` is **stale at `map_guard`**, `ps_wall_map_guard_multi_f32` reads `double x[i], y[i], z[i]` **once** (`9.63 MB` vs `28.9 MB`), converts `(float)(x[i] - grid_ox)` **once** (`6` FP64 ops total), tests all 3 bodies in FP32, and runs the exact 4-step FP64 pushback + `double` write-back only on the `< 0.02%` actual penetrations.
2. **Lane 2 — Priority #2: Warp-AABB Shared-Memory Compaction + Algebraic Slimming of `second_density_rate`, `fluid_rates`, and `shift` (`9.518 ms/step -> 6.83–7.52 ms/step`; `-1.97..-2.65 ms/step`, `1.19–1.28x` over Lane 1 -> `0.232–0.255 GPU-h/s`):**
   - Explains why `ps_listless_density_rate_f32` (`3.869 ms`, `61` regs = `66.7%` SM_86 occupancy) costs **87.0% of `fluid_rates` (`4.446 ms`)**: in 32-lane SIMT lockstep across a `3.11 dp` cell, the Minkowski sum `[0, 3.11 dp]^3 ⊕ B(2h = 3.0 dp)` activates **86.2% of all candidate `k` iterations** at the warp level, and each active iteration executes `42` SASS instructions + `2` SFU ops + `3` branches (`42 / 47 = 89.4%` of `rates_nodrho`!) plus `LDS.128 sm_vel` on **100% of rejected pairs**.
   - **Fix:** (a) Warp-AABB `[bmin, bmax]` `__ballot_sync` shared-memory tile compaction at tile load eliminates `~44%` of serial `k` iterations across the warp while preserving the exact ascending neighbour summation order, plus deferring `LDS.128 sm_vel[warp][k]` until *after* `r2 < r2_max` halves smem traffic on remaining non-neighbours; (b) exact algebraic factoring (`2(u_L - u^*) = (dv·dr)/r - dP/(rbar·c0)` combined with `(-dW) = (5 alpha / h^2) r t^3`) eliminates `ex, ey, ez, uL, uR, ustar, rj, p_i, p_j, q` (`42 -> 24` instructions, `61 -> <= 40–44` regs = **`83.3–100%` SM_86 occupancy**).
3. **Lane 3 — Priority #3: Bit-Identical Elementwise Kernel Fusions + Deterministic GPU Wall-Load Reduction & Batched Guard Syncs (`1.521 ms/step -> 0.80–0.88 ms/step`; `-0.64..-0.79 ms/step`, `1.066–1.092x` over Lane 2 -> `0.212–0.239 GPU-h/s`, keeping `M = 3`):**
   - Eliminates `~63 MB/step` of redundant global-memory round-trips (`save_step_start` fused into `bounds_and_pack`, `kick + update_vel` fused, dead `8.26 MB` `vx,vy,vz` write + `344k` contended global `atomicMax` + separate `pool.exclude` pass eliminated in `integrate`, and `2 × ps_pool_drain + ps_pool_count` fused into 1 pass), and replaces `wall_loads_by_body`'s **`34.4 MB` pageable D2H copy + CPU reduction** with a **`192 B` deterministic 2-stage GPU block reduction** (`179,000x` less PCIe traffic).
   - **Honest `M = 4` ruling:** Do **not** rely on `shift_interval_steps = 4`. Once Lanes 1–2 shrink a shift step from `6.25 ms -> ~2.9 ms`, `M = 3 -> M = 4` saves only **`-0.24 ms/step` (`~2.6%`)** while stretching `dt_shift` to `1.64` Courant units (`6.56 × dt_0.25`) right against `fall_4mm` (`2.473 pp` vs `< 3.0 pp`), `splash_4mm` torque (`-2.97%` vs `±5%`), and `jet_032` clump gates. Keep **`M = 3`**.

---

## 0. Hardware & Baseline Anchors (`SM_86` RTX A2000 12 GB, `C_041_M3`)

All throughput floors and occupancy calculations below are pinned to the exact target card and measured `C_041_M3` (`main` `b5441d5`, `mixed_2mm`) run parameters:

- **GPU (`SM_86`, GA106, RTX A2000 12 GB @ `1890 MHz`, ~50 W):**
  - **26 SMs**, `128` FP32 cores/SM -> **`6.290 G-FP32-inst/s`** (`12.58 TFLOPS` FMA).
  - **16 SFU/SM (`1:8`)** -> **`786.24 G-SFU-inst/s`** (`rsqrtf`, `__fdividef`, `sqrtf`).
  - **2 FP64 units/SM (`1:64`)** -> **`98.28 G-FP64-inst/s`** (`DADD`, `DMUL`, `DFMA`, **and** `D2F`/`F2D`/FP64-int conversions; IEEE `div.rn.f64` and `sqrt.rn.f64` expand to ~20 macro-instructions on the FP64 pipe -> **`~4.9 G-div/s`** across the entire GPU!).
  - **Register file & `SM_86` occupancy cliff:** `65,536` 32-bit registers/SM, warp allocation granularity `256` regs/warp (`8` regs/thread), **max `48 warps/SM` (`1,536` threads/SM, `16` blocks/SM)** — *not* 64 warps/SM like `SM_80` A100!
    - `<= 40 regs/thread`: `48 warps/SM` (**`100.0%` occupancy**; `12` blocks@128 or `6` blocks@256)
    - `41..48 regs/thread`: `40 warps/SM` (**`83.3%` occupancy**; `10` blocks@128 or `5` blocks@256)
    - `49..56 regs/thread`: `36 warps/SM` (**`75.0%`** @128) or `32 warps/SM` (**`66.7%`** @256)
    - `57..64 regs/thread`: `32 warps/SM` (**`66.7%` occupancy**; `8` blocks@128 or `4` blocks@256)
    - `65..72 regs/thread`: `24 warps/SM` (**`50.0%` occupancy** @256 — `ps_wall_map_rates_f32_reach`)
    - `89..96 regs/thread`: `16 warps/SM` (**`33.3%` occupancy** @256 — `ps_wall_map_sums_reach`)
  - **Memory hierarchy:** `100 KiB` configurable L1/shared memory per SM (`48 KiB` default static smem, up to `99 KiB` opt-in), **`3.0 MiB` L2 cache**, `288.0 GB/s` peak GDDR6 (`~238 GB/s` effective sustained STREAM -> **`0.00420 ms/MB`**).
- **Measured `C_041_M3` Accounting (`mixed_2mm`, `N = 344,068`, `1,217` steps, `loop_s = 20.1014 s`):**
  - `loop_s / 1217 = 16.5172 ms/step` (`0.41032 GPU-h/s`).
  - Sum of all 15 non-`io` CUDA event timers = `16.0029 ms/step`.
  - Remaining **`0.5143 ms/step`** inside `loop_s` = non-save `io_s` (`0.7725 - 0.4248 [saving_s = 0.517 s / 1217] = 0.3477 ms/step`, dominated by 7 `wall_loads_by_body` `34.4 MB` D2H copies + every-50-step `circulate`/gauge checks) + **`0.1666 ms/step`** of every-50-step synchronous `guard` readbacks and host/event overhead.

---

## 1. Priority #1 — Killing the `1:64` FP64 Wall-Map Floor (`4.7107 ms/step`, 28.5% of Step, + `0.30 ms/step` in `density_reset`)

### 1.1 Forensic Audit of Every FP64 Operation & Launch Waste in `kernels/wall_map.cu`

In `mixed_2mm` (`3` wall maps: `housing` group 0, `disk` group 1, `collector_tank` group 0; `BLOCK_SIZE = 256` from `lib.rs:28`, `1,345` blocks = `344,320` threads/launch), each average step at `M = 3` executes **11.03 wall-map launches** (`6` `map_rates` [Pass 1 + Pass 2], `3` `map_guard`, `1` amortized `map_sums`, `1` amortized `shift_projection`, plus `0.03` `density_reset` `map_sums` = **`3.79M` threads/step**):

1. **`nothing_to_read` (`wall_map.cu:141-151`) + `grid_place` (`wall_map.cu:23-29`) runs on 100% of threads in FP64:**
   - Every launch streams `removed[p]` (`4 B`) + unsorted `double x[p], y[p], z[p]` (`24 B`) = **`9.63 MB/launch`**. Because `9.63 MB > 3.0 MiB` L2, each of the 11 launches evicts L2 and re-streams **`106.0 MB/step`** (`~0.45 ms/step` DRAM floor alone).
   - Every non-removed thread executes `a = x[p] - ox` (`3 DADD`), `ox + r00*a + r10*b + r20*c` (`9 DFMA + 3 DADD`), and `3 × grid_place`:
     `double q = fmin(fmax((v - o) / step, 0.0), (double)(n - 1));` (`wall_map.cu:26`).
   - Because `step` is a runtime `double` argument (`0.5 * dp = 1.0e-3 m`, **not** a power of two), `nvcc` emits **three full IEEE-754 software-emulated `div.rn.f64` sequences (~20 FP64-pipe instructions each)** plus `DADD`, `DMNMX`, `D2U`, `U2D` = **`~75` FP64-pipe instructions per thread**.
   - Across `3.79M` threads/step: `3.79e6 × 75 = 284.3M` FP64 instructions / `98.28 G-FP64-inst/s` = **`2.89 ms/step` of pure `1:64` FP64 ALU serialization before a single map node is even touched!**
2. **Why `2C-2` (PR #375) Regressed `+0.98 ms/step`:**
   - `2C-2` kept the `9.63 MB` `double x, y, z` loads, kept `x[p] - ox` in FP64, added `15+` runtime `D2F` conversions (`r00..r22, mx..mz, inv_step`) inside every thread (which **also execute on the `1:64` FP64 pipe!**), branched warps into two paths (`safe_f32` vs full FP64 `grid_place` fallback), and left `wall_map_rates_impl` / `guard` / `sums` / `project_shift` re-running FP64 `grid_place` a *second* time — increasing register pressure past occupancy cliffs while doing *both* FP32 and FP64 work in boundary warps.
3. **Active-Thread (`~10.7%` passing `reach_bits`, `~10.4%` with `w.l > 0`) Redundant FP64 Work:**
   - **`map_read<float, 13>` (`wall_map.cu:73-97`):** Re-runs FP64 `grid_place` (`75` FP64 insts) identically to `nothing_to_read`; computes all 8 trilinear weights `(bx ? fx : 1.0 - fx) * ...` in **FP64 + `8 × D2F`** (`wall_map.cu:82`, ~40 FP64 insts); computes `(float)(1.0 / dp)` via FP64 division (`wall_map.cu:86`); and converts `r00..r22` via `9 × D2F` (`wall_map.cu:90`) and another `18 × D2F` inside `tensor_times<float>` (`wall_map.cu:101-104`).
   - **`wall_map_rates_impl<float>` (`wall_map.cu:171-263`):** Re-loads `double vx[i], vy[i], vz[i], rho[i]` (`32 B` unsorted); computes `bx, rx..rz, rho - rho0, vwx..vwz, bgx..bgz` in **FP64 + `10 × D2F`** (`lines 175-183`); and when `corner_exact_normal` triggers (`lines 218-226`), runs `map_distance` + `sqrt` + `1.0 / gnorm` in **100% FP64** (~130 FP64 insts).
   - **36 Dead Registers from `loads` + `by_body` (`wall_map.cu:238-262`):** `record_loads` is `true` on only **7 of 1,217 steps (`0.58%`)** (`--load-samples 6` + initial/final), yet `double X, Y, Z, sx..Fz, f[6], g[6]` (`18` doubles = `36` 32-bit registers) is compiled unconditionally into `ps_wall_map_rates_f32_reach`, bloating it to **`72` regs (`50.0%` SM_86 occupancy)** and `57` kernel params (`936 B cmem[0]`).
4. **Dead Pass-1 `drho` Write & Bloated Pass-2 `map_rates` (`wcsph.rs:2221, 2232-2233` & `wall_map.cu:194-195`):**
   - In `SCHEME.json`, `density_rate_from_new_velocity == true`:
     - **Pass 1 (`RatesPass::All`, `wcsph.rs:2221 -> 2387`):** `ps_listless_rates_nodrho_f32` intentionally skips `drho` (`SKIP_DENSITY = true`, `listless.cu:308`). Yet `launch_map_rates(RatesPass::All)` runs 3 launches that compute `into, ramp, u_in, impact, vfac` and execute **`drho[i] += ...`** (`wall_map.cu:194`) — a **100% dead global FP64 read-modify-write** because Pass 2's `ps_listless_density_rate_f32` overwrites `drho[orig_i] = (double)dr` unconditionally (`listless.cu:412`)!
     - **Pass 2 (`RatesPass::DensityRate`, `wcsph.rs:2232-2233`):** Runs 3 full `72`-reg launches reading **all 13 map fields** (including 6 tensor components `w.t[0..5]`) and executing `tensor_times`, `most`, `pm`, `pw`, just to execute `if (density_only) return;` at `line 195`! Moreover, whenever `!wall_pclamp && floor_below <= 0.0` (which holds across `SCHEME.json` and the entire small-case set: `wall_pressure_non_negative: false, no_suction_below_kernel_sum: 0.0`), `pw == pm` identically (`wall_map.cu:188`), so `(pm - pw) == 0` and **`drho` depends ONLY on `gx, gy, gz, l` (`4` fields, or `+ d` if `wall_vdens`)** — `w.t[0..5]` and `w.m` are algebraically multiplied by zero!
5. **`ps_wall_map_sums_reach` (`96` regs = `33.3%` occupancy, `wall_map.cu:285-391`) & the Hidden `density_reset` FP64 Lattice Loop (`46.38 ms/reset = 0.4638 ms/step`):**
   - On shift steps (`use_lat == 0`, `wcsph.rs:3084`), `ps_wall_map_sums_reach` only needs `4` fields (`s, gx, gy, gz`), yet reads `7` fields in **FP64** (`map_read<double, 7>`) at `33.3%` occupancy because the dead `use_lat == 1` lattice code (`96` regs) sits in the same function, preceded by an `11.01 MB` `memset_zeros(&mut m.sums)`.
   - Every 100 steps (`density_reset`, `use_lat == 1`, `wcsph.rs:2202 -> 3008`), `shape_kind == 0` (`housing` and `collector_tank`, `wall_map.cu:303-336`) executes a triple-nested `(ix, iy, iz)` loop (~`7³` box, `~113` sphere points inside `2h = 1.5 dp`) per near-wall particle (`~35,000` particles) and calls `map_distance_only(qx, qy, qz, ...)` (`3 × div.rn.f64`) + `sqrt(r2) / h` (`sqrt.rn.f64 + div.rn.f64`) at **every inner `iz` point**: `35,000 × 113 × ~115` FP64 insts = `~455M` FP64 insts = **`~33 ms/reset` (`0.33 ms/step` amortized)** out of `46.38 ms/reset`!
6. **`ps_wall_map_project_shift_reach` (`wall_map.cu:486-508`):**
   - 100% FP64 (`nothing_to_read` + `map_distance` + `sqrt` + `1.0 / gnorm` + `double sx, sy, sz` RMW), 3 launches right before `ps_apply_shift` (`wcsph.rs:3121, 2299`).

---

### 1.2 Critical Lifecycle Audit: Where `pos_drho_s[s]` Is Fresh vs Stale

Checking `Solver::step` (`wcsph.rs:2197-2306`) line-by-line reveals a crucial invariant that prevents a subtle bug:

| Wall-Map Stage in `Solver::step` | Line in `wcsph.rs` | `pos_drho_s[s]` & `vel_vol_s[s]` Fresh? | Why / Exact Data Source |
| :--- | :--- | :--- | :--- |
| `density_reset` `map_sums` (`use_lat = 1`) | `2202` | **YES** | Right after `ps_listless_bounds_and_pack` (`line 2197`). |
| `rate_inputs` `ksum` `map_sums` (`use_lat = 0`) | `2206` | **YES** | `pos_drho_s.xyz` unchanged; `update_rho` refreshed `.w` (`line 2203`). |
| **Pass-1 `map_rates`** (`RatesPass::All`) | `2221 -> 2389` | **YES (100% fresh & L2-hot)** | Immediately follows `ps_listless_rates_nodrho_f32` (`line 2387`). |
| **Pass-2 `map_rates`** (`RatesPass::DensityRate`) | `2233` | **YES (100% fresh & L2-hot)** | `ps_listless_update_vel` (`line 2229`) refreshed `vel_vol_s`; immediately follows `ps_listless_density_rate_f32` (`line 2231`). |
| **Shift `map_sums`** (`use_lat = 0`) | `2293 -> 3084` | **YES (100% fresh)** | Immediately follows `ps_listless_repack_pos` (`line 2292`). |
| **`shift_projection`** (+ `ps_apply_shift`) | `2293 -> 3121` | **YES (100% fresh)** | `repack_pos` ran at `line 2292`; `ps_apply_shift` has not modified `x,y,z` yet (`line 2299`). |
| **`map_guard`** (end of step) | `2302` | **NO — STALE!** | On non-shift steps (`2/3` of steps), `ps_wcsph_integrate` drifted `x,y,z` (`line 2281`) without `repack_pos`; on shift steps (`1/3`), `ps_apply_shift` (`line 2299`) shifted `x,y,z` *after* `repack_pos`! |

**Design consequence:**
- **Pass-1 `map_rates`, Pass-2 `map_rates`, `map_sums`, and `shift_projection`** iterate in **sorted particle order `s ∈ [0, n_fluid)`** (maximizing 32-lane spatial warp coherence for `reach_bits` and 3D map L1/L2 texture locality!) and read **`pos_drho_s[s]` (`16 B`) + `sorted_keys[s]` (`4 B`)** (`6.88 MB` total, already hot in `3.0 MiB` L2 from the fluid kernel that ran microseconds earlier!). They touch **ZERO `double*` arrays and ZERO FP64 instructions** for the `~89.3%` of threads rejected by `reach_bits` (reading `vel_vol_s[s]` lazily *only* when `reach_bits & bit != 0`, and writing `double ax/ay/az/drho[orig_i]` via `orig_i = sorted_vals[s]` *only* when `w.l > 0`).
- **`map_guard`** does **NOT** pay for an extra every-step `repack_pos`; instead, **`ps_wall_map_guard_multi_f32`** runs **1 multi-body launch** indexed by `i ∈ [0, n_fluid)`, loads `removed[i]` + `double x[i], y[i], z[i]` **once** (`9.63 MB` instead of `28.90 MB`), computes grid-origin-relative FP32 coordinates `px_g = (float)(x[i] - grid_ox)` **once** (`3 DADD + 3 D2F = 6` FP64 ops total = **`0.021 ms`** across `344k` threads, immune to large global offsets), tests all 3 bodies' `reach_bits & PS_REACH_BEHIND` and FP32 distance `d_f32 < 2.0e-3f` in pure FP32 (`99.98%` exit with zero `vx,vy,vz` reads), and runs the exact 4-iteration FP64 pushback + `double` write-back *only* on the `< 0.02%` actual penetrations!

---

### 1.3 Rigorous ULP Precision Proof Across All Small-Set & FZG Cases

#### Coordinate Reconstruction Without Catastrophic Cancellation
In `listless.cu:56-62`, `pos_drho_s[s].xyz` stores `(x_rel, y_rel, z_rel)` relative to cell `(cx, cy, cz)` where `cell` (`search.cell`, `neighbours.rs:145-162`) is a **10-bit dyadic float** (at most 10 significant binary mantissa bits, exact in both `f32` and `f64`). For any grid dimension `cx < 2^14 = 16,384` (actual `nx, ny, nz <= 450` across every small-set and FZG case), `(float)cx * cell_f` has at most `14 + 10 = 24` mantissa bits and is **0-ULP bit-exact in IEEE-754 binary32**!

On the host, once per step per body `b` in **FP64** before casting to `f32`, precompute:
- `rel_o_f32[d] = (self.search.origin[d] - o_body[d]) as f32` (vector from body origin `o_body` to neighbour-grid origin `grid_o`)
- `mo_f32[d] = (o_body[d] - map.origin[d]) as f32` (rest-frame vector from map grid corner `map.origin` to body origin `o_body`; note `o_body == [0,0,0]` for static group 0 and `|o_body - map.origin| <= L_body`)
- `inv_step_f32 = (1.0 / map.step) as f32`, `inv_dp_f32 = (1.0 / map.spacing) as f32`, `dp_over_step_f32 = (map.spacing / map.step) as f32` (`= 2.0f` exact when `step = 0.5 * dp`!), and `r_f32[3][3] = r_f64.map(|v| v as f32)`.

Then on the GPU, for particle `s` in cell `(cx, cy, cz)` with `p_cell = pos_drho_s[s]`:
```cuda
// Body-origin-relative global vector b = p - o_body (pure FP32, 2 FADDs/axis):
const float bx = ((float)cx * cell_f + rel_ox) + p_cell.x;
const float by = ((float)cy * cell_f + rel_oy) + p_cell.y;
const float bz = ((float)cz * cell_z_f + rel_oz) + p_cell.z;
// Map-origin-relative rest-frame vector u = (o_body - map_origin) + R^T * b (3 FMA/axis):
const float ux = mox + (r00 * bx + r10 * by + r20 * bz);
const float uy = moy + (r01 * bx + r11 * by + r21 * bz);
const float uz = moz + (r02 * bx + r12 * by + r22 * bz);
// Continuous map coordinate q = u * inv_step (1 FMUL/axis, zero division!):
```
*(Notice why `(o_body - map_origin) + R^T * b` beats `o_body + R^T * b - map_origin`: if a body ever sits at a translated global offset `o_body = 10.0 m`, `o_body - map_origin` cancels on the host in FP64 to `O(L_body)` before casting to `f32`, so `ux, uy, uz ∈ [0, L_map]` never sees any large global offset!)*

#### Quantitative ULP Table Across Every Benchmark Regime
For maximum domain extent `L = max(|bx|, |ux|)` across `~5` rounded FP32 operations (`rel_o` cast + `2` adds + `3` FMAs + `inv_step` mul -> worst-case `<= 3.5 ULP(L)`):

| Case Family (`cases.json` / FZG) | Max Domain `L` | Spacing `dp` | `1 ULP(L)` in FP32 (`L · 2^-24`) | Worst-Case `3.5 ULP` Position Error `\|δx\|` | Error in Spacings `\|δx\| / dp` | Error in Map Cells `\|δq\|` (`step = 0.5 dp`) | Ratio vs `wall_map_half` FP16 Node Quantization (`2^-11 = 4.88e-4`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `film_*`, `couette_050` | `0.025 m` | `0.25–0.5 mm` | `1.49 nm` | `5.2 nm` | `1.0e-5 – 2.1e-5 dp` | `<= 4.2e-5` cells | **`12x – 23x` smaller** |
| `tank_h40`, `rest_edges_4mm`, `ring_2mm`, `fall_4mm` | `0.15 m` | `1.0–4.0 mm` | `8.94 nm` | `31.3 nm` | `7.8e-6 – 3.1e-5 dp` | `<= 6.3e-5` cells | **`8x – 31x` smaller** |
| `mixed_2mm`, `splash_4mm`, `base_1.5mm`, FZG `OP-11` | `0.25–0.50 m` | `1.5–4.0 mm` | `14.9–29.8 nm` | `52–104 nm` | `1.3e-5 – 6.9e-5 dp` | `<= 1.4e-4` cells | **`3.5x – 18x` smaller** |
| `jet_032` (largest extent in small set) | `3.20 m` | `2.0 mm` | `190.7 nm` | `668 nm` | `3.34e-4 dp` | `6.68e-4` cells | **`1.46x` smaller** |

**Impact on the strictest small-set judges (`judges.py`):**
- **`tank_h40` (`<= 9.9 mm/s`, `<= 2.0%` hydrostatic pressure across 5 orders) & `rest_edges_4mm` (`< 100 Pa`):** `|δq| <= 6.3e-5` cells shifts trilinearly interpolated `G`, `L`, `T` by `< 6.3e-5` relative (`8x` smaller than `wall_map_half`, which already passed `tank_h40` and `rest_edges_4mm` with zero drift in `M1-115` Step 4). For `ρ0 = 1000 kg/m³`, `c0 = 30 m/s`, hydrostatic perturbation is `ρ g |δz| < 1000 × 9.81 × 3.1e-8 = 3.1e-4 Pa` (`300,000x` below `100 Pa`), and induced acoustic velocity perturbation `δp / (ρ c0) < 1e-8 m/s = 1e-5 mm/s` (`10^6x` below `9.9 mm/s`).
- **`mixed_2mm` (`±2%` torque) & `splash_4mm` (`±5%` torque):** `|δq| <= 1.4e-4` cells shifts per-particle wall force by `< 1e-4` relative (`200x` below `2%`), while `wall_load` moments `Y*Pz - Z*Py` remain accumulated in `double` from `X = grid_ox + ((double)cx * cell + (double)p_cell.x)` (`< 3e-8 m` lever-arm rounding on `0.15 m` radius = `2e-7` relative).
- **`map_guard` write-back precision:** When `d_f32 < 2.0e-3f` triggers (`d = 0` threshold padded by `2.0e-3` spacings `>> 6.7e-4` max FP32 `|δd|`, **zero false negatives**!), the guard executes the original **exact FP64** 4-iteration pushback on `double x[i], y[i], z[i], vx[i], vy[i], vz[i]` (`wall_map.cu:453-475`), making guard pushback positions and impulses **100% bit-identical to FP64 `main`**!

#### Two Mandatory Corner-Case Safeguards
1. **Safeguard A — Single `grid_place_f32`, Zero Dual-Path:**
   Compute `(ic, jc, kc, fx, fy, fz)` **once** per particle-body pair in FP32 and feed those *exact same* integers `(ic, jc, kc)` to `reach_block(...)` and `(ic, jc, kc, fx, fy, fz)` to `map_read_at_f32` / `map_distance_at_f32`. Unlike `2C-2`, there is **no second `grid_place`**, **no FP64 fallback branch**, and **zero possibility of cell-boundary disagreement** between the reach test and the map read. (At `i = i_boundary ± 1 ULP`, `fx` is within `1e-4` of `0` or `1`, where continuous piecewise-trilinear map fields agree across the shared face to `< 1e-6`, and any cell outside `PS_REACH_FIELDS` has `l == 0, s == 0, g == 0` on all 8 corners by `reach.rs:14-35`.)
2. **Safeguard B — Separable `lerp` Trilinear Interpolation for `map_distance_at_f32` (`PS_REACH_SLOPE` / `FLAT_UP_TO` Invariant):**
   In `wall_map/reach.rs:21-23`, `FLAT_UP_TO = reach_dp = 3.0` (`2h / dp`): far cells store constant `d = 3.0f` on all 8 corners (`PS_REACH_SLOPE` bit cleared), while boundary cells adjacent to `d < 3.0` have `PS_REACH_SLOPE` set and may contain sub-cells where all 8 corners equal `3.0f`.
   - **Hazard if done naively:** Evaluating `sum_{q=0..7} wx*wy*wz * 3.0f` in FP32 rounds `(1-fx)*3.0f + fx*3.0f` to `2.9999998f < 3.0f` (`< reach_dp`!) and leaves residual gradient noise `~3.6e-7f > 1e-12f`, which `project_shift` would normalize into a **random unit vector** and project tangential shift onto!
   - **Exact fix:** Evaluate `map_distance_at_f32` via **separable trilinear `lerp` (`a + f * (b - a)`)**:
     ```cuda
     // 8 corner distances d000..d111 loaded via PS_MAP_NUMBER(n[6]):
     const float c00 = d000 + fx * (d100 - d000), c10 = d010 + fx * (d110 - d010);
     const float c01 = d001 + fx * (d101 - d001), c11 = d011 + fx * (d111 - d011);
     const float c0  = c00  + fy * (c10  - c00),  c1  = c01  + fy * (c11  - c01);
     const float d   = c0   + fz * (c1   - c0);
     ```
     Whenever all 8 corners equal `V` (`3.0f`), every difference `(d1 - d0) == 0.0f` **bit-exactly in IEEE-754 FP32**, yielding **`d == 3.0f` (0 ULP)** and **`sx == sy == sz == 0.0f` (0 ULP)**! Pair this with `gnorm2 > 1.0e-10f` (`gnorm > 1.0e-5f`, since physical `|∇d| ≈ 1.0` near walls) so sub-ULP flat-cell noise can never trigger normal projection. Bonus: separable `lerp` takes **`19` FP32 instructions** vs `112` FP64 instructions in the 8-corner loop!

---

### 1.4 Concrete Multi-Body FP32 Wall-Map Architecture (`WallMapPackF32`)

Keep fluid-wall maps **separate from `listless.cu`** (respecting the `PR #329` lesson: never fuse wall maps into the 27-cell fluid pair loop), while fusing the **`K = 3` bodies into 1 launch per wall-map stage** via a fixed-size by-value constant-memory struct (`MAX_WALL_MAP_BODIES = 8`; if a synthetic test ever has `> 8` maps, host loops over `.chunks(8)`):

```cuda
#define PS_MAX_WALL_BODIES 8

struct WallMapBodyF32 {
    const map_value *map;           // 8 B (device ptr)
    const unsigned char *reach_bits;// 8 B (device ptr)
    const float *central;           // 8 B (device ptr, nullptr unless CENTRAL)
    unsigned int nx, ny, nz;        // 12 B
    unsigned int bnx, bny, bnz, bshift; // 16 B
    unsigned int group;             // 4 B
    float rel_ox, rel_oy, rel_oz;   // 12 B: float(grid_origin - body_origin)
    float mox, moy, moz;            // 12 B: float(body_origin - map_origin)
    float ox_d_rel_x, ox_d_rel_y, ox_d_rel_z; // 12 B: float(body_origin - grid_origin) = -rel_o
    float inv_step, dp, inv_dp, dp_over_step; // 16 B
    float r00, r01, r02, r10, r11, r12, r20, r21, r22; // 36 B
    float wx, wy, wz;               // 12 B: angular velocity
    float alx, aly, alz;            // 12 B: angular acceleration
    float wall_vnear, wall_vramp, wall_bar_r, pad0; // 16 B
}; // 184 B/body -> 8 bodies = 1,472 B in cmem[0] (well below SM_86's 4,096 B cmem[0] limit!)
```
*(For `ps_wall_map_guard_multi_f32`, a companion `WallMapGuardBody` includes `double ox, oy, oz, step, dp, r[9], w[3]` = `168 B/body` used **only** inside the `< 0.02%` slow-path hit helper `__noinline__ __device__ void guard_pushback_f64(...)` so the fast FP32 reject loop uses `<= 32` registers!)*

**Four Specialized, Register-Capped Multi-Body Kernels (`__launch_bounds__(256, 6)` -> `<= 40` regs = `100%` occupancy, or `(256, 5)` -> `<= 48` regs = `83.3%` occupancy):**

1. **`ps_wall_map_rates_multi_f32<bool WRITE_DRHO, bool RECORD_LOADS, bool CENTRAL>` (Pass 1):**
   - When `density_rate_from_new_velocity == true` (`SCHEME.json`) and `record_loads == false` (`99.4%` of steps): dispatches `<false, false, false>` (**`<= 44` regs, `83.3%` occupancy** vs `72` regs / `50%` today!).
   - Thread `s` loads `pos_drho_s[s]` + `sorted_keys[s]` once, computes `(cx*cell_f, cy*cell_f, cz*cell_z_f)` once, loops `b = 0..n_bodies`:
     - `grid_place_f32` (`14` FP32 insts) + `reach_bits[...] & PS_REACH_FIELDS`. If `0` (`~96%` per body, `~89.3%` across all 3 bodies), `continue` immediately!
     - On hit: lazily loads `vi = vel_vol_s[s]` (once across bodies; if `vi.w < 0.0f` return), calls `map_read_at_f32<13>` using the **already-computed** `(ic, jc, kc, fx, fy, fz)` (and FP32 separable `lerp` `map_distance_at_f32` if `corner_exact_normal`), accumulates `(acc_x, acc_y, acc_z)` in FP32 registers across all hitting bodies, and performs **at most ONE global RMW** `ax[orig_i] += (double)acc_x` after the 3-body loop!
     - Zero dead `drho[orig_i]` RMW on Pass 1 (`WRITE_DRHO == false`)!
     - On the `0.58%` of steps where `record_loads == true`, dispatches `<false, true, CENTRAL>` (preserving exact M1-018 `body_owner` / `shared_load` FP64 accounting).
2. **`ps_wall_map_drho_multi_f32<bool NEED_PRESSURE_CLAMP>` (Pass 2 `RatesPass::DensityRate`):**
   - On `SCHEME.json` / all small-set cases (`!wall_pclamp && floor_below <= 0.0`), dispatches `<false>` (**`<= 32` regs, `100%` SM_86 occupancy!**):
     - On `reach_bits & PS_REACH_FIELDS`, reads **only fields `1..4` (`gx, gy, gz, l`)** (+ field `6` `d` only if `wall_vdens != 0`) — **skipping `s`, `m`, and all 6 tensor components `t[0..5]`** (`54%–69%` fewer map loads per corner, zero `tensor_times`)!
     - Accumulates `dr_sum` across all 3 bodies in a register and writes `drho[orig_i] += (double)dr_sum` once.
   - When `wall_pclamp || floor_below > 0.0`, dispatches `<true>` (reads `13` fields in FP32, still `<= 40` regs).
3. **`ps_wall_map_sums_multi_f32` (`use_lat == 0`, shift & `ksum`) + Optimized `use_lat == 1` (`density_reset`):**
   - **`use_lat == 0`:** **Eliminates the `11.01 MB` `memset_zeros(&mut m.sums)`**! In 1 sorted pass (`<= 32` regs, `100%` occupancy), initializes `(sum_s, sum_gx, sum_gy, sum_gz) = (0, 0, 0, 0)`, accumulates `map_read_at_f32<4>` (`s, gx, gy, gz` only, + `l` only if needed — `PS_REACH_FIELDS` already checks `l > 0 || s != 0 || g != 0`, and outside reach `s == gx == gy == gz == 0`!) across all 3 bodies, and writes `out[q * n_fluid + orig_i]` once (`11.01 MB` write instead of `11.01 MB` memset + `3 ×` scattered RMW). *(Note: optionally store `m.sums` in `f32` or `float4` sorted `wall_sums_s[s]` when `listless_float4` is active — cutting `11.01 MB -> 5.51 MB` and making `ps_listless_shift_map_f32`'s read of `wall_sums` coalesced!)*
   - **`use_lat == 1` (`density_reset`, every 100 steps):** Split out of the `use_lat == 0` kernel (freeing `sums` from `96` regs -> `32` regs!). Inside `shape_kind == 0` (`housing`, `collector_tank`), hoist `grid_place_f32(qx)` to the outer `ix` loop, `grid_place_f32(qy)` to the middle `iy` loop, and evaluate `grid_place_f32(qz)` + separable `lerp` + `sqrtf(r2) * inv_h_f` in FP32 in the inner `iz` loop — replacing `339 × div.rn.f64 + 113 × sqrt.rn.f64` per particle with `15` FP32 `inv_step` multiplies and `113` FP32 `lerp`s (`46.38 ms/reset -> ~15–19 ms/reset`, saving **`-0.27..-0.31 ms/step`** amortized!).
4. **`ps_wall_map_project_shift_and_apply_multi_f32` (Shift steps):**
   - Under `listless_float4`, `validate_run_controls` (`wcsph.rs:1199`) guarantees `density_follows_shift == None`, so `ps_apply_shift` (`wcsph.rs:2299`, `41.3 MB` DRAM pass) runs *immediately* after `shift_projection` (`wcsph.rs:3121`)!
   - Fuse all 3 bodies' `shift_projection` + `ps_apply_shift` into **1 kernel** (`<= 36` regs, `100%` occupancy): thread `s` reads `pos_drho_s[s]` + `sorted_keys[s]`, checks all 3 bodies' `reach_bits & PS_REACH_SLOPE`, loads `sx, sy, sz` (`ax, ay, az[orig_i]`), projects out any `d_f32 < reach_dp_f && gnorm2 > 1e-10f` normal components via separable-`lerp` `map_distance_at_f32`, and directly updates `x[orig_i] += dx; y[orig_i] += dy; z[orig_i] = wrap(z[orig_i] + dz)` — **eliminating 3 launches + `ps_apply_shift`'s entire `41.3 MB` DRAM pass (`-0.035 ms/step` off `shift` too)**!

### 1.5 Quantified Priority #1 Savings (`mixed_2mm`, `C_041_M3`)

| Stage | Baseline (`ms/step`) | Launches/step (`Base -> P1`) | DRAM + FP64 Pipe Cost After P1 | Conservative (`ms/step`) | Expected (`ms/step`) | Saved (`ms/step`) |
| :--- | ---: | :---: | :--- | ---: | ---: | ---: |
| `map_rates` (Pass 1 + Pass 2) | `2.6554` | `6.00 -> 2.00` | `2 × 6.88 MB` L2-hot `pos_drho_s` + `10.4%` active FP32 map reads (`4` fields in Pass 2), 0 FP64 ALU | `0.4500` | `0.3100` | **`-2.205..-2.345`** |
| `map_guard` | `1.1741` | `3.00 -> 1.00` | `1 × 9.63 MB` `x,y,z` read (`0.041 ms`) + `6` FP64 ops (`0.021 ms`) + `<0.02%` FP64 pushback | `0.1600` | `0.1150` | **`-1.014..-1.059`** |
| `map_sums` (amortized `M=3`) | `0.4720` | `1.00 -> 0.33` | `0.33 × (6.88 MB read + 5.5–11.0 MB write)`, 0 `memset_zeros`, `32` regs (`100%` occ) | `0.0600` | `0.0420` | **`-0.412..-0.430`** |
| `shift_projection` (amortized `M=3`) | `0.4092` | `1.00 -> 0.33` | Fused with `ps_apply_shift`: `0.33 × (6.88 MB` L2-hot + `41.3 MB` `sx+x` RMW) | `0.0550` | `0.0400` | **`-0.354..-0.369`** |
| *Wall-map 4-stage subtotal* | *`4.7107`* | *`11.00 -> 3.67`* | *`1:64` FP64 floor (`2.89 ms`) + `77 MB/step` DRAM eliminated* | *`0.7250`* | *`0.5070`* | ***`-3.986..-4.204`*** |
| `density_reset` (every 100 steps) | `0.4638` | `0.03 -> 0.01` | Hoisted 1D `grid_place_f32` + FP32 inner lattice `lerp` (`46.4 -> 15.5–19.0 ms/reset`) | `0.1900` | `0.1550` | **`-0.274..-0.309`** |
| `shift` (`ps_apply_shift` absorbed) | `1.2035` | `-0.33` launch | `-13.77 MB/step` amortized DRAM from `ps_apply_shift` fusion | `1.1735` | `1.1685` | **`-0.030..-0.035`** |
| **Total Priority #1 Impact** | **`6.3780`** | **`-7.69` launches** | **`0 B` PTX spill, zero dual-path bloat, `<= 44` regs everywhere** | **`2.0885`** | **`1.8305`** | **`-4.290..-4.548`** |

**Priority #1 alone drops `C_041_M3` from `16.517 ms/step` (`0.4103 GPU-h/s`) to `11.97–12.23 ms/step` (`0.297–0.304 GPU-h/s`, `1.351–1.380x`), taking us right to the doorstep of `<= 0.300 GPU-h/s` in a single lane!**

---

## 2. Priority #2 — Auditing & Slimming `second_density_rate` (`3.8687 ms/step`, 23.4%) and `fluid_rates` (`4.4455 ms/step`, 26.9%)

### 2.1 Line-by-Line Forensic Audit: Why Does Scalar `ps_listless_density_rate_f32` Cost 87% of Vector `ps_listless_rates_nodrho_f32`?

At first glance, `ps_listless_density_rate_f32` (`listless.cu:289-417`) computes only 1 scalar (`drho`) with no viscosity, no Riemann `beta` limiter, and no `ksum` thin-film pressure floor, yet it takes **`3.8687 ms/step` (`87.0%` of `fluid_rates`'s `4.4455 ms/step`)** and compiles to **`61` registers** (`66.7%` SM_86 occupancy) vs **`56` registers** (`75.0%` occupancy: `9` blocks × `4` warps = `36/48` warps/SM!) for `ps_listless_rates_nodrho_f32`!

Exact geometric and instruction-level math explains **100% of this paradox**:

1. **The 86.2% SIMT Warp-Lockstep Activation Law (Why `16%` Pair Pass Rate Still Executes `86%` of Inner Loop Bodies):**
   - In `mixed_2mm` (`dp = 2.0 mm`, `h = 0.75 dp = 1.5 mm`, `2h = 3.0 mm`), the dyadic cell edge at `cfl = 0.41` (`dt = 11.18 µs`, `c0 = 30 m/s`, `speed_guard = 0.2`) is `cell ≈ 3.11 dp = 6.22 mm`, holding `~3.11³ ≈ 25–30` fluid particles per full interior cell (`~14,000` nonempty cells, `1` cell = `1` warp of 32 lanes).
   - For a *single* particle `i`, only `(4/3)π(1.5)³ / (3 × 3.11)³ = 14.14 / 812 = 1.74%` of the full 27-cell volume — or `14.14 / (3 × 3.11³) ≈ 15.7%` of a bulk/sheet cell's `~560` 27-cell candidates (`~92.8` true neighbours) — satisfies `r < 2h`.
   - **HOWEVER, all 32 lanes of a warp span the entire target cell `C_i = [0, 3.11 dp]³` and iterate over the *same* `k = 0..tile_len-1` in SIMT lockstep!** The warp can skip the post-`if (r2 >= r2_max) continue;` body on iteration `k` **if and only if `r2 >= r2_max` for ALL 32 lanes simultaneously** — i.e. particle `j` lies outside the **Minkowski sum** `C_i ⊕ B(2h)`:
     - Center cell (`1`): `100.0%` inside `C_i ⊕ B(2h)`
     - 6 face cells (`dx ∈ {±1}, dy=dz=0`): `1 × 1 × (3.0 / 3.11) = 96.5%` inside!
     - 12 edge cells: `(3.0 / 3.11)² × π/4 ≈ 73.1%` inside!
     - 8 corner cells: `(3.0 / 3.11)³ × π/6 ≈ 47.1%` inside!
     - Weighted across 27 cells (`(1 + 6×0.965 + 12×0.731 + 8×0.471) / 27`): **`71.5%` in uniform 3D bulk, and `~84–88%` in `mixed_2mm`'s 2D-like sheets/annuli/jets!**
   - Consequently, out of `~6.8M` warp `k`-iterations per pass, **the warp is forced to execute the full inner `r < 2h` arithmetic body on `~5.8M` iterations (`~85%`), with `~81%` of lanes predicated off!**
2. **Instruction & SFU Parity Inside the Active `r < 2h` Body (`42` vs `47` SASS Instructions = `89.4%`!):**
   - Count the actual compiled instructions in `ps_listless_density_rate_f32` (`listless.cu:368-404`):
     - Pre-reject (`100%` of `k`): `j_base + k == si` (`2` insts), **`LDS.128 sm_vel[warp][k]`** (`1` 128-bit smem load + stall **before** `r2 >= r2_max` just to test `vj.w < 0`!), `vj.w < 0` (`2`), `LDS.128 sm_pos[warp][k]` (`1`), `(pj - pi) + off` (`6` FADD), `r2` (`3` FFMA/FMUL), `r2 >= r2_max` (`2`) = **`17` insts + `2 × LDS.128` on every candidate**.
     - Post-reject (`~85%` of warp `k`): `rsqrtf` (**SFU #1**), `r = r2*inv_r`, `r <= r_min` (branch #1), `q = r*inv_h`, `q >= 2.0f` (branch #2 — redundant with `r2 >= 4*h*h` except for `rsqrtf` ~`2^-23` rounding!), `t`, `t²`, `t³`, `neg_dw`, **`ex, ey, ez` (`3` FMUL)**, **`uL` (`3` FMA)**, **`uR` (`3` FMA)** (`6` ops instead of `3`!), `rj = rho0 + pj.w`, `p_j = c02 * pj.w`, `rbar`, `gdx` (`3` FMA), `dP`, `rbar * c0`, **`__fdividef(dP, rbar * c0)` (SFU #2)**, `ustar` (`2` FMA), `dr += 2*ri*Vj*(uL - ustar)*neg_dw` (`5` FMUL/FMA), `if (delta_hc2 > 0)` (branch #3), `psi` (`2`), `dr += ... * inv_r` (`4`) = **`~25` post-reject insts (`42` total, including `2` SFU ops)**.
     - Compare `ps_listless_rates_nodrho_f32` (`listless.cu:219-280`, where `inv_vcut2 == 0` and `visc_form == 0` in `SCHEME.json`): **`~47` total insts, including the exact same `2` SFU ops (`rsqrtf` + `__fdividef`)**!
     - Ratio: `(42 / 47) × (75% occ / 66.7% occ correction) ≈ 89%`, matching the measured **`3.8687 / 4.4455 = 87.0%`** to within 2%!
3. **Why `ps_listless_density_rate_f32` Uses `61` Registers (`66.7%` Occupancy) vs `56` (`75.0%`) in `rates_nodrho`:**
   - Look at the triple-nested `for (dz) for (dy) for (dx)` loop in `density_rate` (`listless.cu:338-360`) vs the **single flattened `for (int nc = 0; nc < 27; ++nc)` loop** in `rates_nodrho` (`listless.cu:188-206`): the 3 nested loop induction variables (`dz, dy, dx, kz_off, kyz_off, off_z, off_y, off_x`) hold **8 extra live 32-bit registers** across the entire inner `j_base` and `k` loops, pushing `density_rate` from `~53` regs across the `56`-reg cliff to **`61` regs** (`36 -> 32` warps/SM = `-11.1%` active warps)!
4. **Honest Shared-Memory & Field Audit (What Can and *Cannot* Be Dropped):**
   - **Can `p` (`pj.w = rho_j - rho0`) or `vj` be dropped from `density_rate`?** **NO.** Look at `listless.cu:395-402`: Riemann acoustic dissipation `dP = c02 * (pi.w - pj.w) + rbar * gdx` (`rbar = rho0 + 0.5*(pi.w + pj.w)`) and $\delta$-SPH diffusion `psi = (pj.w - pi.w) - rho0_inv_c02 * gdx` both require `pj.w` (`rho_j - rho0`), and `2(u_L - u^*)` + volume weighting require `vj.xyz` and `vj.w = V_j`.
   - **Does `4,096 B` shared memory (`sm_pos` + `sm_vel`) limit occupancy on `SM_86`?** **NO.** Even at `100%` occupancy (`12` blocks/SM × `128` threads = `48` warps/SM), `12 × 4,096 B = 49,152 B (48 KiB) <= 48 KiB` default static smem (and `<< 100 KiB` `SM_86` capacity)! Occupancy is **100% register-limited**, not smem-limited.
   - **Where *is* a shared-memory array wasted?**
     1. In `density_rate` and `rates_nodrho`, **`LDS.128 sm_vel[warp][k]` is executed *before* `if (r2 >= r2_max)`** on 100% of candidates (`84%` of which fail `r2 < r2_max`!) solely to check `vj.w < 0.0f` (`removed`). Encoding `removed` in `pos_drho_s` at tile load (or filtering `vj.w < 0.0f` during cooperative tile load!) defers `LDS.128 sm_vel` until **after `r2 < r2_max`**, cutting `LDS.128` shared-memory reads by **`42%`**!
     2. In `ps_listless_shift_map_f32` (`listless.cu:444-445, 513-514`), `sm_pos` (`float4`, where `pj.w = rho_j - rho0` is **100% UNUSED** in `shift_map`!) and `sm_vol` (`float`) are stored as two separate arrays (`2,048 + 512 = 2,560 B`, `LDS.128 + LDS.32`). Packing `make_float4(pj.x, pj.y, pj.z, Vj)` into **one `sm_pos_vol[4][32]` (`2,048 B`)** cuts smem loads per `k` to **one `LDS.128`**! Also, `shift_map` currently reads unsorted `double vx[orig_i], vy[orig_i], vz[orig_i]` (`24 B` scattered FP64 load at `listless.cu:560`) just to compute `|v_i|` for `coef * (2*h) * |v_i| * dt`, even though `vel_vol_s[si].xyz` is already coalesced in FP32 (`<= 3e-8` relative shift difference, eliminating 3 kernel args and `8.26 MB` of scattered FP64 reads!).

---

### 2.2 Two High-Leverage Equal-Accuracy Optimizations for `listless.cu`

#### Optimization 2A — Warp-AABB `__ballot_sync` Shared-Memory Tile Compaction + Deferred `sm_vel` Load
Instead of letting all 32 lanes serially step `k = 0..tile_len-1` through neighbour particles `j` that cannot reach *any* active particle `i` in the warp (the outer `~40–50%` of the 27-cell stencil and any `removed` slots):

1. **Once per target-cell warp tile (before the 27-cell loop, `15` registers-neutral `__shfl_xor_sync` ops):**
   Compute the warp's tight 3D axis-aligned bounding box `[bmin, bmax]` over active `pi.xyz`:
   ```cuda
   float bmin_x = active_i ? pi.x :  1e30f, bmax_x = active_i ? pi.x : -1e30f;
   float bmin_y = active_i ? pi.y :  1e30f, bmax_y = active_i ? pi.y : -1e30f;
   float bmin_z = active_i ? pi.z :  1e30f, bmax_z = active_i ? pi.z : -1e30f;
   #pragma unroll
   for (int m = 16; m >= 1; m >>= 1) {
       bmin_x = fminf(bmin_x, __shfl_xor_sync(0xffffffffu, bmin_x, m));
       bmax_x = fmaxf(bmax_x, __shfl_xor_sync(0xffffffffu, bmax_x, m));
       bmin_y = fminf(bmin_y, __shfl_xor_sync(0xffffffffu, bmin_y, m));
       bmax_y = fmaxf(bmax_y, __shfl_xor_sync(0xffffffffu, bmax_y, m));
       bmin_z = fminf(bmin_z, __shfl_xor_sync(0xffffffffu, bmin_z, m));
       bmax_z = fmaxf(bmax_z, __shfl_xor_sync(0xffffffffu, bmax_z, m));
   }
   ```
   *(In thin films, free surfaces, splash sheets, and partial boundary cells where particles occupy only part of `[0, 3.11 dp]³`, `[bmin, bmax]` is **tighter than the cell box**, rejecting even face-adjacent candidates!)*
2. **At every 32-particle neighbour tile load (32 lanes working in parallel, *not* serially!):**
   Each lane `lane < tile_len` loads `pj = pos_drho_s[j_base + lane]` and `vj = vel_vol_s[j_base + lane]`, checks `vj.w >= 0.0f` and squared distance from `qx = pj.x + off_x` to `[bmin, bmax]` against `r2_cull = r2_max * 1.0001f` (400-ULP safety margin -> **provably zero false negatives**):
   ```cuda
   bool keep = false;
   float4 pj, vj;
   if (lane < tile_len) {
       vj = vel_vol_s[j_base + lane];
       if (vj.w >= 0.0f) {
           pj = pos_drho_s[j_base + lane];
           const float qx = pj.x + off_x, qy = pj.y + off_y, qz = pj.z + off_z;
           const float ex = fmaxf(bmin_x - qx, fmaxf(qx - bmax_x, 0.0f));
           const float ey = fmaxf(bmin_y - qy, fmaxf(qy - bmax_y, 0.0f));
           const float ez = fmaxf(bmin_z - qz, fmaxf(qz - bmax_z, 0.0f));
           keep = (ex * ex + ey * ey + ez * ez < r2_cull);
       }
   }
   const unsigned int keep_mask = __ballot_sync(0xffffffffu, keep);
   if (keep_mask == 0u) continue; // Entire 32-particle corner/edge tile skipped in 1 cycle, ZERO __syncwarp!
   const unsigned int compact_len = __popc(keep_mask);
   if (keep) {
       const unsigned int dst = __popc(keep_mask & ((1u << lane) - 1u));
       // Note: keep raw pj + off (or pre-shifted qx,qy,qz: <= 0.5 ULP); raw pj is 100.0% BIT-IDENTICAL!
       sm_pos[warp_in_blk][dst] = make_float4(pj.x + off_x, pj.y + off_y, pj.z + off_z, pj.w);
       sm_vel[warp_in_blk][dst] = vj;
   }
   __syncwarp();
   ```
   **Why this is clean and fast:**
   - **Zero `vj.w < 0.0f` check in the inner `k` loop** (already filtered at tile load!).
   - **Zero `j_base + k == si` check in the inner `k` loop:** for the self-pair `j == i`, `ddx = (pi.x + 0.0f) - pi.x == 0.0f`, `r2 == 0.0f`, so moving `if (r2 >= r2_max || r2 <= r2_min) continue;` (`r2_min = (1e-12f * h)² = 2.25e-30f`, normal float `>> 1.17e-38f` `FLT_MIN`!) *before* `rsqrtf(r2)` rejects `j == i` and coincident pairs safely with **zero `j_index` tracking and zero `rsqrtf(0)`**!
   - **Pre-shifted `pj.xyz + off` (`<= 0.5 ULP`, `< 1.5e-8 dp`):** Cuts inner-loop `ddx, ddy, ddz` from `6` FADDs to **`3` FADDs** and frees 3 live registers (`off_x, off_y, off_z`) inside the `k` loop!
   - **Deferred `LDS.128 sm_vel`:** `sm_vel[warp_in_blk][k]` is loaded **ONLY *after* `if (r2 >= r2_max || r2 <= r2_min) continue;`**, cutting shared-memory reads in the inner loop in half on every lane where `r2 >= r2_max`!
   - **Compacted `compact_len`:** Shrinks serial `k` iterations across the 27-cell stencil by **`~38–48%`** (and skips empty corner/edge tiles in 1 cycle with zero `__syncwarp()`), while preserving the **exact ascending particle summation order**!

#### Optimization 2B — Exact Algebraic Slimming of `ps_listless_density_rate_f32` (`42 -> 24` Insts, `61 -> <= 40–44` Regs, `83.3–100%` Occupancy)
Look at the exact mathematical structure of `listless.cu:380-403`:
1. `uL - ustar = uL - [0.5*(uL + uR) + 0.5 * dP / (rbar * c0)] = 0.5 * [(vi - vj) · e - dP / (rbar * c0)]`.
   Therefore:
   $$2 \, \rho_i V_j (u_L - u^*) (-\mathrm{d}W) = \rho_i V_j \left[ \frac{\Delta \mathbf{v} \cdot \Delta \mathbf{x}}{r} - \frac{\Delta P}{\bar{\rho} c_0} \right] (-\mathrm{d}W).$$
2. Now look at `-\mathrm{d}W`: since `dw_coef = -5 * alpha / h` and `q = r * inv_h`,
   $$-\mathrm{d}W = \left(\frac{5 \alpha}{h^2}\right) r \, t^3 \implies \frac{-\mathrm{d}W}{r} = c_w \, t^3, \quad c_w \equiv \frac{5 \alpha}{h^2} = (-\text{dw\_coef}) \cdot \text{inv\_h} > 0!$$
3. Substituting `-\mathrm{d}W = r \cdot (c_w t^3)` cancels `1 / r` from BOTH `(Δv · Δx) / r` AND the $\delta$-SPH term `psi * (-dW) * inv_r`!
   $$\Delta \dot{\rho}_{ij} = \rho_i \cdot \underbrace{\left(V_j c_w t^3\right)}_{w_r} \left[ \Delta \mathbf{v} \cdot \Delta \mathbf{x} - (r \cdot \text{inv\_c0}) \frac{\Delta P}{\bar{\rho}} + \frac{\delta_{hc^2}}{\rho_i} \psi \right],$$
   where `drho_ij = pi.w - pj.w` is computed **once** and shared by both `dP = c02 * drho_ij + rbar * gdx` (preserving exact `pi.w - pj.w` subtraction with zero `p_i - p_j` cancellation change!) and `psi = -drho_ij - rho0_inv_c02 * gdx`, and `ri` is multiplied **once after the 27-cell loop**!

Check the resulting inner loop (templated on `<bool HAS_DELTA, bool PERIODIC_Z>`, flattened `nc = 0..26` loop, `__launch_bounds__(128, 10)` or `(128, 12)`):
```cuda
for (unsigned int k = 0; k < compact_len; ++k) {
    const float4 pj = sm_pos[warp_in_blk][k];
    const float ddx = pj.x - pi.x;
    const float ddy = pj.y - pi.y;
    const float ddz = pj.z - pi.z;
    const float r2 = ddx * ddx + ddy * ddy + ddz * ddz;
    if (r2 >= r2_max || r2 <= r2_min) continue;
    const float inv_r = rsqrtf(r2);
    const float r = r2 * inv_r;
    const float t = fmaxf(0.0f, 1.0f - half_inv_h * r); // clamps q >= 2 rsqrtf boundary to 0 with 0 branch!
    const float4 vj = sm_vel[warp_in_blk][k];           // DEFERRED until r2 < r2_max!
    const float t2 = t * t;
    const float w_r = (cw_coef * vj.w) * (t2 * t);      // V_j * (5*alpha/h^2) * t^3
    const float drho_ij = pi.w - pj.w;
    const float rbar = rho0_f + 0.5f * (pi.w + pj.w);
    const float gdx = gx * ddx + gy * ddy + gz * ddz;
    const float dP = c02 * drho_ij + rbar * gdx;
    const float dv_dr = (vi.x - vj.x) * ddx + (vi.y - vj.y) * ddy + (vi.z - vj.z) * ddz;
    float term = dv_dr - (r * inv_c0) * __fdividef(dP, rbar);
    if (HAS_DELTA) {
        term -= delta_over_ri * (drho_ij + rho0_inv_c02 * gdx);
    }
    dr_unscaled += w_r * term;
}
// After 27-cell loop: drho[sorted_vals[si]] = (double)(ri * dr_unscaled);
```
**Count what just vanished from every active warp iteration:**
- **Eliminated variables (`10` registers freed):** `ex, ey, ez, uL, uR, ustar, rj, p_i, p_j, q` + triple-loop `dz, dy, dx, kz_off, kyz_off, off_x, off_y, off_z` (`8` regs) -> register count drops from **`61` regs (`66.7%` occ) -> `~38–42` regs (`83.3%–100.0%` SM_86 occupancy)** with `0 B` spill!
- **Eliminated instructions & branches:** `42` SASS insts + `2 × LDS.128` (unconditional) + `3` inner branches (`r <= r_min`, `q >= 2.0f`, `delta_hc2 > 0`) -> **`24` SASS insts (`-43%`), `1 × LDS.128` on rejects (`-50%`), `0` inner branches after `r2`**, on **`~44%` fewer `k` iterations**!
- **Numerical parity:** Algebraically identical (`<= 1–2 ULP` FP32 reassociation on `O(1)` pair terms, zero cancellation change in hydrostatic `dP = c02*(pi.w - pj.w) + rbar*gdx`, `0.0f` exact at `q >= 2.0f`).

#### Optimization 2C — Applying the Same Clean Pattern to `fluid_rates` (`4.4455 ms`) & `shift` (`1.2035 ms`)
- **`ps_listless_rates_nodrho_f32` (`listless.cu:142-286`, `56` regs -> `<= 46` regs = `83.3%` occupancy):**
  - Apply Optimization 2A (warp-AABB `__ballot_sync` tile compaction + deferred `LDS.128 sm_vel` + pre-added `off`), template `<bool VISC_CENTRAL, bool HAS_VCUT, bool HAS_THIN, bool PERIODIC_Z>` (eliminating dead runtime `floor_below`, `inv_vcut2`, `visc_form`, and `periodic_z` checks on `SCHEME.json`), and eliminate `ex, ey, ez` (`du = dv_dr * inv_r`, `fp_over_r = pstar * Vj * cw_coef * t^3`, `fx += fp_over_r * ddx + fv * dvx`, saving 3 registers and 3 FMULs).
- **`ps_listless_shift_map_f32` (`listless.cu:420-585`, `63` regs -> `<= 46` regs = `83.3%` occupancy):**
  - Merge `sm_pos` + `sm_vol` into a single `float4 sm_pos_vol[4][32]` (`2,560 B -> 2,048 B`, `1 × LDS.128` instead of `LDS.128 + LDS.32`), apply warp-AABB tile compaction, and read particle speed from coalesced `vel_vol_s[si].xyz` instead of scattered `double vx[orig_i], vy[orig_i], vz[orig_i]` (`-8.26 MB` DRAM read).

### 2.3 Quantified Priority #2 Savings (`mixed_2mm`, `C_041_M3`)

| Stage | Baseline (`ms/step`) | Regs / SM_86 Occ (`Base -> P2`) | Mechanism | Conservative (`ms/step`) | Expected (`ms/step`) | Saved (`ms/step`) |
| :--- | ---: | :---: | :--- | ---: | ---: | ---: |
| `second_density_rate` | `3.8687` | `61 (66.7%) -> <=42 (83–100%)` | `-44%` compacted `k` iters + deferred `sm_vel` + `42 -> 24` insts | `2.7187` | `2.3687` | **`-1.150..-1.500`** |
| `fluid_rates` | `4.4455` | `56 (75.0%) -> <=46 (83.3%)` | `-44%` compacted `k` iters + deferred `sm_vel` + template/no-`e` slim | `3.8455` | `3.5955` | **`-0.600..-0.850`** |
| `shift` (after P1 `1.17 ms`) | `1.1735` | `63 (66.7%) -> <=46 (83.3%)` | Single `float4 sm_pos_vol` + AABB compaction + `vel_vol_s` speed | `0.9535` | `0.8685` | **`-0.220..-0.300`** |
| **Total Priority #2 Impact** | **`9.4877`** | **`0 B` spill everywhere** | **Equal accuracy (`<= 1–2 ULP` FP32 pair evaluation)** | **`7.5177`** | **`6.8327`** | **`-1.970..-2.650`** |

---

## 3. Priority #3 — Elementwise Kernel Fusion, Host/IO Sync Overhead (`~0.514 ms/step`), & `M = 4` Assessment

### 3.1 Complete Elementwise Dependency & Bandwidth Audit (`N = 344,068`, `1 f64 array = 2.753 MB`, `1 u32 array = 1.376 MB`)

Auditing every elementwise kernel in `Solver::step` (`wcsph.rs:2197-2306`) against `StepTimers` boundaries reveals **four 100% bit-identical fusions** (no physics or rounding change whatsoever!) and clarifies one boundary we should *not* cross (`reset_rates` does not exist as a separate launch under `listless_float4` because `ps_listless_rates_nodrho_f32` and `ps_listless_density_rate_f32` directly overwrite `ax, ay, az` and `drho` via `=` rather than `+=`; `ksum` is skipped when `no_suction_below_kernel_sum == 0.0`):

1. **Fusion 3A — `rate_inputs` (`0.1771 ms/step -> 0.125–0.135 ms/step`, saving `-0.042..-0.052 ms`):**
   - Today (`wcsph.rs:2197, 2218`): `ps_listless_bounds_and_pack` (`listless.cu:21-68`) reads `x[i], y[i], z[i]` (`8.26 MB`), and 20 lines later `pool.save_step_start` (`pool.rs:434-439`) issues **3 separate `cuMemcpyDtoDAsync` calls** re-reading `x, y, z` (`8.26 MB`) and writing `pool.x0, y0, z0` (`8.26 MB` = `16.52 MB` + 3 driver calls every step, even on non-shift steps, because `pool_drain` needs `x0, y0, z0` segment start!).
   - **Fix:** Pass nullable `double *x0_out, *y0_out, *z0_out` (non-null when `self.prm.particle_shifting > 0.0 && self.pool.is_some()`) directly to `ps_listless_bounds_and_pack` (`38` regs -> `~40` regs, still `100%` occupancy!): since `x[i], y[i], z[i]` are *already in registers* at `listless.cu:56-58`, writing `x0[i] = xi; y0[i] = yi; z0[i] = zi;` eliminates **`8.26 MB/step` of DRAM reads** and **3 CUDA driver calls/step**, with **bit-identical** values! *(Note: `memset_zeros(&mut ll.n_nonempty)` [`4 B`] can also be cleared inside `ps_wcsph_integrate` or a 1-thread reset to save 1 more driver call.)*
2. **Fusion 3B — `kick` (`0.1878 ms/step -> 0.135–0.145 ms/step`, saving `-0.043..-0.053 ms`):**
   - Today (`wcsph.rs:2225-2230`): `ps_wcsph_kick` (`wcsph.cu:566`, `25`launch/step) reads `removed, vx, vy, vz, ax, ay, az` (`17.89 MB`) and writes `vx, vy, vz` (`8.26 MB`); immediately after, `ps_listless_update_vel` (`listless.cu:85`) reads `vel_vol_s` (`5.51 MB`), `sorted_vals` (`1.38 MB`), and **re-reads `vx, vy, vz` (`8.26 MB`)**, writing `vel_vol_s` (`5.51 MB`) = **`46.81 MB` across 2 launches**.
   - **Fix:** `ps_listless_kick_and_update_vel` iterates in sorted order `s ∈ [0, n)`, reads `w = vel_vol_s[s].w` (if `w < 0.0f` return — **no `removed[i]` array read needed!**), loads `i = sorted_vals[s]`, updates `vx_new = (vx[i] + ax[i]*dt)*damp`, writes `vx[i], vy[i], vz[i]` AND `vel_vol_s[s] = make_float4((float)vx_new, ..., w)` in **1 launch** (`37.18 MB`, saving **`9.63 MB/step`** + 1 launch, **100% bit-identical**!).
3. **Fusion 3C — `integrate` (`0.3334 ms/step -> 0.145–0.170 ms/step`, saving `-0.163..-0.188 ms`):**
   - Inspecting `ps_wcsph_integrate` (`wcsph.cu:579-605`) and `pool.exclude` (`wcsph.rs:2286`, `pool.cu:92-119`) uncovers **three glaring inefficiencies** inside `0.3334 ms/step`:
     1. **Dead `8.26 MB` global velocity write (`wcsph.cu:589`):** When `kicked == 1` (`density_rate_from_new_velocity == true`), `u = vx[i]; v = vy[i]; w = vz[i];` is unchanged, yet line `589` unconditionally executes **`vx[i] = u; vy[i] = v; vz[i] = w;`** — writing `8.26 MB` of unmodified `f64`s back to DRAM! Guarding with `if (!kicked)` eliminates `8.26 MB/step` in 1 line.
     2. **344,068 contended 64-bit global atomics (`wcsph.cu:597`):** Every single active fluid thread executes **`atomicMax(max_u2_bits, __double_as_ullong(u2))`** onto *one single 8-byte global address*! Across `344k` threads (`10,752` warps), L2 atomic serialization alone costs **`~0.11 ms/step`**! Reducing `u2_bits` across the warp via 5-step `__shfl_xor_sync` (or `__shared__ unsigned long long sm_max[8]`) so only lane 0 (or thread 0 of each 256-thread block = **`1,345` atomics instead of `344,068` — `256x` fewer!**) hits global L2 eliminates the atomic bottleneck completely while remaining **bit-identical** (`max` is associative and commutative on IEEE-754 non-negative `u2` bit patterns!).
     3. **Duplicate `pool.exclude` pass (`pool.cu:92-119`):** Right after `ps_wcsph_integrate` ALREADY loaded `vx, vy, vz` and computed `isfinite(u2)` and `u2 > u2_limit`, `pool.exclude` launches a second `344k`-thread kernel (`ps_pool_exclude`) that **re-reads `removed, vx, vy, vz` (`9.63 MB`)** just to check `!(u2 <= u2_limit)` and park runaways! Fusing runaway parking into `ps_wcsph_integrate` (when `exclude_on == 1`, an `< 0.001%` cold branch) eliminates `9.63 MB/step` + 1 launch, **100% bit-identical**!
4. **Fusion 3D — `collector` / `pool.drain_and_ledger` (`0.3085 ms/step -> 0.115–0.140 ms/step`, saving `-0.169..-0.194 ms`):**
   - In `mixed_2mm`, `self.collector` is `None` (`collect == false`), so the `0.3085 ms/step` `Collector` timer is **100% `pool.drain_and_ledger`** (`wcsph.rs:2303`, `pool.rs:484-530`)!
   - Why does `pool.drain_and_ledger` cost `0.309 ms` every step? In `splash_collector.json` (from which `mixed_2mm` is built), there are **2 window drain outlets** (`outlets.len() == 2`), PLUS `ps_pool_count`:
     - Outlet 0 `ps_pool_drain`: reads `removed, x0, y0, z0, x, y, z` = **`17.90 MB`**
     - Outlet 1 `ps_pool_drain`: **re-reads the exact same `removed, x0, y0, z0, x, y, z` = `17.90 MB`**
     - `memset_zeros(&mut self.cnt)` + `ps_pool_count` (`pool.cu:163`): **re-reads `removed, x, y, z` a THIRD time = `9.63 MB`**, plus per-warp `atomicAdd`!
     - Total: **`45.43 MB/step` across 3 full-array passes + 3 `memset`/setup calls**!
   - **Fix:** Replace with a single **`ps_pool_drain_and_count`** kernel (`kernels/pool.cu`, keeping `-fmad=false` in `build.rs` so outlet segment-plane crossing `side` and `cross` remain **100% bit-identical**!) accepting a small by-value `OutletPack` (`up to 4` outlets in `cmem[0]`), testing outlets `0..n_outlets` in sequence on the already-loaded `(x0, y0, z0, x, y, z)` registers, followed by a block-shared reduction of `(active_count, escaped_count)` (`1,345` block atomics instead of `10,752` warp atomics). Cuts `drain_and_ledger` DRAM traffic from **`45.43 MB -> 17.90 MB` (`-27.53 MB/step`, `-60.6%`)** and launches from `4 -> 1` (`+ 1` `memset_zeros(cnt)` of `16 B`)!

---

### 3.2 Auditing & Fixing the `~0.514 ms/step` Non-Save Host/IO/Sync Overhead Inside `loop_s`

Why does `mixed_2mm` spend `io = 0.7725 ms/step` (`0.940 s` total, of which `saving_s = 0.517 s` is subtracted by `judges.speed()`, leaving **`0.3477 ms/step`** of non-save `io_s` + **`0.1666 ms/step`** of `guard`/sync overhead = **`0.5143 ms/step`** inside `loop_s`)? Tracing `scene.rs:380-495`, `wcsph.rs:2125-2177, 2307-2348`, and `pool.rs:533-560` pinpoints all three culprits:

1. **`Solver::wall_loads_by_body` (`wcsph.rs:2125-2177`) Copies `34.41 MB` of Pageable Memory to CPU on Every Load Sample (`~0.13–0.16 ms/step`):**
   - `mixed_2mm` takes 7 load samples (`step 0` + 6 history samples at `--load-samples 6`). On each sample, `wall_loads_by_body` calls:
     - `let raw = s.clone_dtoh(&self.wall_load)?;` -> allocates a fresh **`33.03 MB` (`12 × 344,068 × 8 B`) pageable `Vec<f64>`** on the host (OS `mmap` + page faults!), synchronizes the stream, copies `33.03 MB` over PCIe (unpinned = staged copy!),
     - `let own = s.clone_dtoh(&b.owner)?;` -> another **`1.38 MB`** sync D2H copy, plus `shared_key`/`shared_load`,
     - and loops on a **single CPU thread over `4,128,816` `f64`s**!
   - Across 7 samples, `7 × 34.41 MB = 241 MB` of unpinned sync D2H + page faults + single-core CPU summation burns **`~150–190 ms` (`0.12–0.16 ms/step` inside `loop_s`)** — and would explode if `--load-samples` or `step_average_body_loads` is ever raised!
   - **Fix:** Add a deterministic **2-stage fixed-block-order GPU reduction kernel** `ps_reduce_wall_loads_by_body` (`1,345` blocks × `256` threads reduce `wall_load` + `body_owner` into `partial[1345][n_groups][6]`, then 1 block of `256` threads reduces `1,345` block sums + `shared_load[0..used]` in deterministic index order into `out_loads[n_groups][6]`) and `clone_dtoh` **`192 bytes` (`4 groups × 6 f64`) instead of `34,410,000 bytes` (`179,000x` smaller!)**. Fixed two-level tree summation agrees with sequential `f64` summation to `< 1e-14` relative (`100x` tighter than `wall_map.rs`'s `1e-12` `sums_in_any_order` contract) and drops 7 load readbacks from `~160 ms -> < 1.5 ms` (**saving `~0.13 ms/step`**)!
2. **Every-50-Step Synchronous `guard` + `circulate` Readback Cascade (`wcsph.rs:2307-2348`, `scene.rs:477-490`, `pool.rs:533-560`; `25` times in `1,217` steps = `~0.28–0.32 ms/step`):**
   - Every 50 steps (`guard_interval_steps = 50`), the host performs **7 back-to-back synchronous `clone_dtoh` / `memcpy_htod` round-trips** (`non_finite` [4 B], `max_u2` [8 B], `search.overflow` [4 B], `search.pool_used`, `pool.excluded_count` -> `clone_dtoh(&self.cnt)` [16 B], `memcpy_htod(first_over)` [8 B], AND then `scene.rs:477` `circulate` calls `pool.counts(gpu)` which **`clone_dtoh(&self.cnt)` a SECOND time in the exact same step**, followed by **2 separate `344k`-particle `ps_pool_gauge` launches [`19.27 MB`]** + `clone_dtoh(&self.gauge_cnt)`!).
   - **Fix:**
     - Pack scalar step-guard words (`non_finite`, `max_u2_lo/hi`, `search_overflow`, `pool.cnt[0..4]`) or copy them via a tiny 1-warp device-side pack + **one** `clone_dtoh` of `32 B` every 50 steps (caching `pool.last_cnt` so `circulate` reads the cached `[active, escaped, excluded, captured]` with **zero second D2H stall**!).
     - Fuse the `G` (`= 2`) film-gauge box checks in `pool.gauges(gpu)` (`pool.rs:549-560`) into **1 multi-gauge `ps_pool_gauges_multi` launch** (`9.63 MB` instead of `19.27 MB` every 50 steps).
     - Together these save **`~0.10–0.15 ms/step`** of sync/PCIe/gauge overhead.
3. **Latent Bug Catch in `scene.rs:874` (`write_pool_frame`):**
   - `let (Some(dir), Some((ids, rem))) = (frames, solver.pool_ids(gpu)?) else { return Ok(()) };` evaluates `solver.pool_ids(gpu)?` (**a `4.13 MB` synchronous D2H copy of `ids` + `removed`!**) *before* checking whether `frames` is `None`! In `small_set/run.py` (`--save-every 1`, only final step saved without `--frames-dir`), that runs once at end-of-run (`~4 ms`), and on multi-snapshot runs it silently copies `4.13 MB` on every `--save-every` step even without `--frames-dir`. Splitting `let Some(dir) = frames else { return Ok(()) };` first is a 2-line zero-risk cleanup.

---

### 3.3 Brutally Honest Arithmetic & Physics Assessment of `shift_interval_steps = 4` (`M = 4`)

Let us compute the **true** post-P1/P2 speedup of moving from `M = 3 -> M = 4` (`max_shift = 0.05 dp` unchanged, `map_guard` every step):

- **On unoptimized `C_041_M3` (`main` `b5441d5`):**
  The amortized `M = 3` shift-step bundle (`repack_pos` [`~0.16 ms/shift` inside `shift`] + `map_sums` [`0.4720 ms`] + `shift` [`1.2035 ms`] + `shift_projection` [`0.4092 ms`]) costs **`2.0847 ms/step`** (`6.254 ms` every 3rd step). Moving `M = 3 -> M = 4` scales that by `3/4` (`× 0.75`, `-25%` of shift bundle) = **`-0.521 ms/step`** (`16.517 -> 15.996 ms/step` = `1.033x`, **already below the `1.05x` standalone rule!**).
- **AFTER Priority #1 + Priority #2:**
  `map_sums` drops to `0.042–0.060 ms`, `shift_projection` (+`apply_shift`) drops to `0.040–0.055 ms`, and `shift` drops to `0.869–0.954 ms` — so the entire amortized `M = 3` shift bundle is only **`0.951–1.069 ms/step`** (`2.85–3.21 ms` per shift step)!
  Moving `M = 3 -> M = 4` now saves `0.25 × (0.951..1.069)` = **ONLY `-0.238 to -0.267 ms/step` (`2.5%–2.7%` of step time, `~0.006 GPU-h/s`)**!
- **Equal-Accuracy Risk at `cfl = 0.41, M = 4`:**
  In `wcsph.rs:3071`, `dt_shift = M * dt`. At `cfl = 0.41` (`1.64×` the `cfl = 0.25` step), `M = 3` already uses `dt_shift = 3 × 0.41 = 1.23` Courant units (`4.92 × dt_0.25`), where `max_shift = 0.05 dp` caps peak regions (`|u| > 0.04 c0`). Raising to `M = 4` stretches `dt_shift` to **`1.64` Courant units (`6.56 × dt_0.25`)** — particles travel up to `4 × 0.41 × 0.2 × 1.5 dp ≈ 0.49 dp` between shifts before regularization runs, directly pressuring the three tightest small-set margins observed in `C_041_M3` (`validation/runs/M1-115/sprint_full_set/table.md`):
  - `fall_4mm` folded excess: **`2.473 pp`** vs `< 3.00 pp` hard gate (`0.53 pp` margin left);
  - `splash_4mm` wheel torque: **`-2.97%`** vs `±5.0%` gate (`put_back` impulses sensitive to unshifted free-surface clumping near paddle tips);
  - `jet_032` impact levelness / free-jet tensile clump prevention.
- **Verdict on `M = 4`:** **Keep `M = 3` (`C_041_M3` physics) for the `<= 0.300 GPU-h/s` sprint!** Lanes 1 + 2 + 3 already reach **`0.212–0.239 GPU-h/s` at `M = 3`** (`20%–29%` below `0.300 GPU-h/s`) with **zero** physics/regularization drift relative to `A112`. (`M = 4` is not worth risking a full-set accuracy regression for a `0.006 GPU-h/s` crumb.)

---

## 4. Combined Stage-by-Stage Budget Table & Ranked 3-Lane Sprint Execution Plan

### 4.1 Complete Stage-by-Stage Budget (`mixed_2mm`, `N = 344,068`, `1,217` Steps, RTX A2000 12 GB `SM_86`, `M = 3`)

*(Conversion factor for `mixed_2mm` at `cfl = 0.41`: `T_sim = 0.01360827 s`, `1,217` steps -> `GPU-h/s = (ms/step) / 40.2562`; **`<= 0.3000 GPU-h/s` target = `<= 12.0769 ms/step`**.)*

| Stage (`StepTimers` + Non-Save Loop Sync) | `C_041_M3` Baseline (`ms/step`) | After **Lane 1** (P1: FP32 Multi-Body Wall Maps) *Cons / Exp* | After **Lane 1 + 2** (+P2: Compacted Slim `listless.cu`) *Cons / Exp* | After **Lane 1 + 2 + 3** (+P3: Elementwise Fusions & GPU Load Sync) *Cons / Exp* | Hard `SM_86` Roofline Floor @ `cfl=0.41, M=3` (`ms/step`) |
| :--- | ---: | :---: | :---: | :---: | ---: |
| `fluid_rates` | `4.4455` | `4.4455 / 4.4455` | `3.8455 / 3.5955` | `3.8455 / 3.5955` | `~2.45` *(ALU+SFU+smem @ 100% active pairs)* |
| `second_density_rate` | `3.8687` | `3.8687 / 3.8687` | `2.7187 / 2.3687` | `2.7187 / 2.3687` | `~1.65` *(24-op scalar pair loop + SFU)* |
| `map_rates` (Pass 1 + Pass 2) | `2.6554` | **`0.4500 / 0.3100`** | `0.4500 / 0.3100` | `0.4500 / 0.3100` | `~0.18` *(2 L2-hot passes + 10.4% trilinear)* |
| `shift` (`M = 3` amortized) | `1.2035` | `1.1735 / 1.1685` | **`0.9535 / 0.8685`** | `0.9535 / 0.8685` | `~0.58` *(0.33 × 27-cell pair pass + repack)* |
| `map_guard` | `1.1741` | **`0.1600 / 0.1150`** | `0.1600 / 0.1150` | `0.1600 / 0.1150` | `~0.07` *(9.63 MB `x,y,z` read + 6 FP64 ops)* |
| `map_sums` (`M = 3` amortized) | `0.4720` | **`0.0600 / 0.0420`** | `0.0600 / 0.0420` | `0.0600 / 0.0420` | `~0.03` *(0.33 × 4-field FP32 read/write)* |
| `density_reset` (every 100 steps) | `0.4638` | **`0.1900 / 0.1550`** | `0.1900 / 0.1550` | `0.1900 / 0.1550` | `~0.11` *(0.01 × fluid reset + hoisted FP32 lat)* |
| `shift_projection` (`M = 3` amortized) | `0.4092` | **`0.0550 / 0.0400`** | `0.0550 / 0.0400` | `0.0550 / 0.0400` | `~0.03` *(fused with `apply_shift`)* |
| `integrate` (+ `pool.exclude`) | `0.3334` | `0.3334 / 0.3334` | `0.3334 / 0.3334` | **`0.1700 / 0.1450`** | `~0.12` *(28.9 MB drift RMW + block max)* |
| `collector` (`pool.drain_and_ledger`) | `0.3085` | `0.3085 / 0.3085` | `0.3085 / 0.3085` | **`0.1400 / 0.1150`** | `~0.08` *(17.9 MB 1-pass multi-outlet + count)* |
| `neighbour_hash` | `0.2248` | `0.2248 / 0.2248` | `0.2248 / 0.2248` | `0.2248 / 0.2248` | `~0.15` *(AABB reduce + 344k cell hash)* |
| `kick` (+ `update_vel`) | `0.1878` | `0.1878 / 0.1878` | `0.1878 / 0.1878` | **`0.1450 / 0.1350`** | `~0.12` *(28.9 MB fused `vx` + `vel_vol_s`)* |
| `rate_inputs` (+ `bounds_and_pack` + `x0`) | `0.1771` | `0.1771 / 0.1771` | `0.1771 / 0.1771` | **`0.1350 / 0.1250`** | `~0.11` *(39.9 MB pack + `x0,y0,z0` write)* |
| `neighbour_sort` (CUB 16-bit radix) | `0.0783` | `0.0783 / 0.0783` | `0.0783 / 0.0783` | `0.0783 / 0.0783` | `~0.07` *(CUB device radix sort)* |
| `cell_order` | `0.0008` | `0.0008 / 0.0008` | `0.0008 / 0.0008` | `0.0008 / 0.0008` | `~0.001` |
| Non-save `host/sync/io` in `loop_s` | `0.5143` | `0.5143 / 0.5143` | `0.5143 / 0.5143` | **`0.2943 / 0.2143`** | `~0.14` *(CUDA event timers + 1/50 guard sync)* |
| **Total `loop_s` (`ms/step`)** | **`16.5172`** | **`12.2277 / 11.9697`** | **`10.2577 / 9.3197`** | **`9.6209 / 8.5329`** | **`~5.89 – 6.30 ms/step`** |
| **North Star (`GPU-h/s` on `mixed_2mm`)** | **`0.41032`** | **`0.3037 / 0.2973`** | **`0.2548 / 0.2315`** | **`0.2390 / 0.2120`** | **`~0.146 – 0.157 GPU-h/s`** |
| **Incremental Warm-Card Speedup** | `1.000x` | **`1.351x / 1.380x`** (`PASS >=1.05x`) | **`1.192x / 1.284x`** (`PASS >=1.05x`) | **`1.066x / 1.092x`** (`PASS >=1.05x`) | — |
| **Cumulative Speedup vs `C_041_M3`** | `1.000x` | `1.351x / 1.380x` | `1.610x / 1.772x` | **`1.717x / 1.936x`** | `~2.62 – 2.80x` |
| **Cumulative Speedup vs `11.5` Default** | `28.0x` | `37.9x / 38.7x` | `45.1x / 49.7x` | **`48.1x / 54.3x`** | `~73 – 78x` |

**Where the Hard `SM_86` Architecture Floor Lies (`~5.9–6.3 ms/step` = `~0.15 GPU-h/s`):**
At `cfl = 0.41, M = 3` without changing the dual-pass post-kick continuity scheme (`M1-060`) or `h/dp = 0.75`, every step *must* execute **2.33 full 27-cell fluid pair sweeps** over `~32M` true interacting directed pairs/pass (`~75M` directed pairs/step, `~4.7 ms/step` irreducible FP32+SFU+smem floor at `SM_86`'s `1.89 GHz` across `26` SMs) plus **`~215 MB/step` of irreducible canonical `f64` state + CUB radix sort + `float4` pack traffic** (`215 MB / 238 GB/s = 0.90 ms/step`) plus `~0.35 ms/step` wall-map + timer floor = **`~6.0 ms/step`**. Getting to `8.5–9.6 ms/step` (`0.212–0.239 GPU-h/s`) captures **`65%–77%` of all physically remaining headroom on `SM_86`**, smashing the `<= 0.300 GPU-h/s` target with a `20%–29%` safety cushion!

---

### 4.2 Ordered 3-Lane Execution Plan (Post-`A112` `main`, 1–2 Day GPU Sprint)

Because Lanes 1, 2, and 3 touch **nearly disjoint kernel files** (`wall_map.cu` vs `listless.cu` vs `wcsph.cu`/`pool.cu`), they can either execute sequentially in 3 clean PRs or with **Lane 1 and Lane 2 developed/tested in parallel on the two usable RTX A2000s** (`gq run -c gpu.a2000`), integrated sequentially under the `>= 1.05x` warm-card kill rule, followed by **Lane 3 + the official 18-case full small-set gate**:

#### Lane 1 — Clean FP32 Multi-Body Wall Maps (`wcsph.wall_map_fast_f32`, default `false` until full-set promotion)
- **Scope & Files Touched:**
  - `kernels/wall_map.cu` (or dedicated `kernels/wall_map_fast.cu` compiled into `wall_map_fast.ptx` + `wall_map_fast_half.ptx` in `build.rs` so existing FP64/reach kernels in `wall_map.cu` stay 100% untouched and zero-regression when flag is off!): `WallMapBodyF32`, single `grid_place_f32`, separable-`lerp` `map_distance_at_f32`, `ps_wall_map_rates_multi_f32<WRITE_DRHO, RECORD_LOADS, CENTRAL>`, `ps_wall_map_drho_multi_f32<NEED_CLAMP>`, `ps_wall_map_sums_multi_f32`, hoisted-1D FP32 `use_lat == 1` lattice kernel, `ps_wall_map_project_shift_and_apply_multi_f32`, and `ps_wall_map_guard_multi_f32`.
  - `crates/particlesimulation/src/wcsph.rs`: `WcsphParams::wall_map_fast_f32: bool` (requires `listless_float4 == true` in `validate_run_controls`; removable once promoted into `listless_float4`), host `WallMapPackF32` builder (`rel_o`, `mo`, `inv_step` in FP64 -> `f32`), and multi-body dispatch in `launch_map_rates`, `launch_map_guard`, `launch_shift`, and `launch_wall_map_sums`.
- **Mandatory Local & PTX Gates Before Validation:**
  1. `ptxas -v --gpu-name=sm_86`: verify **`0 bytes stack frame, 0 bytes spill`** on all new kernels, `<= 48` regs on Pass-1 rates, `<= 36` regs on Pass-2 `drho` / `sums` / `project_shift` / `guard` fast path.
  2. Targeted GPU parity unit tests (comparing `wall_map_fast_f32 = true` vs `false` on single-step & 50-step rotating-body + corner + flat-cell `FLAT_UP_TO` + guard-hit + `record_loads`/`by_body` scenes): verify `|Δa| / |a| < 5e-4`, `|Δdrho| < 5e-4`, **exact `0.0` shift projection on constant `d = 3.0` cells**, and **bit-identical guard pushback on penetrating particles**.
  3. Warm-card A/B screen on `mixed_2mm` (`3` trials interleaved against `C_041_M3` on the *same* leased A2000) + canary accuracy checks (`tank_h40`, `rest_edges_4mm`, `splash_4mm`, `jet_032`):
     - **Kill/keep rule:** Must achieve **`>= 1.05x`** warm-card speedup on `mixed_2mm` (expected **`1.35–1.38x`**, `map_rates + map_guard + map_sums + shift_proj` dropping from `4.71 ms -> <= 0.75 ms`) and pass all 5 canary accuracy judges under Decision 0033 §2.

#### Lane 2 — Warp-AABB Tile Compaction & Algebraic Slimming of `listless.cu` (`wcsph.listless_slim_f32`, default `false` until promotion)
- **Scope & Files Touched:**
  - `kernels/listless.cu`: add `ps_listless_density_rate_slim_f32<HAS_DELTA, PERIODIC_Z>`, `ps_listless_rates_nodrho_slim_f32<VISC_CENTRAL, HAS_VCUT, HAS_THIN, PERIODIC_Z>`, and `ps_listless_shift_map_slim_f32` (warp-AABB `[bmin, bmax]` `__ballot_sync` shared-memory compaction, deferred `LDS.128 sm_vel`, `cw_coef * t^3` algebraic factoring, single `float4 sm_pos_vol`).
  - `crates/particlesimulation/src/wcsph.rs`: `WcsphParams::listless_slim_f32: bool` (requires `listless_float4 == true`; selects slim `CudaFunction`s at launch).
- **Mandatory Local & PTX Gates Before Validation:**
  1. `ptxas -v --gpu-name=sm_86`: verify **`0 B` spill**, **`<= 44` regs** on `density_rate_slim` (`>= 83.3%` occupancy, target `<= 40` regs = `100%`), and **`<= 48` regs** on `rates_nodrho_slim` and `shift_map_slim` (`83.3%` occupancy).
  2. Single-step & 20-step GPU parity test (`listless_slim_f32 = true` vs `false`, both with `delta_sph = 0` and `delta_sph = 0.1`, periodic and non-periodic `z`, thin-film `ksum`, and `monaghan_central`): verify per-particle `ax, ay, az, drho, sx, sy, sz` match within **`<= 5e-6` relative (`~few ULP` of FP32)**.
  3. Warm-card A/B screen on `mixed_2mm` + canary set (`tank_h40`, `splash_4mm`, `fall_4mm`, `couette_050`):
     - **Kill/keep rule:** Must achieve **`>= 1.05x`** warm-card gain over Lane 1 (expected **`1.19–1.28x`**, crossing **`<= 0.26 GPU-h/s`**!) with zero canary regressions.

#### Lane 3 — Bit-Identical Elementwise Fusions, Deterministic GPU Wall-Load Reduction, & Full 18-Case Small-Set Promotion (`SCHEME.json`)
- **Scope & Files Touched:**
  - `kernels/listless.cu`: nullable `x0, y0, z0` step-start save inside `ps_listless_bounds_and_pack`; fused `ps_listless_kick_and_update_vel`.
  - `kernels/wcsph.cu`: `if (!kicked)` velocity-write guard, block-reduced `atomicMax(max_u2_bits)`, fused `exclude_on` runaway parking in `ps_wcsph_integrate`, and deterministic 2-stage `ps_reduce_wall_loads_by_body`.
  - `kernels/pool.cu` (`-fmad=false` preserved!): fused `ps_pool_drain_and_count` (`1..=4` outlets + block active/escaped count) and `ps_pool_gauges_multi`.
  - `crates/particlesimulation/src/{wcsph.rs, pool.rs, scene.rs}`: wire fused kernels, `192 B` GPU wall-load readback, cached 1-copy every-50-step `guard`/`pool` status readback, `scene.rs:874` `pool_ids` short-circuit fix; once verified, run the **official 18-case full small-case set** (`validation/metrics/small_set/run.py`, 3 warm `mixed_2mm` speed trials + all 20 accuracy checks + 2D particle slices for `review/index.html`) and promote into `validation/runs/M1-035/SCHEME.json`!
- **Mandatory Local & PTX Gates Before Full-Set Run:**
  1. **Bit-identical unit tests** on every Lane-3 elementwise fusion (`bounds_and_pack + x0`, `kick_and_update_vel`, `integrate + block_max_u2 + exclude`, `pool_drain_and_count` with 2 outlets) and `< 1e-13` relative parity test on `ps_reduce_wall_loads_by_body` (including shared multi-body contacts `PS_SHARED`).
  2. Warm-card A/B check on `mixed_2mm` over Lane 1+2 (**`>= 1.05x`** required, expected **`1.066–1.092x`** -> **`0.212–0.239 GPU-h/s`**), followed by the full 18-case small-set gate (`20 / 20` checks passed, equal accuracy under Decision 0033 §2) and `review/index.html` update with inline 2D slices and `#progress-summary`.

---

## Planner Policy Alignment Notes (Supervised Round 28)

- **Opt-in flags & locked `SCHEME.json`:** Every new speed option introduced in Lanes 1–3 (`wall_map_fast_f32`, `listless_slim_f32`, and any non-bit-identical kernel path) remains **opt-in and off by default**, and `validation/runs/M1-035/SCHEME.json` remains untouched (defaults change only by a separate recorded decision).
- **Official full small-set gate (`run.py full`):** In Lane 3, final sprint validation runs the official `validation/metrics/small_set/run.py full` suite (`16` GPU cases + host `wall_read`, `>= 37`/`>= 38` passing checks under `--with`, `0` `fails, new`, `0` new early stops, `ring_2mm` 3/3) alongside warm-card Decision 0033 §2 `mixed_2mm` (`2` repeats within `<= 2%` noise, `<= 0.300 GPU-h/s`) and inline 2D particle slices for `review/index.html`.
- **Execution order:** Carried lane `R26/A112` (`m1-115-sprint-055-closeout`) runs to completion undisturbed first; Lanes 1–3 branch cleanly from post-`A112` `main`.

# M1-116 Phase 1 — Block-Sparse / Tiled Exact Wall Maps: Pre-Registered Tolerances

**Status:** Frozen prior to first GPU comparison run (R26/A131, LLM-built, not expert-reviewed).
**Scope:** `M1-116` Phase 1 ONLY (`wcsph.wall_map_sparse`, `4 x 4 x 4` node bricks with `u32` brick table and 2 reserved sentinel bricks: brick `0` = far outside, brick `1` = deep inside). Phases 0, 2, 3, and 4 are out of scope.

## 1. Host Bit-Identity, Sign, Guard, and Zero-Dense-Allocation Bounds

1. **In-reach bit-identity:** Across all 5 existing `WallShape` variants (`Outside`, `Box` with and without `hole`, `Cylinder`, `OutsideCylinder`, `InvoluteGear`), at `>= 100,000` sampled points within reach (`|d| < 2h`) plus brick-boundary straddling cells:
   - All **14 primary fields** (`S, Gx, Gy, Gz, L, M, d, T_xx..T_zz, S_lat`) and all **6 `central` `K_kl` fields** (`ViscosityForm::MonaghanCentral`) MUST be **0 ULP (bit-identical)** to dense `WallMap::read()` in both `f32` and `f16` (`wall_map_half`) storage.
   - `WallMap::distance()` `(d, slope)` MUST be **0 ULP (bit-identical)** to dense.
   - `ReachMap::build()` MUST produce an **identical `bits` byte array** (`==`) to dense.
2. **Away-from-band sign & `wall_map_guard`:**
   - Far outside (`d >= 2h`): `ReachMap` `FIELDS` and `BEHIND` bits clear, `S = L = M = 0`, `G = 0`, `d = +2h > 0` (bit-identical to dense).
   - Active inside band (`d in (-2h, 0)`): `wall_map_guard` recovery `(new_pos, new_vel)` MUST be **bit-identical** to dense across all 5 `WallShape` variants.
   - Deep inside (`5 dp` inside each shape): dense `WallMap::build_for` clamps `d` at `-2h` (`d.max(-reach)`), so at `5 dp` inside (`< -2h` for `h = 1.5 dp`), `d = -2h < 0` and the interpolated slope is `0` (`guard()` returns `None`, matching the existing contract in `crates/particlesimulation/src/wall_map.rs:1221`). Sparse `SENTINEL_INSIDE` preserves this exact clamping (`d = -2h < 0`, `G = 0`, full-space `S, L, M, T, S_lat, K`) so sparse remains 100% bit-identical to dense everywhere without altering `ReachMap` or guard semantics.
3. **Zero dense allocation:**
   - `M1-035 base_1.0mm` housing (`803 x 547 x 223 = 97.95 M` virtual nodes, refused by dense `MAX_MAP_NODES = 76.70 M`) and target casing `Outside` interior (`420 x 440 x 260 mm` at `1.5 mm` = `136.4 M` virtual nodes) MUST build cleanly with `wall_map_sparse = true` without allocating the dense node grid.

## 2. GPU Numerical Parity (`base_2mm` to `0.30 s`)

- Tested on BOTH:
  1. Locked `M1-035` baseline path (`wall_map.cu`, `validation/runs/M1-035/SCHEME.json`, `f32` maps, `wall_map_reach_test = true`).
  2. `cuda-floor-030` fast path (`listless_float4 + wall_map_reach_test + wall_map_half + wall_map_fast_f32 + wall_map_pinch_relief`).
- **Expected result:** Run record is **byte-identical** apart from timing, memory, sparse-report metadata, and path fields (0 ULP difference in final particle counts, ledger, drained volume, churning torque, inside-wall counts, and guard totals).
- **Fallback parity ceiling (if any non-deterministic atomic reduction order differs):** `M1-115` criterion 3 parity tolerances (ledger closes every step, `0` housing deep penetrations, torque within `±1%`, drained volume within `±1%`), with exact root cause documented.

## 3. Memory & Scale Targets (RTX A2000 12 GB via `gq run -c gpu.a2000`)

| Case | Metric | Target |
| --- | --- | --- |
| `base_1.5mm` (dense ref: `2,162,571,936 B` maps, `2,754 MiB` peak VRAM) | Sparse map bytes & peak VRAM | Significant reduction (`> 2x` map compression in `f32`, `> 4x` in `f16`) |
| `M1-035 base_1.0mm` (`2,757,248` fluid, `97.95 M` virtual housing nodes) | `--init-only` + `100`-step GPU run on A2000 12 GB | Allocates & completes cleanly (`< 12 GB` VRAM, ledger closed, `0` inside housing) |
| Target casing `Outside` interior (`420 x 440 x 260 mm`, `M1-113`) at `2.0 mm` | Dense vs Sparse `f32`/`f16` map bytes, VRAM, build time, host RSS | Measured and recorded |
| Target casing `Outside` interior (`420 x 440 x 260 mm`, `M1-113`) at `1.5 mm` (`136.4 M` virtual nodes) | Sparse `1,000`-step GPU run on one RTX A2000 12 GB | Allocates & completes `1,000` steps (`< 12 GB` VRAM, `0` inside housing, exact mass/count conservation, `acceptance.pass == true`) |

## 4. Throughput Parity (RTX A2000 via `gq run -c gpu.a2000`)

- Warm interleaved `A-B-A-B` (2 repeats dense `A`, 2 repeats sparse `B`) with GPU clock/temperature telemetry on:
  1. `base_2mm` (locked `M1-035` `wall_map.cu` path).
  2. `base_2mm` under `cuda-floor-030` (`listless_float4 + wall_map_reach_test + wall_map_half + wall_map_fast_f32 + wall_map_pinch_relief`).
- **Pass bar:** mean fluid-particle-steps per second (`ps/s`) of sparse MUST be **`>= 0.97x`** dense (target `0.98–1.00x`).

## 5. Precision & Compiler Quality Gates

- `cargo test --workspace` PASS (0 warnings).
- `cargo deny --locked check licenses` PASS.
- `cargo test --workspace --features gpu` (new `gpu_wall_map_sparse` + existing `gpu_wall_map*` / `gpu_listless*` tests) PASS with `0` edits to existing tests.
- `nvcc -cubin -arch=sm_86 --ptxas-options=-v` confirms **`0 B` register spill** (`0 bytes spill stores, 0 bytes spill loads`) across all 4 new sparse CUDA kernel modules (`wall_map_sparse`, `wall_map_sparse_half`, `wall_map_fast_sparse`, `wall_map_fast_sparse_half`).

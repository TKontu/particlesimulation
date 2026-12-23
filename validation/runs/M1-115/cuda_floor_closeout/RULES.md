# Pre-Committed Validation Rules — M1-115 CUDA Kernel-Floor Sprint Lane 3 & Official `<= 0.300 GPU-h/s` Close-Out (R26/A115)

**Authorship & status:** LLM-built (R26/A115), not expert-reviewed. Committed before any GPU validation runs.

## 1. Objective & Scope

Validate Priority #3 bit-identical elementwise fusions (`ps_listless_bounds_and_pack` + `x0/y0/z0`, `ps_listless_kick_and_update_vel`, `ps_wcsph_integrate` dead-write guard + block `max_u2` reduction + fused `ps_wcsph_integrate_exclude`, `ps_pool_drain_and_count`, `ps_pool_gauges_multi`), deterministic 2-stage `<= 240 B` GPU `wall_loads_by_body` reduction (`ps_reduce_wall_loads_stage1`/`stage2`), batched 50-step `ps_pack_guard_status` + cached `LedgerState`, and `scene.rs` `pool_ids` short-circuit (keeping `kernels/{wall_map,wall_map_fast,listless_slim}.cu`, `validation/metrics/small_set/cases.json`, `validation/runs/M1-035/SCHEME.json`, and all solver defaults 100% untouched), and execute the official Decision 0033 §2 full small-case set (`run.py full`) close-out gate for `cuda-floor-sprint-030` on RTX A2000 12 GB (`gq run -c gpu.a2000 -c cpu:4`, never paused GPU 3, never RTX 3090). Raw outputs live outside git at `/work/particlesimulation-data/validation/runs/M1-115/cuda_floor_closeout/run1`.

## 2. PTX Register & Spill Gate (`ptxas -v --gpu-name=sm_86`)

Compiled `listless.ptx`, `wcsph.ptx`, and `pool.ptx` must satisfy:
- **0 bytes stack frame, 0 bytes spill stores, 0 bytes spill loads** on every new/modified kernel:
  - `listless.ptx`: `ps_listless_bounds_and_pack`, `ps_listless_kick_and_update_vel`
  - `wcsph.ptx`: `ps_wcsph_integrate`, `ps_wcsph_integrate_exclude`, `ps_reduce_wall_loads_stage1`, `ps_reduce_wall_loads_stage2`, `ps_pack_guard_status`
  - `pool.ptx`: `ps_pool_drain_and_count`, `ps_pool_gauges_multi`
- Existing `listless.cu` pair kernels (`ps_listless_rates_nodrho_f32`, `ps_listless_rates_f32`, `ps_listless_density_rate_f32`, `ps_listless_shift_map_f32`) stay **`<= 64` registers** and `0 B` spill.

## 3. Stage 1 — Warm-Card Interleaved `mixed_2mm` (`13.609 ms`, RTX A2000 12 GB)

Run inside ONE warm-card RTX A2000 lease (1500-step discarded warm-up from `base_2mm_3s.bin`), comparing clean release binaries built from `base_7ee2564` (`git archive 7ee2564`, Lane 2 baseline) vs Lane 3 `HEAD`:
- **Primary pair (`A` = `base_7ee2564` vs `B` = Lane 3 `HEAD`, interleaved `A1 -> B1 -> A2 -> B2`):**
  - Both run `C_041_M3` + merged M1-118 foundation cures + `wall_map_fast_f32` + `listless_slim_f32`.
- **Secondary pair (`A_plain` = `base_7ee2564` vs `B_plain` = Lane 3 `HEAD`, interleaved `Ap1 -> Bp1 -> Ap2 -> Bp2` on the same warm lease):**
  - Both run `C_041_M2` + `wall_map_fast_f32` + `listless_slim_f32` (no M1-118 cures).

**Pre-committed Stage 1 gates (primary pair `A` vs `B`):**
- Incremental warm-card speedup: `mean(A) / mean(B) >= 1.05x` (Decision 0033 §8)
- **North Star milestone:** `mean(B) <= 0.3000 GPU-h/s` (Decision 0033 `cuda-floor-sprint-030` target)
- Repeat noise `<= 2.0%` on both `A` and `B`
- `|Δtorque| <= 0.05%` vs `mean(A)` (mean and each repeat — bit-identical elementwise fusions + `< 1e-13` `f64` GPU load reduction)
- `VRAM <= 1200 MiB`, `runaways <= 1`, `ledger_closes == true`, `program_checks == true`
- Full per-stage breakdown (`integrate`, `collector`, `kick`, `rate_inputs`, `io`, etc.) recorded for both `A` and `B`.

## 4. Stage 2 — Official Decision 0033 §2 Full Small-Case Set Close-Out (`validation/metrics/small_set/run.py full`, `1` s `apps.csv` polling)

- **Stage 2a (Primary CUDA Kernel-Floor Stack: `C_041_M3` + merged M1-118 foundation cures + `wall_map_fast_f32` + `listless_slim_f32` + Lane 3 fusions):**
  - `--with reorder_every=1000 wall_map_reach_test wall_map_half shift_single_precision listless_float4 wall_map_fast_f32 listless_slim_f32 cfl=0.41 shift_interval_steps=3 wall_map_corner_convex_only riemann_dissipation_gravity_gate`
  - `passing_checks >= 38` (`passes + passes, was failing >= 38`)
  - `0` `fails, new`
  - `0` new early stops (`film_roll >= 0.43 s`, `film_thin >= 0.79 s`, `0` refused/missing)
  - `ring_2mm = 3/3` (`0` `cannot be told` on `ring_2mm`)
  - `tank_h40 = 3/3` (`<= 9.9 mm/s`, `<= 2.0%` pressure error, `none_lost == true`)
  - `rest_edges_4mm` PASS (`sump_scatter < 100 Pa`)
  - Transparently tabulate any `fails, known and worse` (confirming each is a `scatter = 0` known M1-118 failure under FP32/f16 rounding).
- **Stage 2b (Secondary Plain-Locked Stack: `C_041_M2` + `wall_map_fast_f32` + `listless_slim_f32` + Lane 3 fusions, NO M1-118 cures — informational comparison):**
  - `--with reorder_every=1000 wall_map_reach_test wall_map_half shift_single_precision listless_float4 wall_map_fast_f32 listless_slim_f32 cfl=0.41 shift_interval_steps=2`
  - Record exact passing count, `fails, new`, `ring_2mm`, and `film_roll`/`film_thin`.

## 5. Pre-Committed Verdicts

- **`pass_cuda_floor_030`:** PTX gate passes (`0 B` spill, `<= 64` regs on `listless.cu` pair kernels) AND Stage 1 passes ALL gates (`>= 1.05x` incremental gain AND `<= 0.3000 GPU-h/s` AND `|Δtorque| <= 0.05%` + noise/VRAM/runaways/ledger/checks) AND Stage 2a official `run.py full` passes ALL gates (`>= 38` passing, `0` `fails, new`, `0` new early stops, `ring_2mm = 3/3`, `tank_h40 = 3/3`, `rest_edges_4mm` PASS).
- **`pass_full_set_sub_105`:** PTX gate passes, `mean(B) <= 0.3000 GPU-h/s` AND `|Δtorque| <= 0.05%` + noise/VRAM/runaways/ledger/checks pass, Stage 2a official `run.py full` passes ALL gates, ONLY incremental `mean(A) / mean(B) < 1.05x` (honestly surfacing Decision 0033 §8 for planner review).
- **`failed`:** Otherwise (report exact failing gate transparently; never loosen limits).

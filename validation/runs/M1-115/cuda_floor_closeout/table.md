# M1-115 CUDA Kernel-Floor Sprint Lane 3 Close-Out — Detailed Results Table (R26/A115)

**Authorship:** LLM-built (R26/A115), not expert-reviewed. **Verdict:** `pass_full_set_sub_105`.

## 1. PTX Register & Spill Gate (`ptxas -v --gpu-name=sm_86`)

| PTX | Kernel | Registers | Stack (B) | Spill Stores (B) | Spill Loads (B) |
| --- | --- | ---: | ---: | ---: | ---: |
| `listless.ptx` | `ps_listless_bounds_and_pack` | 38 | 0 | 0 | 0 |
| `listless.ptx` | `ps_listless_density_rate_f32` | 61 | 0 | 0 | 0 |
| `listless.ptx` | `ps_listless_kick_and_update_vel` | 26 | 0 | 0 | 0 |
| `listless.ptx` | `ps_listless_rates_f32` | 64 | 0 | 0 | 0 |
| `listless.ptx` | `ps_listless_rates_nodrho_f32` | 56 | 0 | 0 | 0 |
| `listless.ptx` | `ps_listless_shift_map_f32` | 63 | 0 | 0 | 0 |
| `wcsph.ptx` | `ps_pack_guard_status` | 22 | 0 | 0 | 0 |
| `pool.ptx` | `ps_pool_drain_and_count` | 57 | 0 | 0 | 0 |
| `pool.ptx` | `ps_pool_gauges_multi` | 27 | 0 | 0 | 0 |
| `wcsph.ptx` | `ps_reduce_wall_loads_stage1` | 22 | 0 | 0 | 0 |
| `wcsph.ptx` | `ps_reduce_wall_loads_stage2` | 16 | 0 | 0 | 0 |
| `wcsph.ptx` | `ps_wcsph_integrate` | 40 | 0 | 0 | 0 |
| `wcsph.ptx` | `ps_wcsph_integrate_exclude` | 44 | 0 | 0 | 0 |

## 2. Stage 1 — Warm-Card Interleaved `mixed_2mm` (`base_7ee2564` vs Lane 3 `HEAD`)

| Pair | Config | A (`base_7ee2564`) GPU-h/s | B (Lane 3 `HEAD`) GPU-h/s | Speedup `A/B` | Saved (ms/step) | Noise A / B (%) | Δtorque mean / max (%) | VRAM (MiB) | Pass |
| --- | --- | ---: | ---: | ---: | ---: | :---: | :---: | ---: | :---: |
| Primary | C_041_M3 + cures + wm_fast + ll_slim | 0.23417 | 0.22601 | **1.0361x** | +0.3285 | 1.153 / 0.982 | +0.00000 / 0.00000 | 612.0 | `False` |
| Secondary | C_041_M2 plain + wm_fast + ll_slim | 0.24565 | 0.23368 | **1.0512x** | +0.4821 | 0.659 / 0.578 | +0.00000 / 0.00000 | 612.0 | `True` |

### Primary Per-Stage Breakdown (`ms/step`)

| Stage | `base_7ee2564` (A) | Lane 3 `HEAD` (B) | Delta (B - A) |
| --- | ---: | ---: | ---: |
| `fluid_rates` | 3.3669 | 3.4974 | +0.1305 |
| `second_density_rate` | 2.5777 | 2.6542 | +0.0765 |
| `shift` | 0.7453 | 0.7711 | +0.0258 |
| `map_rates` | 0.4608 | 0.4538 | -0.0070 |
| `map_guard` | 0.1871 | 0.1943 | +0.0072 |
| `map_sums` | 0.1255 | 0.1255 | +0.0000 |
| `shift_projection` | 0.0874 | 0.0877 | +0.0003 |
| `density_reset` | 0.2272 | 0.2343 | +0.0071 |
| `integrate` | 0.3462 | 0.1346 | -0.2116 |
| `collector` | 0.3581 | 0.2997 | -0.0584 |
| `neighbour_hash` | 0.2354 | 0.2383 | +0.0029 |
| `kick` | 0.1903 | 0.1572 | -0.0331 |
| `rate_inputs` | 0.1818 | 0.1230 | -0.0588 |
| `neighbour_sort` | 0.0798 | 0.0804 | +0.0006 |
| `cell_order` | 0.0008 | 0.0008 | +0.0000 |
| `io` | 0.7066 | 0.6442 | -0.0624 |
| **Total `loop_s` (`ms/step`)** | **9.4264** | **9.0979** | **-0.3285** |

## 3. Stage 2 — Official `run.py full` Small-Case Set Close-Out

| Run | Stack | Passing Checks | `fails, new` | Early Stops | `ring_2mm` | `tank_h40` | `rest_edges_4mm` | `film_roll` / `film_thin` (s) | Pass |
| --- | --- | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: |
| Stage 2a (Primary) | C_041_M3 + cures + wm_fast + ll_slim + P3 | **39** | 0 | 0 | 3/3 (cbt=0) | 3/3 | `True` | 0.8418 / 1.2054 | `True` |
| Stage 2b (Informational) | C_041_M2 plain + wm_fast + ll_slim + P3 | **37** | 1 | 0 | 3/3 (cbt=0) | 1/3 | `True` | 0.7794 / 1.1049 | `False` |

### Stage 2a `fails, known and worse` (Transparent Tabulation)

| Case | Check | Value | Limit |
| --- | --- | --- | --- |
| `couette_050` | `torque_error_pct` | `37.70764728559155` | `{'at_most': 3}` |
| `dam_5mm` | `later_over_measured` | `1.9698049741550059` | `{'range': [0.9165793929682616, 1.1347756070164015]}` |
| `dam_5mm` | `impulse_88ms_mb_s` | `8.357376616680417` | `{'range': [2.124, 7.672]}` |

### Stage 2b `fails, known and worse` (Transparent Tabulation)

| Case | Check | Value | Limit |
| --- | --- | --- | --- |
| `couette_050` | `torque_error_pct` | `37.70764536897844` | `{'at_most': 3}` |
| `dam_5mm` | `area_peak_mb` | `399.5758` | `{'range': [75.06, 130.98]}` |

### Stage 2b `fails, new`

| Case | Check | Value | Limit |
| --- | --- | --- | --- |
| `tank_h40` | `worst_pressure_error_pct` | `2.253512109949749` | `{'at_most': 2}` |

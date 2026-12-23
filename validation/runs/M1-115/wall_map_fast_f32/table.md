# M1-115 R26/A113 Tables (`wall_map_fast_f32`) — Verdict: `failed`

*LLM-built (R26/A113), not expert-reviewed.*

## PTX Register & Spill Gate (`ptxas -v --gpu-name=sm_86`)

| Module | Kernel | Registers | Stack [B] | Spill Stores [B] | Spill Loads [B] |
| --- | --- | ---: | ---: | ---: | ---: |
| `wall_map_fast.ptx` | `ps_wall_map_drho_multi_f32_clamp` | `56` | `0` | `0` | `0` |
| `wall_map_fast.ptx` | `ps_wall_map_drho_multi_f32_noclamp` | `39` | `0` | `0` | `0` |
| `wall_map_fast.ptx` | `ps_wall_map_guard_multi_f32` | `30` | `0` | `0` | `0` |
| `wall_map_fast.ptx` | `ps_wall_map_guard_pushback_f64` | `138` | `0` | `0` | `0` |
| `wall_map_fast.ptx` | `ps_wall_map_project_shift_and_apply_multi_f32` | `40` | `0` | `0` | `0` |
| `wall_map_fast.ptx` | `ps_wall_map_rates_multi_f32_000` | `48` | `0` | `0` | `0` |
| `wall_map_fast.ptx` | `ps_wall_map_rates_multi_f32_001` | `63` | `0` | `0` | `0` |
| `wall_map_fast.ptx` | `ps_wall_map_rates_multi_f32_010` | `64` | `0` | `0` | `0` |
| `wall_map_fast.ptx` | `ps_wall_map_rates_multi_f32_011` | `72` | `0` | `0` | `0` |
| `wall_map_fast.ptx` | `ps_wall_map_rates_multi_f32_100` | `63` | `0` | `0` | `0` |
| `wall_map_fast.ptx` | `ps_wall_map_rates_multi_f32_101` | `64` | `0` | `0` | `0` |
| `wall_map_fast.ptx` | `ps_wall_map_rates_multi_f32_110` | `72` | `0` | `0` | `0` |
| `wall_map_fast.ptx` | `ps_wall_map_rates_multi_f32_111` | `72` | `0` | `0` | `0` |
| `wall_map_fast.ptx` | `ps_wall_map_sums_lat_f32` | `60` | `0` | `0` | `0` |
| `wall_map_fast.ptx` | `ps_wall_map_sums_multi_f32` | `40` | `0` | `0` | `0` |
| `wall_map_fast_half.ptx` | `ps_wall_map_drho_multi_f32_clamp` | `55` | `0` | `0` | `0` |
| `wall_map_fast_half.ptx` | `ps_wall_map_drho_multi_f32_noclamp` | `38` | `0` | `0` | `0` |
| `wall_map_fast_half.ptx` | `ps_wall_map_guard_multi_f32` | `30` | `0` | `0` | `0` |
| `wall_map_fast_half.ptx` | `ps_wall_map_guard_pushback_f64` | `138` | `0` | `0` | `0` |
| `wall_map_fast_half.ptx` | `ps_wall_map_project_shift_and_apply_multi_f32` | `40` | `0` | `0` | `0` |
| `wall_map_fast_half.ptx` | `ps_wall_map_rates_multi_f32_000` | `47` | `0` | `0` | `0` |
| `wall_map_fast_half.ptx` | `ps_wall_map_rates_multi_f32_001` | `63` | `0` | `0` | `0` |
| `wall_map_fast_half.ptx` | `ps_wall_map_rates_multi_f32_010` | `63` | `0` | `0` | `0` |
| `wall_map_fast_half.ptx` | `ps_wall_map_rates_multi_f32_011` | `72` | `0` | `0` | `0` |
| `wall_map_fast_half.ptx` | `ps_wall_map_rates_multi_f32_100` | `62` | `0` | `0` | `0` |
| `wall_map_fast_half.ptx` | `ps_wall_map_rates_multi_f32_101` | `64` | `0` | `0` | `0` |
| `wall_map_fast_half.ptx` | `ps_wall_map_rates_multi_f32_110` | `68` | `0` | `0` | `0` |
| `wall_map_fast_half.ptx` | `ps_wall_map_rates_multi_f32_111` | `72` | `0` | `0` | `0` |
| `wall_map_fast_half.ptx` | `ps_wall_map_sums_lat_f32` | `62` | `0` | `0` | `0` |
| `wall_map_fast_half.ptx` | `ps_wall_map_sums_multi_f32` | `39` | `0` | `0` | `0` |

## Stage 1 — Warm-Card Interleaved `mixed_2mm` (`13.609 ms`, RTX A2000 12 GB)

| Pair | Baseline GPU-h/s (`off`) | Candidate GPU-h/s (`fast_f32`) | Speedup | Noise A / B [%] | `Δtorque` mean / max [%] | 4 Wall-Map Stages `A -> B` [ms/step] | VRAM [MiB] | Gate |
| --- | ---: | ---: | ---: | --- | --- | --- | ---: | --- |
| Primary (`C_041_M3` + cures) | `0.40694` | **`0.32317`** | **`1.2592x`** | `1.03% / 0.56%` | `+0.009% / 0.009%` | `4.3380 -> 0.8612` | `612.0` | PASS |
| Secondary (`C_041_M2` plain) | `0.43479` | **`0.33535`** | **`1.2965x`** | `0.37% / 0.24%` | `+0.009% / 0.009%` | `5.1446 -> 1.0129` | `612.0` | FAIL |

### Primary Pair (`C_041_M3` + cures) Per-Stage Breakdown (`ms/step`)

| Stage | `A` (`wall_map_fast_f32 = false`) | `B` (`wall_map_fast_f32 = true`) | Delta [ms/step] |
| --- | ---: | ---: | ---: |
| `fluid_rates` | `4.8354` | `5.1055` | `+0.2701` |
| `second_density_rate` | `3.8118` | `4.0361` | `+0.2243` |
| `map_rates` | `2.3166` | `0.4614` | `-1.8552` |
| `map_guard` | `1.1508` | `0.1871` | `-0.9637` |
| `map_sums` | `0.4663` | `0.1254` | `-0.3409` |
| `shift_projection` | `0.4043` | `0.0873` | `-0.3170` |
| `shift` | `1.1907` | `1.2255` | `+0.0348` |
| `density_reset` | `0.4564` | `0.2276` | `-0.2288` |
| `integrate` | `0.3285` | `0.3454` | `+0.0169` |
| `collector` | `0.3030` | `0.3230` | `+0.0200` |
| `neighbour_hash` | `0.2204` | `0.2315` | `+0.0111` |
| `kick` | `0.1880` | `0.1892` | `+0.0012` |
| `rate_inputs` | `0.1760` | `0.1792` | `+0.0032` |
| `neighbour_sort` | `0.0776` | `0.0792` | `+0.0016` |
| `cell_order` | `0.0008` | `0.0008` | `+0.0000` |
| `io` | `0.7609` | `0.7187` | `-0.0422` |
| **4 wall-map subtotal** | **`4.3380`** | **`0.8612`** | **`-3.4768`** |
| **Total `loop_s` (`ms/step`)** | **`16.3811`** | **`13.0091`** | **`-3.3720`** |

## Stage 2 — 8-Case Equal-Accuracy Canary Gate (7/8 PASS)

| Case | Key Metrics | Gate |
| --- | --- | --- |
| `tank_h40` (5 orders, cures) | worst `max_u = 3.6015 mm/s`, `p_err = 0.6535%` | PASS |
| `tank_h40_plain` (`C_041_M2`) | `p_err = 1.6741%`, `none_lost = True` | PASS |
| `rest_edges_4mm` (4 orders) | worst `scatter = 65.26 Pa` | PASS |
| `splash_4mm` | `8/9`, `Δtorque = -6.012%` | FAIL |
| `jet_032` | `F/J = 1.468577`, `clumps = 0.003%`, `behind = 0` | PASS |
| `ring_2mm` | `D_14ms = 0.9083`, `guard = 0`, `in_gap = True` | PASS |
| `fall_4mm` | `folded = 2.315 pp`, `clumps = 0.0%` | PASS |
| `film_roll` / `film_thin` | `0.8418 s` / `1.2054 s` | PASS |

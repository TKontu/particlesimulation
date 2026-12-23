# M1-115 R26/A114 Tables (`listless_slim_f32`) — Verdict: `failed`

*LLM-built (R26/A114), not expert-reviewed.*

## PTX Register & Spill Gate (`ptxas -v --gpu-name=sm_86`)

| Module | Kernel | Registers | Smem [B] | Stack [B] | Spill Stores [B] | Spill Loads [B] |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `listless_slim.ptx` | `ps_listless_density_rate_slim_f32_delta0_np` | `40` | `4320` | `0` | `0` | `0` |
| `listless_slim.ptx` | `ps_listless_density_rate_slim_f32_delta0_pz` | `40` | `4320` | `0` | `0` | `0` |
| `listless_slim.ptx` | `ps_listless_density_rate_slim_f32_delta1_np` | `40` | `4320` | `0` | `0` | `0` |
| `listless_slim.ptx` | `ps_listless_density_rate_slim_f32_delta1_pz` | `40` | `4320` | `0` | `0` | `0` |
| `listless_slim.ptx` | `ps_listless_rates_nodrho_slim_f32_gen_np` | `55` | `4320` | `0` | `0` | `0` |
| `listless_slim.ptx` | `ps_listless_rates_nodrho_slim_f32_gen_pz` | `55` | `4320` | `0` | `0` | `0` |
| `listless_slim.ptx` | `ps_listless_rates_nodrho_slim_f32_m_v0_t0_np` | `48` | `4320` | `0` | `0` | `0` |
| `listless_slim.ptx` | `ps_listless_rates_nodrho_slim_f32_m_v0_t0_pz` | `48` | `4320` | `0` | `0` | `0` |
| `listless_slim.ptx` | `ps_listless_rates_nodrho_slim_f32_m_v1_t0_np` | `48` | `4320` | `0` | `0` | `0` |
| `listless_slim.ptx` | `ps_listless_rates_nodrho_slim_f32_m_v1_t0_pz` | `48` | `4320` | `0` | `0` | `0` |
| `listless_slim.ptx` | `ps_listless_shift_map_slim_f32_np` | `48` | `2208` | `0` | `0` | `0` |
| `listless_slim.ptx` | `ps_listless_shift_map_slim_f32_pz` | `48` | `2208` | `0` | `0` | `0` |

## Stage 1 — Warm-Card Interleaved `mixed_2mm` (`13.609 ms`, RTX A2000 12 GB)

| Pair | Baseline GPU-h/s (`off`) | Candidate GPU-h/s (`slim_f32`) | Speedup | Noise A / B [%] | `Δtorque` mean / max [%] | 3 Fluid-Pair Stages `A -> B` [ms/step] | VRAM [MiB] | Gate |
| --- | ---: | ---: | ---: | --- | --- | --- | ---: | --- |
| Primary (`C_041_M3` + cures + `wm_fast`) | `0.32000` | **`0.23573`** | **`1.3575x`** | `1.61% / 0.90%` | `+0.000% / 0.000%` | `10.1742 -> 6.7519` | `612.0` | PASS |
| Secondary (`C_041_M2` + `wm_fast`) | `0.33347` | **`0.24379`** | **`1.3679x`** | `0.36% / 0.24%` | `+0.000% / 0.000%` | `10.6317 -> 6.9294` | `612.0` | PASS |

### Primary Pair (`C_041_M3` + cures + `wm_fast`) Per-Stage Breakdown (`ms/step`)

| Stage | `A` (`listless_slim_f32 = false`) | `B` (`listless_slim_f32 = true`) | Delta [ms/step] |
| --- | ---: | ---: | ---: |
| `fluid_rates` | `5.0117` | `3.4030` | `-1.6087` |
| `second_density_rate` | `3.9618` | `2.5957` | `-1.3661` |
| `shift` | `1.2007` | `0.7531` | `-0.4476` |
| `map_rates` | `0.4601` | `0.4617` | `+0.0016` |
| `map_guard` | `0.1856` | `0.1882` | `+0.0026` |
| `map_sums` | `0.1249` | `0.1259` | `+0.0010` |
| `shift_projection` | `0.0872` | `0.0876` | `+0.0004` |
| `density_reset` | `0.2241` | `0.2278` | `+0.0037` |
| `integrate` | `0.3403` | `0.3487` | `+0.0084` |
| `collector` | `0.3166` | `0.3267` | `+0.0101` |
| `neighbour_hash` | `0.2274` | `0.2363` | `+0.0089` |
| `kick` | `0.1900` | `0.1895` | `-0.0005` |
| `rate_inputs` | `0.1782` | `0.1822` | `+0.0040` |
| `neighbour_sort` | `0.0783` | `0.0800` | `+0.0017` |
| `cell_order` | `0.0010` | `0.0008` | `-0.0002` |
| `io` | `0.7537` | `0.7255` | `-0.0282` |
| **3 fluid-pair subtotal** | **`10.1742`** | **`6.7519`** | **`-3.4223`** |
| **Total `loop_s` (`ms/step`)** | **`12.8813`** | **`9.4889`** | **`-3.3924`** |

### Secondary Pair (`C_041_M2` + `wm_fast`) Per-Stage Breakdown (`ms/step`)

| Stage | `A` (`listless_slim_f32 = false`) | `B` (`listless_slim_f32 = true`) | Delta [ms/step] |
| --- | ---: | ---: | ---: |
| `fluid_rates` | `4.6971` | `3.0792` | `-1.6179` |
| `second_density_rate` | `4.0607` | `2.6645` | `-1.3962` |
| `shift` | `1.8739` | `1.1858` | `-0.6881` |
| `map_rates` | `0.5051` | `0.5076` | `+0.0025` |
| `map_guard` | `0.1884` | `0.1928` | `+0.0044` |
| `map_sums` | `0.1891` | `0.1912` | `+0.0021` |
| `shift_projection` | `0.1311` | `0.1316` | `+0.0005` |
| `density_reset` | `0.2273` | `0.2317` | `+0.0044` |
| `integrate` | `0.3478` | `0.3554` | `+0.0076` |
| `collector` | `0.3246` | `0.3341` | `+0.0095` |
| `neighbour_hash` | `0.2330` | `0.2424` | `+0.0094` |
| `kick` | `0.1909` | `0.1903` | `-0.0006` |
| `rate_inputs` | `0.1807` | `0.1848` | `+0.0041` |
| `neighbour_sort` | `0.0795` | `0.0816` | `+0.0021` |
| `cell_order` | `0.0008` | `0.0008` | `+0.0000` |
| `io` | `0.7641` | `0.6845` | `-0.0796` |
| **3 fluid-pair subtotal** | **`10.6317`** | **`6.9294`** | **`-3.7023`** |
| **Total `loop_s` (`ms/step`)** | **`13.4238`** | **`9.8133`** | **`-3.6105`** |

## Stage 2 — 8-Case Equal-Accuracy Canary Gate (7/8 PASS)

| Case | Key Metrics | Gate |
| --- | --- | --- |
| `tank_h40` (5 orders, cures) | worst `max_u = 3.3059 mm/s`, `p_err = 0.6518%` | PASS |
| `tank_h40_plain` (`C_041_M2`) | `p_err = 2.2535%`, `none_lost = True` | FAIL |
| `rest_edges_4mm` (4 orders) | worst `scatter = 51.48 Pa` | PASS |
| `splash_4mm` | `9/9`, `Δtorque = -0.1471%` vs on-branch base `0.136 N·m` | PASS |
| `jet_032` | `F/J = 1.466824`, `clumps = 0.0015%`, `behind = 0` | PASS |
| `ring_2mm` | `D_14ms = 0.9083`, `guard = 0`, `in_gap = True` | PASS |
| `fall_4mm` | `folded = 2.422 pp`, `clumps = 0.0%` | PASS |
| `film_roll` / `film_thin` | `0.8418 s` / `1.2054 s` | PASS |

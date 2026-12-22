# Official Decision 0033 §2 2000-Step `mixed_2mm` & Full Small-Set Verification of `listless_float4` (R26/A91)

LLM-built (R26/A91), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md) (committed at `9e05035` before any GPU run). Structured verdict: [result.json](result.json), [table.md](table.md). Raw outputs (> 100 kB) live outside git in `/work/particlesimulation-data/validation/runs/M1-115/listless_full_set/run1` (SHA-256 digests in [result.json](result.json)).

One clean binary built from commit `9e05035cd8a8aba48a34ab39bcf94dac6ef1c2e8` (zero edits under `crates/` or `kernels/`) executed on one dedicated RTX A2000 12 GB (`GPU 4`, `gq` lease `1183a28c6d`, `28m` total for both 2000-step `mixed_2mm` repeats and the entire 16-case full small set; host `wall_read` test under `cpu:4` lease `6daac68890`).

## Headline Result

- **Official Decision 0033 §2–§3 speed target (`<= 1.15 GPU-h/s` on 2000-step `mixed_2mm`):** **PASSED — `0.8776 GPU-h/s`** (`23.7%` below the `1.15 GPU-h/s` target, **`13.1x`** faster than the `11.5 GPU-h/s` default baseline), **`15.973 M ps/s`**, peak VRAM **`610.0 MiB`** (`-608 MiB` / `50%` lower than `1218 MiB` baseline via `listless_float4` + `wall_map_half`), repeat difference **`1.77%`** (`<= 2.0%`), torque **`0.11809 N m`** (`-1.06%` vs accepted `0.11936 N m`, inside `±2%`), `runaways = 1`, `ledger_closes = true`, `program_checks = true`.
- **`wall_map_half` + `listless_float4` compatibility:** **fully compatible.** `run.py check --group full` confirmed that all `14` `exact_wall_map` cases accept `wall_map_reach_test + wall_map_half + shift_single_precision + listless_float4` (with `reorder_every=1000` on `splash_4mm` and `mixed_2mm`); the two wall-particle cases (`drain_n10`, `emitter_n10`) run with `reorder_every=1000 + shift_single_precision` and cleanly turn off the three `exact_wall_map` options.
- **Full small set (`run.py full`, 16 GPU cases + host `wall_read`):**
  - **`37 / 37` passing checks pass (`0` `fails, new`).**
  - **`7` `fails, known`** (including `blob_flight` `worst_place_off_spacings = 1.522 dp` vs known `1.68456402 dp`, `tank_h40` `fastest_mm_s = 45.82 mm/s` vs `295.45 mm/s`, `dam_5mm` `area_peak_mb = 314.75 mb` vs `360.39 mb`).
  - **`0` new early stops:** `film_roll` stopped at `t = 0.7741 s` (later than locked baseline `0.43 s`) and `film_thin` stopped at `t = 1.1062 s` (later than locked baseline `0.79 s`).
- **Pre-committed `RULES.md` literal verdict:** **`fail_accuracy` (`exit 1`)** — **solely** because `5` single-run `known_failures` in `cases.json` have `scatter = 0`, so sub-`1%` FP32/f16 rounding differences trigger `fails, known and worse`:
  1. `couette_050` `torque_error_pct`: `37.70764%` vs `37.70748%` (`+0.00016` pp)
  2. `rest_edges_4mm` `sump_scatter_pa`: `101.02 Pa` vs `100.95 Pa` (`+0.07 Pa`, `+0.07%`)
  3. `dam_5mm` `impulse_88ms_mb_s`: `8.1593` vs `8.13805 mb s` (`+0.26%`)
  4. `jet_032` `force_over_momentum_flux`: `1.6048` vs `1.59885` (`+0.37%`)
  5. `dam_5mm` `later_over_measured`: `1.9041` vs `1.88874` (`+0.81%`)

No limit in `cases.json` and no rule in `RULES.md` was loosened. All `5` cases are pre-existing M1-118 known failures whose locked-scheme scatter was recorded as `0` from a single run.

![2D particle spatial slices of 2000-step mixed_2mm, splash_4mm, dam_5mm, and two_rollers under listless_float4 + wall_map_half](slices_listless_full_set.png)

## 1. Official Decision 0033 §2 Speed Measure (`mixed_2mm`, 2000 Steps)

Resumed from `base_2mm_3s.bin` (`step = 439999`, `t = 2.999993 s`) with `end_time_s = 3.0136`, `--save-every 1`, `reorder_every = 1000`, `wall_map_reach_test`, `wall_map_half`, `shift_single_precision`, and `listless_float4` (`start_options.bin` SHA-256 `07259987d32a68a40c18680acf401944504b6463ca62d8742e9a7b2ba85a5731`).

| repeat | steps | sim time [ms] | loop [s] | M ps/s | GPU-h/s | VRAM [MiB] | clock [MHz] (samples) | torque [N m] | diff vs 0.11936 | runaways | listless |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `R1` | 1996 | 13.609 | 42.62 | 16.115 | **0.8698** | 610.0 | 1483.2 (44, `>=80%`) | 0.11809 | -1.06% | 1 | `listless_float4 (0)` |
| `R2` | 1996 | 13.609 | 43.38 | 15.831 | **0.8855** | 610.0 | 1464.9 (45, `>=80%`) | 0.11809 | -1.06% | 1 | `listless_float4 (0)` |
| **Mean** | **1996** | **13.609** | **43.00** | **15.973** | **0.8776** | **610.0** | **1474.0** | **0.11809** | **-1.06%** | **1** | **repeat diff `1.77%`** |

## 2. Full Small-Set Speed & Parity Highlights

Full 16-case + `wall_read` table is in [table.md](table.md). Key quick-set comparisons against frozen `accepted.json`:

| case | `M ps/s` | vs accepted | peak VRAM [MiB] | key check(s) | word |
| --- | ---: | ---: | ---: | --- | --- |
| `rest_4mm` | 14.162 | `3.24x` | 98 | `sump_scatter_pa = 69.12 Pa` (acc `69.26`), `0` guard uses | `passes` |
| `ring_2mm` | 12.017 | `3.32x` | 34 | `drag_D_14ms = 0.9075` (acc `0.9075`), `deepest = -0.32164 dp` | `passes` |
| `splash_4mm` | 10.631 | `2.80x` | 98 | `torque = 0.141 N m` (acc `0.1447`), `put_back = 0.0675%` (acc `0.0843%`), `0` runaways | `passes` |
| `mixed_2mm` (400-step) | 15.586 | `12.63x` | 610 | `torque = 0.11936 N m` (acc `0.11936`, `0.00%`), `1` runaway | `passes` |
| `blob_flight` | 7.795 | — | 34 | `centre_off = 0.065455 dp` (`passes`), `worst_place_off = 1.522 dp` (`fails, known`, vs `1.68456402 dp`) | `fails, known` |
| `two_rollers` | 10.677 | — | 66 | `torque_diff = 0.0474%`, `bodies_add_up = yes` | `passes` |
| `fall_4mm` | 9.964 | — | 34 | `folded_excess = 1.284 pp`, `clumps = 0%`, `deepest = 2.98e-6 dp` | `passes` |

## 3. Raw Output SHA-256 (`/work/particlesimulation-data/validation/runs/M1-115/listless_full_set/run1`)

- `wall_read.log`: `30b75aa6a8616ac4741a5a677d8e7e49211df5784fa2b030fc87ec7559c14ef5`
- `check_full.log`: `2ed7bd7115ee446f539d438e8d62e2ece8864fbb18b58c685eab4e6de2b505df`
- `mixed_2000/run.json`: `8b75a15b331862082a0a16426d2d43f72066852dbe4133ee7b2ca8bcf799df82`
- `mixed_2000/R1/record.json`: `0e4358cce2af29c3978e3b423f2bd619fdc4647645066c0d69a6415c111cf898`
- `mixed_2000/R2/record.json`: `477e6124ffc3b00a651d092f31e87dfbd5d64d9c74398ee71d6565ffc4fe311f`
- `full_set/run.json`: `83f45b489263e749ecd7423c8dcc0ef8f24cbe25de3d5a04a0bd359e8497dac1`
- `full_set/result.json`: `2ff50435fc397365f2c3d6444be66c6cebcf0058297e6ee9cc00ff7c34167b03`
- `full_set/table.md`: `e85e790c0ad03bc4275756225288497342dd28cda3480cc2cc36e98aed6854c2`

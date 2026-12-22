# Cell-sorted `float4` listless traversal (`M1-115` Tier-1 Step 2): **kept** (`exit 0`)

LLM-built (R26/A86), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md). Host rounding study: [HOST_STUDY.md](HOST_STUDY.md). Structured verdict: [result.json](result.json), [table.md](table.md). Raw outputs (> 100 kB) stay outside git in `/work/particlesimulation-data/validation/runs/M1-115/listless_float4/run1`.

One binary built from commit `c615741` on one RTX A2000 12 GB under `gq` leases (GPU tests on shared A2000, timed + memory + accuracy + 5-order `tank_h40` on one whole A2000).
- **A (baseline):** locked scheme (`validation/runs/M1-035/SCHEME.json`) + `wall_map_reach_test = true` + `shift_single_precision = true`.
- **B (candidate):** **A** + `listless_float4 = true`.
- Both sides run `mixed_2mm`, `fresh_2mm`, and `splash_4mm` with `--reorder-every 1000`.

## Headline result: **kept** (`2.51x–2.52x` faster on `mixed_2mm`, **`0.851 GPU-h/s`**, **`-160 MiB` VRAM**)

| case | A (M ps/s) | B (M ps/s) | `B1/A1`, `B2/A2` | GPU-h/s (`A1 -> B1`) | gate | verdict |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| `mixed_2mm` (3.0 s + 400 steps) | 6.532 | **16.432** | **2.510x, 2.521x** | `2.136 -> 0.851` | both >= 1.50x | **kept** |
| `fresh_2mm` | 6.713 | **15.182** | **2.254x, 2.269x** | `2.079 -> 0.922` | mean >= 0.98x | **kept** |
| `splash_4mm` | 6.146 | **10.689** | **1.738x, 1.741x** | `0.138 -> 0.079` | mean >= 0.98x | **kept** |

- **Decision 0033 target (`<= 1.15 GPU-h/s` on `mixed_2mm`):** beaten by **26%** (`0.851 GPU-h/s`, **13.7x** faster than the `11.65 GPU-h/s` default baseline) with zero scheme/physics changes.
- **Peak device memory (`mixed_2mm`):** `1218.0 MiB -> 1058.0 MiB` (**`-160.0 MiB`**, gate `>= 135 MiB`), `performance.neighbour_lists = {"layout": "listless_float4", "entries": 0, "entries_per_particle": 0, "cell_edge_m": 0.00614166259765625}`.
- **`mixed_2mm` stage breakdown (400 steps, `A1` `20.97 s` -> `B1` `8.35 s`):**
  - `neighbour_list`: `4.516 s -> 0.0009 s` (deleted)
  - `fluid_rates`: `5.250 s -> 1.815 s` (**2.89x** faster; Pass-1 dead-`drho` skipped + zero FP64/`D2F`)
  - `second_density_rate`: `4.066 s -> 1.577 s` (**2.58x** faster)
  - `shift`: `2.447 s -> 1.381 s` (**1.77x** faster)
  - `density_reset`: `0.228 s -> 0.166 s` (**1.37x** faster)
  - `rate_inputs` (incl. `ps_listless_bounds_and_pack`): `0.031 s -> 0.071 s`
  - `kick` (incl. `ps_listless_update_vel`): `0.044 s -> 0.075 s`
- **`ptxas -v --gpu-name=sm_86` (`kernels/listless.cu`):** `0 bytes stack frame`, `0` spill on all 11 kernels (`ps_listless_rates_nodrho_f32`: 58 regs; `ps_listless_rates_f32`: 64 regs; `ps_listless_density_rate_f32`: 62 regs; `ps_listless_shift_map_f32`: 63 regs). Existing `{wcsph,neighbours,wall_map}.cu` files are untouched (byte-for-byte identical PTX when `listless_float4 = false`).
- **GPU tests:** `342 passed, 0 failed, 3 ignored` (`129` GPU-named tests passed, exit `0`, including all 4 new `gpu_listless_*` tests).
- **Accuracy, tolerances, limits, and 5-order `tank_h40`:**
  - `mixed_2mm` torque: `0.11936 vs 0.11936 N m` (`0.00%`, limit `±2%`).
  - `splash_4mm` torque: `0.1446 vs 0.1414 N m` (`-2.2%`, limit `±5%`), put-back `0.0771 vs 0.0747%` (`-0.0024 pp`, limit `±0.1 pp`).
  - `rest_4mm`: `69.25 -> 69.14 Pa` (`< 100 Pa`), `0` housing guard uses.
  - `ring_2mm`: `drag_D_14ms = 0.9075 -> 0.9075`, `deepest = -0.32146 dp`.
  - `blob_flight`: `centre_off_parabola_spacings = 0.06573 -> 0.06546 dp` (`<= 0.1`).
  - `tank_h40` (5 orders, 0..4): all 5/5 B orders keep all `16,000` particles inside and pass `<= 2.0%` pressure error (`1.71%–1.89%`, vs A `1.64%–1.77%`); worst `largest_mm_s` across 5 orders is `679.96 mm/s` on B vs `767.71 mm/s` on A (known `wall_map_corner_exact_normal` failure on both, B strictly better than A + `20.4 mm/s`).

## Raw output SHA-256 (`/work/particlesimulation-data/validation/runs/M1-115/listless_float4/run1`)

- `result.json`: `ebb0f3e35be218e599c3ea2de2609792eef850335923d6a7b5672288b0276f14`
- `table.md`: `b98f9871138dd1718c6fdc8d05b2e452faf05f63ee79d3d40f6371f5c4c27790`
- `card.log`: `2e2d0892261438d0c6f5f52de472de84ae3d6e70cf9a6fc70bf3ffbd06363f04`
- `gpu_tests.log`: `bac620460b459df90980eea1c77f4384d98b3d61eefeb069bd1ceba814a34994`
- `run.json`: `506faa6e7ed4806d20ef9bfe917e958769f40ccc0dbf9a9e21922b3ab355763e`

# Cell-sorted `float4` listless traversal: rules of its check on a card

LLM-built (R26/A84), not expert-reviewed. Written and committed before any Step 2 CUDA kernel or check script exists and before any card run. Item: [M1-115](../../../../backlog/items/M1-115.md) Tier-1 Step 2, targeting [decision 0033](../../../../docs/decisions/0033-cost-of-a-trusted-second.md) (`<= 1.15 GPU-h/s` on `mixed_2mm`).

**Nothing has been measured on a card yet.** The question: with opt-in `wcsph.listless_float4` (on top of `exact_wall_map` + `wall_map_reach_test` + `shift_single_precision`), is `mixed_2mm` at least **1.50x** faster than the baseline on one RTX A2000, does device memory drop by at least the deleted pooled neighbour list, and do all accuracy, stability, and tolerance checks pass?

## Prerequisites & option contract

- `wcsph.listless_float4` is **opt-in and off by default**.
- It requires `exact_wall_map = true`, `wall_map_reach_test = true`, `shift_single_precision = true`, and `precision = "f32"`; the solver refuses invalid combinations at startup with a clear error message.
- Canonical particle state (`x, y, z, vx, vy, vz, rho`) stays `f64` on device; saved-state format and resume remain bit-compatible.
- With `wcsph.listless_float4 = false`, no new kernel launch or working-buffer allocation occurs, and existing kernel PTX is unchanged apart from label numbers (verified on the host).

## What is compared

One binary, built once from the head to check.

- **A (baseline):** locked scheme (`validation/runs/M1-035/SCHEME.json`) + `wall_map_reach_test = true` + `shift_single_precision = true`.
- **B (candidate):** **A** + `listless_float4 = true`.
- On both sides:
  - `mixed_2mm`, `fresh_2mm`, and `splash_4mm` run with `--reorder-every 1000` (cell order when needed; the program refuses `--reorder-every` for scenes without a particle pool, so `rest_4mm`, `ring_2mm`, `blob_flight`, and `tank_h40` run without it on both sides).
  - For `mixed_2mm`, which resumes from `base_2mm_3s.bin`, the check writes a copy of the start state with the exact same liquid bits and `listless_float4 = true` in the header case for **B** (and `shift_single_precision = true` + `wall_map_reach_test = true` on both A and B), matching [shift_f32/RULES.md](../shift_f32/RULES.md).

## Order, leases, and early stops

| step | lease | estimate |
| --- | --- | --- |
| build of program, tests and tank tool | `cpu:4` | 25 min |
| case files, start state copies, host PTX/allocation check | none | 3 min |
| all GPU tests, `--no-fail-fast` | `gpu.a2000:1GB cpu:4` (shared card allowed) | 90 min |
| timed + accuracy + memory runs | one whole `gpu.a2000`, `cpu:2`, nothing else on it | 75 min |
| judge | none | 5 min |

- **GPU tests first:** runs start only if every GPU test passes and the new `listless_float4` GPU tests actually executed. If a `listless_float4` test fails, the verdict is **rejected** and the second lease is not taken. If an unrelated test fails, the verdict is **cannot be told**.
- **`mixed_2mm` speed first in the second lease:** if both A/B pairs are valid and both ratios `B1/A1` and `B2/A2` are below **1.50**, the option is **rejected** immediately and the card is released without running the remaining cases.

## The runs

| case | runs | purpose |
| --- | --- | --- |
| `mixed_2mm` | A B A B | primary speed gain (`>= 1.50x`), GPU-h/s toward `1.15`, peak device memory drop, torque tolerance, limits |
| `fresh_2mm`, `splash_4mm` | A B A B each | no speed regression (`>= 0.98x`), torque and put-back tolerances |
| `rest_4mm`, `ring_2mm`, `splash_4mm` | A, B (quick-part saved states) | limits and tolerances |
| `blob_flight` | A, B | free surface with no wall near: `centre_off_parabola_spacings` (`<= 0.1`) carries the word; `worst_place_off_spacings` reported |
| `tank_h40` | A, B in each of **five** memory orders (0, 1, 2, 3, 4) | still water pressure & stability per decision 0033 |

### What `tank_h40` decides

- **Early stop or lost particle:** carries the word in any of the 5 orders (neither occurs on baseline).
- **Pressure error (`worst_pressure_error_pct`, limit `<= 2%`):** broken (**rejected**) if **B** misses the 2% limit in at least two more orders than **A**, or if **B** exceeds 2% and exceeds `max(A)` across the 5 orders by more than `0.15` percentage points. If **B** misses in one more order than **A** without exceeding `max(A) + 0.15` pp, **cannot be told**.
- **Fastest particle (`fastest_mm_s`):** if **A** passes `<= 9.9 mm/s` in all 5 orders, **B** must also pass in all 5 orders; if **A** still hits the known `wall_map_corner_exact_normal` failure (`cases.json` `known_failures`), `fastest_mm_s` is reported for all 5 orders and **B**'s worst of 5 orders must not exceed **A**'s worst of 5 orders plus recorded scatter (`20.4 mm/s`, decision 0033 point 2).

## Memory requirement

`listless_float4` deletes the pooled neighbour list (`list`, `counts`, `offsets`) and adds only the compact per-step `float4` working arrays (`pos_drho_s` + `vel_vol_s` = `32 B/particle`). On `mixed_2mm` (`344,068` slots, `default_pool_entries(1.5) = 128` entries/particle * `4 B` = `168.0 MiB` pool plus ~`2.6 MiB` `counts`/`offsets` ~= `170.6 MiB`, vs `32 B * 344,068` ~= `10.5 MiB` working arrays, net ~`155–160 MiB`):

- **Listless confirmation & peak device memory:** `performance.neighbour_lists` in the run record must report the listless layout (`0` neighbour-list pool entries), and `performance.peak_device_memory_mib` (measured via `cuMemGetInfo`, which has driver/allocator granularity) on `mixed_2mm` must drop by at least **`>= 135 MiB`** relative to **A**.

## The words (verdicts)

Limits, tolerances, and `noise_limit` (`0.02`) are those of [cases.json](../../../metrics/small_set/cases.json) at the time of the run.

**Kept**, if all of the following hold:

1. Every GPU test passed, including the dedicated `listless_float4` tests.
2. `mixed_2mm`: `B1/A1` and `B2/A2` are both **>= 1.50** (and repeat noise on each side `<= 0.02`).
3. `fresh_2mm` and `splash_4mm`: mean of the two pairs is **>= 0.98** (`speed_rule.loss_on_any_case`).
4. `mixed_2mm` reports the listless neighbour layout (`0` pool entries in `performance.neighbour_lists`) and `performance.peak_device_memory_mib` drops by at least **`>= 135 MiB`** relative to **A**.
5. Every parity tolerance holds: `B1` vs `A1`, `B2` vs `A2`, and the quick part (`mixed_2mm` torque within `±2%`, `splash_4mm` torque within `±5%` and put-back within `±0.1` pp).
6. No quick-part limit, nor `blob_flight` `centre_off_parabola_spacings` (`<= 0.1`), misses with **B** while passing with **A**.
7. `tank_h40` passes the 5-order pressure and stability rules above.

**Rejected**, if any criterion above is broken by valid runs (for speed: both `mixed_2mm` pairs `< 1.50`), or if **B** triggers a solver guard (`own stop`: speed guard, non-finite, too many neighbours, pool exhausted) while **A** completes.

**Cannot be told**, if nothing is broken but evidence is incomplete: `mixed_2mm` ratios straddle `1.50`; a run is missing, timed out, or shared the card; repeat noise exceeds `0.02`; clock coverage `< 0.8`; a judged limit fails on **A** as well; recorded cases of **A** and **B** differ in anything other than `listless_float4` (and paths); or **B** produces a bit-identical final state to **A** (indicating the option was a no-op).

**Fault / no word (exit 70):** crash, driver/CUDA error (`cudaError`, `CUDA error`, `no CUDA-capable device`), unreadable record, `saved_states.errors`, wrong step count, or judge error. Faults take precedence over every word and are retried by `--resume`, never counted as a pass.

| exit | meaning |
| ---: | --- |
| 0, 1, 3 | kept, rejected, cannot be told |
| 2 | wrong invocation or output folder exists |
| 4 | wrong checkout, binary, case, or start state |
| 7 | missing lease or wrong GPU |
| 70 | fault: no word |

## Resuming after interruption

`--resume OUT` keeps the build and valid completed runs, moves faulted/missing/noisy/shared attempts to `OUT/attempts`, and repeats only what has no valid answer. A valid run with an unwelcome result is an answer and is never repeated.

## After the word

- **Kept:** record the new `mixed_2mm` GPU-h/s and memory reduction in the project review page (with inline 2D particle slices from saved states) and M1-115; planner decides whether `listless_float4` joins the locked scheme or advances to Step 3 (multi-step / wall-map fusion).
- **Rejected:** remove `listless_float4` option and kernels; keep [HOST_STUDY.md](HOST_STUDY.md) and the card-check record as a negative result.

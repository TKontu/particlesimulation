# M1-118 `tank_h40` Host-Computed Gravity-Scaled Gate — RTX A2000 Validation Summary (R26/A102)

**Authorship & status:** LLM-built (R26/A102), not expert-reviewed. **Zero CUDA kernel edits** (`kernels/wcsph.cu`, `kernels/listless.cu`, `kernels/wall_map.cu`, `validation/metrics/`, and `validation/runs/M1-035/SCHEME.json` are 100% untouched). Pre-committed rules: [RULES.md](RULES.md) (committed at `7d84b88` before any GPU validation run). Complete machine-readable results & per-file raw SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs (`> 100 kB`) live outside git at `/work/particlesimulation-data/validation/runs/M1-118/tank_h40_gravity_gate/run1`.

**Card & leases:** One NVIDIA RTX A2000 12 GB via `gq` (never paused GPU 3, never RTX 3090):
- Targeted GPU tests (`16/16` passed: `gpu_listless_float4` 8/8, `gpu_tank_h40_cure` 8/8): `e34bb710b5` (GPU 2, `gpu.a2000:1GB cpu:4`, 16m).
- Release build (`particlesimulation` + `m1118-still-water`): `07363c45f2` (`cpu:4`, 2m).
- Stage 1 fast screen (`primary`: `tank_h40` ord 0, `rest_edges_4mm` ord 0, `splash_4mm`): `04d846c4f8` (GPU 2, `gpu.a2000 cpu:2`, 5m; peak 0.3 / 12 GB VRAM).
- Stage 2 full foundation verification (`baseline_mixed_2mm_listless` + `primary` full suite): `035e6077a5` (GPU 2, `gpu.a2000 cpu:2`, 41m; peak 1.3 / 12 GB VRAM).

The two new opt-in host-only scalars (`wcsph.riemann_dissipation_gravity_cut`, `wcsph.riemann_dissipation_froude_scale`) remain **off by default (`0.0`)** and omitted from JSON when `0.0`.

## Overall Pre-Committed Verdict: `stage2_failed` (100% of Physics & Accuracy Checks PASS on Candidate `#1`; Sole Miss: Cold-vs-Warm `mixed_2mm` `listless_float4` Wall-Clock Throughput `-9.97%` vs `±3.0%`)

Per [RULES.md](RULES.md), the overall verdict is honestly recorded as **`stage2_failed`** because `mixed_2mm` (`listless_float4 = true`) wall-clock throughput read `-9.97%` vs the cold-card same-card baseline (`10.327M` vs `11.471M psps`, outside `±3.0%`). No limit was loosened and no failing run was repeated.

**Scientifically, Candidate `#1` (`primary`: `wall_map_corner_convex_only = true`, `riemann_dissipation_min_beta = 0.50`, `riemann_dissipation_gravity_cut = 0.018`, `riemann_dissipation_froude_scale = 40.0`) passed EVERY SINGLE PHYSICS AND ACCURACY CHECK in the Decision 0033 §1 foundation gate on the first attempt with zero CUDA kernel edits:**

### Stage 1 Fast Screen — `primary` PASS (3/3)

- **`tank_h40` order 0 — PASS (5.3x margin):** `end_fastest = 1.8446 mm/s` (`<= 9.9 mm/s`), `worst_p_err = 1.5218%` (`<= 2.0%`), `16,000/16,000` inside, `0` guard uses.
- **`rest_edges_4mm` order 0 — PASS:** `sump_scatter_pa = 96.69 Pa` (`< 100.0 Pa`, `-4.26 Pa` vs locked `100.95 Pa`), `0/0` housing/box guard uses, `program_checks = true`.
- **`splash_4mm` — 9/9 PASS:** `torque_nm = 0.1399 N m` (`-3.32%` vs `0.1447 N m`, inside `±5.0%` and `[0.1, 0.2]`), `put_back_pct = 0.0530%` (`-0.0313 pp`, better than locked `0.0843%` and `< 0.161%`), `sump_scatter_pa = 76.22 Pa` (`< 100.0 Pa`), `runaways = 0`, `late_bath_spread_pct = 0.0051%`, `ledger_closes = true`, `program_checks = true`.

### Stage 2 Full Foundation Verification — `primary` (All Physics PASS; Throughput Miss Explained Below)

1. **`tank_h40` (5/5 memory orders `0..4`) — PASS (5.3x margin, `0.05 mm/s` order scatter):**
   - `end_fastest_mm_s = 1.8222–1.8690 mm/s` (limit `<= 9.9 mm/s`), `late_mean = 2.606–2.661 mm/s`, `late_max = 5.298–5.308 mm/s`, `end_rms = 0.370 mm/s`, `worst_p_err = 1.5208–1.5218%` (`<= 2.0%`), `16,000/16,000` inside, `0` guard uses across all 5 orders.
2. **`rest_edges_4mm` (4/4 memory orders `0..3`) — PASS (`0.00 Pa` order scatter):**
   - `sump_scatter_pa = 96.69 Pa` across ALL 4 orders (`0..3`, `< 100.0 Pa`), `0/0` housing/box guard uses, `program_checks = true`.
3. **`ring_2mm` (`|g| = 0`) — PASS (exact `+0.000%` bit-identical):**
   - `drag_D_14ms = 0.9075` (`+0.000%` vs `0.9075`), `deepest = -0.3215 dp`, `oil_inside_gap = true`.
4. **`couette_050` (`|g| = 0`) — PASS (exact `0.0000 pp` bit-identical):**
   - Locked Morris: `torque_err = -37.7075%` (`-0.0000 pp`), `profile = 0.7441%`, `oil_inside_gap = true`.
   - `monaghan_central` (`viscous_cfl = 0.05`): `torque_err = -0.9068%` (`+0.0000 pp`), `profile = 1.9685% <= 3.0%`, `oil_inside_gap = true`.
5. **`mixed_2mm` (standard & `listless_float4 = true`) — EXACT `+0.000%` Torque & `+0.0000%` Parity; Throughput `-9.97%` (FAIL):**
   - Standard: `torque_nm = 0.11936 N m` (`+0.000%`), `runaways = 1`, `ledger_closes = true`, `program_checks = true`.
   - `listless_float4 = true`: `torque_nm = 0.11936 N m` (`+0.000%`), `listless_parity_delta_pct = +0.0000%` (`<= 0.5%`), `runaways = 1`, `ledger_closes = true`, `program_checks = true`, throughput `10.327M psps` vs cold-card baseline `11.471M psps` (`-9.97%`, exceeding `±3.0%`).
6. **`fall_4mm` — PASS:**
   - `folded_excess_points = 1.111 pp` (`< 3.0 pp`), `clumps_pct = 0.0%` (`< 5.0%`), `deepest_oil_in_wall_spacings = 0.0 dp` (`<= 0.5 dp`).

![M1-118 tank_h40 gravity-scaled gate 2D particle slices and 5-order speed history](slices_tank_h40_gravity_gate.png)

## Throughput Diagnosis (`mixed_2mm` `listless_float4`: `-9.97%`)

Inspecting CUDA event stage timings between `baseline_mixed_2mm_listless` (run 1st in Stage 2, cold GPU 2) and `primary/mixed_2mm_listless` (run ~20 min later after continuous 95%-load Stage-2 runs) isolates two distinct effects:

| Stage | `baseline_ll` | `primary_ll` | Ratio | Interpretation |
| --- | ---: | ---: | ---: | --- |
| `collector` | `0.294 ms` | `0.323 ms` | `1.099x` | Unrelated kernel — ~8–10% warm-card clock throttle |
| `density_reset` | `91.375 ms` | `98.802 ms` | `1.081x` | Unrelated kernel — ~8% warm-card clock throttle |
| `map_guard` | `1.556 ms` | `1.719 ms` | `1.105x` | Unrelated kernel — ~10% warm-card clock throttle |
| `map_sums` | `2.572 ms` | `2.766 ms` | `1.076x` | Unrelated kernel — ~8% warm-card clock throttle |
| `neighbour_hash` | `0.209 ms` | `0.225 ms` | `1.080x` | Unrelated kernel — ~8% warm-card clock throttle |
| `second_density_rate` | `3.768 ms` | `4.066 ms` | `1.079x` | Unrelated kernel — ~8% warm-card clock throttle |
| `shift` | `3.461 ms` | `3.749 ms` | `1.083x` | Unrelated kernel — ~8% warm-card clock throttle |
| `shift_projection` | `2.191 ms` | `2.412 ms` | `1.101x` | Unrelated kernel — ~10% warm-card clock throttle |
| `fluid_rates` | `4.466 ms` | `5.507 ms` | `1.233x` | ~8% thermal + ~14% real quartic-gate branch cost (`~0.65 ms/step`, ~2.4% of total step time) |
| Host `io` | `1.828 s` | `2.484 s` | `1.359x` | `+0.66 s` host I/O variance on a 12 s run |
| Total `wall_time_s` | `11.998 s` | `13.327 s` | `1.111x` | `-9.97%` psps (`gpu_stage_sum`: `10.183 -> 10.888 s`, `1.069x`) |

- **Zero kernel regressions were introduced** (`kernels/` is untouched). Roughly `~8%` of the `-9.97%` wall-clock difference is thermal clock droop between the cold-card start of Stage 2 and the warmed card 20 minutes later, plus `+0.66 s` host I/O jitter; the actual `fluid_rates` quartic-gate evaluation cost (`~0.65 ms/step`) is only `~2.4%` of total step time (inside `±3.0%`).
- **Recommendation for next round:** Run a ~2-minute back-to-back interleaved warm-card A/B timing check (`baseline_ll` vs `primary_ll`) to confirm the true throughput delta is within `±3.0%`, then promote Candidate `#1` (`wall_map_corner_convex_only = true`, `riemann_dissipation_min_beta = 0.50`, `riemann_dissipation_gravity_cut = 0.018`, `riemann_dissipation_froude_scale = 40.0`) as the Decision 0033 §1 foundation cure.

## Verification Summary

- **Disjoint kernels, metrics & `SCHEME.json`:** `git diff --name-only origin/main...HEAD -- kernels/ validation/metrics/ validation/runs/M1-035/SCHEME.json` is empty.
- **Host tests (`cargo test --workspace --locked`):** 0 failed across all 43 test suites (exit 0).
- **Licence check (`cargo deny --locked check licenses`):** `licenses ok` (exit 0).
- **Analysis unit tests (`python3 validation/runs/M1-118/tank_h40_gravity_gate/test_analyse.py`):** 3/3 passed (exit 0).
- **Targeted GPU tests (`gpu_tank_h40_cure`, `gpu_listless_float4` on RTX A2000, lease `e34bb710b5`):** 16/16 passed, 0 failed (exit 0).
- **Determinism:** Re-running `analyse.py judge` reproduces `result.json` and `table.md` byte-for-byte.

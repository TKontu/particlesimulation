# M1-118 `tank_h40` Gravity-Scaled Gate — Warm-Card Interleaved `mixed_2mm` Throughput Verification (R26/A105)

**Authorship & status:** LLM-built (R26/A105), not expert-reviewed. **Zero edits under `crates/`, `kernels/`, `validation/metrics/`, or `validation/runs/M1-035/SCHEME.json`.** Pre-committed rules: [RULES.md](RULES.md) (committed at `c2890a0` before any GPU run). Complete machine-readable results & per-file raw SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs (`> 100 kB`) live outside git at `/work/particlesimulation-data/validation/runs/M1-118/tank_h40_speed_check/run1`.

**Card & leases:**
- Release build (`particlesimulation`, commit `0cb49ee`): `gq` lease `4bfc673158` (`cpu:4`, 3m).
- Continuous warm-card A/B timing suite (1 discarded 500-step warm-up + Part 1 `A1 -> B1 -> A2 -> B2` 2000-step + Part 2 `A_500 -> B_500` 500-step): ONE dedicated NVIDIA RTX A2000 12 GB (`GPU 2`, PCI `00000000:06:1b.0`), `gq` lease `e0fe9804b8` (`gpu.a2000 cpu:2`, 10m; peak 1.1 / 12 GB VRAM; never paused GPU 3, never RTX 3090).

## Overall Pre-Committed Verdict: `fail_gravity_gate_speed`

Per [RULES.md](RULES.md), the overall verdict is honestly recorded as **`fail_gravity_gate_speed`** (no limit loosened, no run repeated):
- **Part 2 (exact PR #361 Stage 2 config: 500-step `mixed_2mm`, `wall_map_half = false`, no `reorder_every`) — ALL GATES PASS:**
  - `A_500 = 12.1154 M ps/s`, `B_500 = 12.1054 M ps/s`, **`Δpsps = -0.082%`** (ratio `0.9992 >= 0.97`), **`Δtorque = +0.0000%`** (`0.11913 N m`), `runaways = 1`, `ledger_closes = true`, `program_checks = true`, thermal steady state `61–64°C`.
  - **100% confirms PR #361's diagnosis:** the `-9.97%` reading in PR #361 was cold-vs-warm card clock droop + I/O jitter, not a `-10%` regression on the PR #361 Stage 2 configuration.
- **Part 1 (Official Decision 0033 §2 2000-step `mixed_2mm`, `listless_float4 = true`, `wall_map_half = true`, `reorder_every = 1000`) — 5 of 6 GATES PASS; 1 NARROW MISS (`Δpsps = -3.69%` vs `-3.0%`):**
  - **Official Decision 0033 §3 North Star (`<= 1.15 GPU-h/s`) — PASSES BY 22.2%:** `mean(B) = 0.8943 GPU-h/s` (`15.6745 M ps/s`; gross wall-time `0.9268 GPU-h/s`) vs `mean(A) = 0.8614 GPU-h/s` (`16.2746 M ps/s`), `610.0 MiB <= 1200 MiB`.
  - **Repeat noise — PASS:** `A` `1.88% <= 2.0%`, `B` `0.76% <= 2.0%`.
  - **Accuracy & health — ALL PASS:** exact `+0.0000%` torque (`0.11809 N m` across all 4 runs `A1, B1, A2, B2`), `runaways = 1`, `ledger_closes = true`, `program_checks = true`.
  - **Speed ratio gate (`>= 0.97` / `Δpsps >= -3.0%`) — FAIL (`0.9631`, `Δpsps = -3.69%`, `0.69 pp` past `-3.0%`).**

![M1-118 tank_h40 gravity-scaled gate 2D spatial slices, stage timings, and Decision 0033 GPU-h/s](slices_tank_h40_speed_check.png)

## Part 1 & Part 2 Timing Summary

| Part / Run | Config | Steps | Loop [s] | Wall [s] | GPU sum [s] | M ps/s | GPU-h/s | VRAM [MiB] | Torque [N m] | SM clock / Temp (before→after) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `A1` | `locked_speed` | 1996 | 41.806 | 44.105 | 40.703 | 16.4273 | **0.8533** | 610.0 | 0.11809 | 1920→1200 MHz, 50→59°C |
| `B1` | `gravity_gate` | 1996 | 43.981 | 45.920 | 45.571 | 15.6150 | **0.8977** | 610.0 | 0.11809 | 1200→1200 MHz, 59→61°C |
| `A2` | `locked_speed` | 1996 | 42.598 | 44.029 | 41.966 | 16.1220 | **0.8695** | 610.0 | 0.11809 | 1200→1897 MHz, 61→64°C |
| `B2` | `gravity_gate` | 1996 | 43.648 | 44.895 | 43.123 | 15.7340 | **0.8909** | 610.0 | 0.11809 | 1897→1777 MHz, 64→64°C |
| `A_500` | `locked_speed` | 500 | 14.200 | 15.573 | 13.770 | 12.1154 | — | 1058.0 | 0.11913 | 1200→1897 MHz, 64→62°C |
| `B_500` | `gravity_gate` | 500 | 14.211 | 15.569 | 14.040 | 12.1054 | — | 1058.0 | 0.11913 | 1200→1897 MHz, 61→61°C |

## Per-Stage CUDA Event Diagnosis (Part 1, `mean(A1, A2)` vs `mean(B1, B2)`)

| Stage | `locked_speed` [ms/step] | `gravity_gate` [ms/step] | Δ [ms/step] | `locked_speed` [s] | `gravity_gate` [s] | B / A | Interpretation |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `fluid_rates` | 5.3044 | 6.9711 | **+1.6667** | 10.588 | 13.914 | **1.3142x** | Real inner-loop cost of the quartic low-Mach gate when sorted (`listless_float4` + `reorder_every=1000`) |
| `map_rates` | 2.5504 | 2.2904 | **-0.2600** | 5.090 | 4.572 | **0.8981x** | Faster with `wall_map_corner_convex_only = true` |
| `second_density_rate` | 3.9614 | 4.0085 | +0.0472 | 7.907 | 8.001 | 1.0119x | Unrelated kernel — steady warm clock |
| `shift` | 3.4852 | 3.5166 | +0.0314 | 6.957 | 7.019 | 1.0090x | Unrelated kernel — steady warm clock |
| `map_sums` | 1.3765 | 1.3902 | +0.0137 | 2.748 | 2.775 | 1.0099x | Unrelated kernel — steady warm clock |
| `shift_projection` | 1.1888 | 1.1953 | +0.0065 | 2.373 | 2.386 | 1.0055x | Unrelated kernel — steady warm clock |
| `map_guard` | 1.1438 | 1.1499 | +0.0060 | 2.283 | 2.295 | 1.0053x | Unrelated kernel — steady warm clock |
| `density_reset` | 0.3941 | 0.3961 | +0.0019 | 0.787 | 0.790 | 1.0049x | Unrelated kernel — steady warm clock |
| `io` | 1.5108 | 1.5242 | +0.0135 | 3.015 | 3.042 | 1.0089x | Host I/O — matched within 0.9% |
| **`gpu_stage_sum`** | — | — | — | 41.335 | 44.347 | **1.0729x** | `+3.01 s` sampled GPU stage sum |
| **`loop_s`** | — | — | — | 42.202 | 43.814 | **1.0382x** | `Δpsps = -3.69%` (`0.9631x`) |
| **`wall_time_s`** | — | — | — | 44.067 | 45.408 | **1.0304x** | Gross wall-clock `+3.04%` |

### Key Takeaway & Next Action

1. **Thermal steady state was clean:** all unrelated GPU stages (`second_density_rate`, `shift`, `map_sums`, `shift_projection`, `map_guard`, `density_reset`, `integrate`, `collector`) and host `io` matched within **`0.5–1.2%`**, and repeat noise was `1.88%` (`A`) / `0.76%` (`B`).
2. **Exact cost isolated:** on the unsorted Part 2 stack (`wall_map_half=false`, no `reorder_every`), the extra `fluid_rates` arithmetic is hidden behind memory latency (`Δpsps = -0.082%`, PASS). On the fast sorted Part 1 stack (`16.3 M ps/s`, `reorder_every=1000`, `wall_map_half=true`), `fluid_rates` rises `+1.67 ms/step` (`1.314x`), partially offset by `-0.26 ms/step` (`0.898x`) in `map_rates`, yielding net `Δpsps = -3.69%` (missing `-3.0%` by `0.69 pp`) while still delivering **`0.8943 GPU-h/s`** (`22.2%` faster than the `1.15 GPU-h/s` Decision 0033 §3 North Star!).
3. **Options for planner:** either (a) accept `0.8943 GPU-h/s` (`-3.69%` vs `0.8614 GPU-h/s`, still `22.2%` below `1.15 GPU-h/s`) via a recorded decision, or (b) run a tiny follow-up `listless.cu` micro-optimization of the quartic gate in `fluid_rates` (using squared velocity `q = u2 * inv_vcut2; beta_low = beta0 / (1 + q*q)` with zero `sqrtf`/division fast-skip when `q > 10`) to pull `Δpsps` inside `±1–2%`.

## Verification Summary

- **Zero solver / small_set edits:** `git diff --name-only origin/main...HEAD -- crates/ kernels/ validation/metrics/ validation/runs/M1-035/SCHEME.json` is empty.
- **Host tests (`cargo test --workspace --locked`):** exit 0 (0 failed).
- **Licence check (`cargo deny --locked check licenses`):** `licenses ok` (exit 0).
- **Analysis unit tests (`python3 validation/runs/M1-118/tank_h40_speed_check/test_analyse.py`):** 8/8 passed (exit 0).
- **Determinism & hygiene:** re-running `analyse.py judge` reproduces `result.json` and `table.md` byte-for-byte with zero absolute worktree paths; `git diff --check origin/main...HEAD` exit 0.

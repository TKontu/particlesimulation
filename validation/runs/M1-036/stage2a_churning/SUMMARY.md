# M1-036 Stage 2a — FZG C-PT `OP-10` / `OP-11` (`2.0 / 1.5 mm`) Churning-Loss Shakedown & Paired Sensitivities

> [!CAUTION]
> **Verdict: `fail_health` (`0/6` cases reached `T_sim = 0.50 s`).** All 6 unmodified `cuda-floor-030` cases aborted during linear spin-up (`t = 0.018–0.030 s`, `36–60%` of `ramp_s = 0.05 s`) on the solver speed guard (`max |u| > 0.1 c0`), preceded by severe fluid penetration inside the wheel (`210–768` particles deeper than `dp` by `t = 0.006–0.010 s`). **Root cause isolated:** `exact_wall_map` (`crates/particlesimulation/src/scene.rs:266`) and `RotatingBody` (`crates/particlesimulation/src/case.rs:186-188`) omit `BodySpec::start_angle_rad`, misaligning the wheel `WallMap` by `-π/24` (`-7.5°`, half a tooth pitch) relative to the `t = 0` fluid lattice and acceptance pose. No limits in [RULES.md](../RULES.md) were loosened and no solver files were edited (out of scope for R26/A118).

- **Authorship:** LLM-built (`R26/A118`), not expert-reviewed.
- **Code revision:** `9b8ee5730061e82f3211e17926371f42ebd98422` (`main` after PR #392, frozen `RULES.md`).
- **Solver profile:** `cuda-floor-030` (`T_sim = 0.50 s`, `ramp_s = 0.05 s`, steady window `[0.20, 0.50] s`).
- **Hardware & telemetry (`gq run -c gpu.a2000`):**
  - Shakedown (`op10_2mm`): `NVIDIA RTX A2000 12GB` (`CUDA_VISIBLE_DEVICES=4`, PCI `00000000:09:0d.0`, graphics clock `210 -> 1852 MHz`, GPU temp `44 -> 55 °C`).
  - Remaining 5 cases & pre-abort diagnostics: `NVIDIA RTX A2000 12GB` (`CUDA_VISIBLE_DEVICES=2`, PCI `00000000:06:1b.0`, graphics clock `210 -> 1890 MHz`, GPU temp `41 -> 68 °C` [full runs] / `51 -> 63 °C` [pre-abort diagnostics]).
- **Machine-readable record & raw SHA-256 manifest:** [result.json](result.json) (12 raw files in `/work/particlesimulation-data/validation/runs/M1-036/stage2a_churning/`).

---

## 1. Root Cause: Missing `start_angle_rad` in `WallMap` & `RotatingBody`

In FZG C-PT meshing alignment (`validation/data/fzg_cpt/build_case.py`), the pinion starts at `start_angle_rad = 0.0` while the wheel starts at `start_angle_rad = π/24 ≈ 0.1309 rad` (`7.5°`, half a tooth pitch) so a wheel tooth space faces the pinion tooth at `+x`:

1. **`initial_state()` & end-pose acceptance apply `start_angle_rad`:** `BodySolid::contains` / `BodySpec::contains_turned` (`crates/particlesimulation/src/case.rs:145-198`) rotate query points by `-start_angle_rad`, so the `t = 0` fluid lattice fills the *rotated* wheel tooth spaces and `acceptance` tests against the *rotated* wheel pose.
2. **`exact_wall_map` & `RotatingBody` omit `start_angle_rad`:** `SceneCase::wall_shapes()` (`crates/particlesimulation/src/scene.rs:266`) emits `WallShape::InvoluteGear(*g)` at `angle = 0`, and `BodySpec::motion()` (`crates/particlesimulation/src/case.rs:186-188`) creates `RotatingBody { origin_m, axis, omega_rad_s, ramp_s }` with no initial angle (`WallMap`, `wcsph.rs`, and `kinematics.rs` have zero references to `start_angle_rad`).
3. **Observed consequence at step 0:** Every immersed fluid particle inside the wheel's tooth spaces at `t = 0` lies inside solid teeth of the unrotated wheel `WallMap`. Immediately from step 0:
   - `housing` `wall_map_guard` uses = `0` across all 6 cases;
   - `pinion` (`start_angle_rad = 0.0`) `wall_map_guard` uses = `17–540`;
   - `wheel` (`start_angle_rad = π/24`) `wall_map_guard` uses = **`8,998–87,913`** within `0.006–0.010 s` (`moved_m = 0.81–2.02 m`), shoving **`210–768`** fluid particles deeper than one spacing inside the *true* rotated wheel teeth (`acceptance.pass = false`), and then ejecting particles above `0.1 c0` (`12.77–29.48 m/s`) at `t = 0.018–0.030 s`.
4. **Cross-lane impact:** Sibling lane `R26/A117` (`OP-03` Stage 1) uses the exact same wheel `start_angle_rad = π/24` with `exact_wall_map: true` and is exposed to the identical bug.

---

## 2. All 6 Stage 2a Runs (RTX A2000, `cuda-floor-030`)

Every run was executed unmodified from `build_case.py --end-time-s 0.5 --ramp-s 0.05 --profile cuda-floor-030` in 3-leg mode, followed by a pre-abort leg-1 diagnostic capture (`diag_pre_abort`, ending at `0.35 × t_first_exceed`) to record exact `acceptance`, `wall_map_guard`, VRAM, throughput, and 2D particle slices.

| Case | `dp` (mm) | Fluid `N` | Full-run status (`0.50 s`) | Abort step (`t_abort` s) | First exceed step (particle) | `max \|u\|` vs `0.1 c0` (m/s) | Pre-abort `t` (s) | `deep_inside` (`acc.pass`) | `housing_in` | Guard uses (`H / P / W`) | Peak VRAM (MiB) | Measured `GPU-h/s` (pre-abort) | Fig. 7 (`[0.20, 0.50] s`) |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `op10_2mm` | 2.0 | 91,440 | `aborted_speed_guard` | 3,150 (`0.02982`) | 3,141 (`#47615`) | `13.395 > 11.811` | `0.01039` | `210` (`false`) | `0` | `0 / 540 / 53,689` | `164.0` | `0.0758` | N/A (aborted; ref `23.9 ± 14.0 W`) |
| `op11_2mm` | 2.0 | 91,440 | `aborted_speed_guard` | 3,600 (`0.02272`) | 3,573 (`#39572`) | `18.248 > 17.716` | `0.00788` | `216` (`false`) | `0` | `0 / 438 / 47,952` | `164.0` | `0.1175` | N/A (aborted; ref `98.9 ± 21.5 W`) |
| `op10_15mm` | 1.5 | 216,300 | `aborted_speed_guard` | 3,550 (`0.02520`) | 3,508 (`#109508`) | `12.765 > 11.811` | `0.00871` | `637` (`false`) | `0` | `0 / 55 / 67,649` | `356.0` | `0.2293` | N/A (aborted; ref `23.9 ± 14.0 W`) |
| `op11_15mm` | 1.5 | 216,300 | `aborted_speed_guard` | 4,850 (`0.02296`) | 4,824 (`#89161`) | `18.309 > 17.716` | `0.00799` | `738` (`false`) | `0` | `0 / 100 / 70,726` | `356.0` | `0.3271` | N/A (aborted; ref `98.9 ± 21.5 W`) |
| `op11_15mm_no_suction` | 1.5 | 216,300 | `aborted_speed_guard` | 3,850 (`0.01823`) | 3,811 (`#131890`) | `29.477 > 17.716` | `0.00631` | `421` (`false`) | `0` | `0 / 17 / 8,998` | `356.0` | `0.3329` | N/A (aborted; ref `98.9 ± 21.5 W`) |
| `op11_15mm_monaghan_central` | 1.5 | 216,300 | `aborted_speed_guard` | 5,150 (`0.02438`) | 5,128 (`#108900`) | `19.025 > 17.716` | `0.00849` | `768` (`false`) | `0` | `0 / 119 / 87,913` | `580.0` | `0.3435` | N/A (aborted; ref `98.9 ± 21.5 W`) |

Notes on health gates & resource usage:
- **VRAM:** `164.0 MiB` (`2.0 mm`), `356.0 MiB` (`1.5 mm` baseline & `--no-wall-suction`), `580.0 MiB` (`1.5 mm` `--monaghan-central`, `+224.0 MiB` for `K_kl` map table) — all far below the `12,288 MiB` RTX A2000 limit.
- **Housing containment:** `0` fluid particles inside housing walls on all 6 cases.
- **Health failures:** Every case failed `acceptance_pass` (`fluid_deeper_than_spacing_inside_bodies = 210..768`) and aborted before `[0.20, 0.50] s` (`steady_samples = 0 < 10`, early speed-guard stop).

---

## 3. Paired `1.5 mm` Physics Sensitivities (`RULES.md` §4)

Because all three `1.5 mm` `OP-11` runs aborted before the `[0.20, 0.50] s` steady window, steady-window `ΔP_total`, `ΔP_pinion`, `ΔP_wheel`, `Δf_1`, and the `|ΔP_total| > 10%` Stage 2b trigger could not be evaluated. Pre-abort onset and performance comparisons vs `op11_15mm`:

| Variant vs `op11_15mm` | Steady `ΔP_total` (%) | `Δ` first-exceed step | `max \|u\|` at abort (m/s) | Pre-abort guard uses ratio | Pre-abort `GPU-h/s` overhead (`×`) | Triggers `1.0 mm` pair (`>10%`) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `op11_15mm_no_suction` (`--no-wall-suction`) | N/A (aborted) | `-1,013` (earlier) | `29.48` vs `18.31` | `0.127×` (`9,015 / 70,826`, shorter `t`) | `1.018×` | Deferred until `start_angle_rad` fix |
| `op11_15mm_monaghan_central` (`--monaghan-central`) | N/A (aborted) | `+304` (later) | `19.03` vs `18.31` | `1.243×` (`88,032 / 70,826`, longer `t`) | `1.050×` (`+224 MiB` VRAM) | Deferred until `start_angle_rad` fix |

---

## 4. Diagnostic 2D XY/XZ Particle Slices

The 5 tracked diagnostic slice figures show the full XY mid-plane, a zoomed view of the immersed wheel sump, and the XZ slice (`y = 53.3 mm`) at the pre-abort capture time (`t = 0.0063–0.0087 s`). In every wheel-sump zoom panel, fluid particles sit inside the rotated wheel teeth while the adjacent tooth spaces are emptied by the unrotated (`-7.5°`) wheel `WallMap`, whereas the pinion (`start_angle_rad = 0.0`) shows clean tooth-space filling:

- [op11_2mm_slices.png](op11_2mm_slices.png)
- [op10_15mm_slices.png](op10_15mm_slices.png)
- [op11_15mm_slices.png](op11_15mm_slices.png)
- [op11_15mm_no_suction_slices.png](op11_15mm_no_suction_slices.png)
- [op11_15mm_monaghan_central_slices.png](op11_15mm_monaghan_central_slices.png)

---

## 5. Recommended Next Action (for Planner)

1. **Fix `start_angle_rad` propagation into `exact_wall_map` / `RotatingBody`** (either add `start_angle_rad` to `RotatingBody::angle(t)` so `WallMap` world-to-body transforms include the initial phase, or build `WallShape` at `start_angle_rad`, with a failing unit/GPU regression test for an `InvoluteGear` with `start_angle_rad = π/24` checking `0` wheel guard uses and `0` penetrated particles at rest/spin-up).
2. **Re-run Stage 1 (`OP-03`) and Stage 2a (`OP-10`/`OP-11` `2.0 / 1.5 mm`)** after that fix merges, and verify whether `c0 = 10 * v_tip1` (`0.1 c0 = 1.0 * v_tip1`) gives sufficient speed-guard headroom for physical gear-mesh squeeze jets at `OP-10`/`OP-11`.

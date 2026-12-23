# M1-036 Stage 1 (`OP-03`) — Health-Gate Verdict & Root-Cause Diagnosis

> [!CAUTION]
> **STAGE 1 VERDICT: `STAGE1_FAIL` — Stage 2b `1.0 mm` churning runs are GATED / BLOCKED.**
>
> The `op03_2mm` shakedown (and confirmatory `op03_15mm` and `op03_15mm_no_suction` runs) caught a **production solver bug in `exact_wall_map` for rotating `InvoluteGear` bodies with non-zero `start_angle_rad`** before spending GPU time on `1.0 mm` runs.

- **Authorship:** LLM-built (R26/A117), not expert-reviewed.
- **Code revision:** `9b8ee5730061e82f3211e17926371f42ebd98422` (`--profile cuda-floor-030`).
- **Devices (via `gq run -c gpu.a2000`):**
  - Shakedown (`gq` lease `98fca12728`, `CUDA_VISIBLE_DEVICES=2`): `NVIDIA RTX A2000 12GB`, PCI `00000000:06:1B.0`, `210 -> 1905 MHz`, `40 -> 47 °C`.
  - Diagnosis (`gq` lease `23f3a1c2cf`, `CUDA_VISIBLE_DEVICES=4`): `NVIDIA RTX A2000 12GB`.
- **Machine-readable record:** [result.json](result.json) | **Runner:** [run_stage1.py](run_stage1.py).
- **Raw outputs (outside git):** `/work/particlesimulation-data/validation/runs/M1-036/stage1_op03/`.

---

## 1. Root Cause: `WallShape::InvoluteGear` Drops `start_angle_rad`

1. `crates/particlesimulation/src/case.rs:146` (`BodySolid::rest`) applies `start_angle_rad` (`π/24 = 0.130900 rad`, half a tooth pitch) to the wheel when carving the `initial_state()` fluid lattice and when checking end-pose `acceptance` (`fluid_deeper_than_spacing_inside_bodies`).
2. `crates/particlesimulation/src/scene.rs:266` constructs the exact wall map as `Shape::InvoluteGear(g) => WallShape::InvoluteGear(*g)`, **dropping `b.start_angle_rad`**.
3. `crates/particlesimulation/src/scene.rs:204-206` (`SceneCase::motions`) constructs `RotatingBody` without `start_angle_rad`, and `crates/particlesimulation/src/wcsph.rs:2802-2806` (`Solver::map_pose_at`) rotates each `WallMap` by `b.rotation_matrix(t)` (identity at `t = 0`).

**Consequence:**
- For `pinion` (`start_angle_rad = 0.0`), the `WallMap` matches `BodySolid`: **`0` `wall_map_guard` uses** in the first 200 steps (`t = 0..0.0096 s`).
- For `wheel` (`start_angle_rad = π/24`), the `WallMap` is permanently shifted by **half a tooth pitch** relative to the initial fluid cutout and relative to the meshing pinion:
  - Fluid particles occupying the wheel's submerged tooth spaces at `t = 0` immediately lie inside the wheel's `WallMap` teeth: **`16,619` `wall_map_guard` ejections on `wheel` in the first 200 steps** (`58,903` by step 664).
  - The pinion and wheel `WallMap` teeth collide tooth-on-tooth in the meshing zone, ejecting trapped oil upward at `2.81–3.16 m/s > 0.1 c0 = 2.333 m/s` at `t = 0.0318–0.0320 s`, aborting all three unmodified `OP-03` cases.
  - Even in a diagnostic run with `speed_guard_fraction = 0.3` (`7.0 m/s` limit) to `t = 0.20 s`, `acceptance.pass` is `false` with **`224` (`t = 0.0318 s`) and `47` (`t = 0.20 s`) fluid particles deeper than `1 dp` inside bodies** because the `WallMap` enforces angle `0 + θ(t)` while `BodySolid` checks angle `π/24 + θ(t)`.

> [!IMPORTANT]
> **Cross-lane impact:** Sibling lane `R26/A118` (`stage2a_churning`: `OP-10`, `OP-11`) uses the same wheel `start_angle_rad = π/24` with `exact_wall_map = true` and is affected by the same solver defect.

---

## 2. Run & Diagnostic Results

| Case | `dp` (mm) | Fluid particles | Status | Abort / End time (s) | `max \|u\|` (m/s) vs limit | `acceptance.pass` / deep inside | `wall_map_guard` uses (`pinion` / `wheel`) | `health_pass` |
| --- | ---: | ---: | --- | ---: | --- | --- | --- | --- |
| `op03_2mm` | 2.0 | 91,440 | `aborted_speed_guard` | `0.0320` (step 667 / 700) | `3.156` > `2.333` | N/A (aborted) | N/A (aborted) | **FAIL** |
| `op03_15mm` | 1.5 | 216,300 | `aborted_speed_guard` | `0.0318` (step 885 / 900) | `3.126` > `2.333` | N/A (aborted) | N/A (aborted) | **FAIL** |
| `op03_15mm_no_suction` | 1.5 | 216,300 | `aborted_speed_guard` | `0.0320` (step 890 / 900) | `2.813` > `2.333` | N/A (aborted) | N/A (aborted) | **FAIL** |
| `op03_1mm` | 1.0 | 747,735 | `skipped_after_shakedown_fail` | — | — | — | — | **FAIL** |
| `op03_1mm_no_suction` | 1.0 | 747,735 | `skipped_after_shakedown_fail` | — | — | — | — | **FAIL** |
| *diag:* `op03_2mm_pre667` | 2.0 | 91,440 | `acceptance_fail` | `0.0318` (step 664) | `2.128` <= `2.333` | `false` (`224` deep) | `616` / **`58,903`** (`164 MiB` VRAM) | **FAIL** |
| *diag:* `op03_2mm_sgf03` | 2.0 | 91,440 | `acceptance_fail` | `0.2000` (step 4173) | <= `7.000` | `false` (`47` deep) | `26,607` / **`116,687`** | **FAIL** |

---

## 3. Diagnostic 2D XY/XZ Particle Slice (`op03_2mm_pre667`, `t = 0.0318 s`)

In the XY mid-plane slice below, submerged oil around the right-hand wheel (`start_angle_rad = π/24`) visibly sits **inside the drawn wheel teeth** while the tooth spaces are void — confirming the half-pitch (`7.5°`) `WallMap` phase offset. Particle `48670` (red circle, `x = 118.7 mm, y = 65.0 mm`, `|u| = 2.13 m/s` at step 664, crossing `2.333 m/s` at step 667) is being ejected upward out of the colliding meshing zone.

![OP-03 2.0 mm pre-abort 2D XY/XZ diagnostic slice](op03_2mm_diag_pre667_slices.png)

---

## 4. Recommended Follow-Up (Outside A117 Scope)

1. **Fix `WallShape::InvoluteGear` `start_angle_rad` in `crates/particlesimulation/`:** carry `start_angle_rad` into `WallShape::InvoluteGear` and rotate query points back by `start_angle_rad` in `signed_distance` and `is_inside` (matching `BodySolid::rest` in `case.rs:146`), plus a unit/GPU regression test for rotating `InvoluteGear` with `start_angle_rad != 0` under `exact_wall_map = true`.
2. **Re-run Stage 1 (`run_stage1.py`):** once merged, re-run `validation/runs/M1-036/stage1_op03/run_stage1.py` on RTX A2000. Also check whether real (non-colliding) `OP-03` meshing-zone squeeze jets exceed `1.0 * v_tip1 = 2.333 m/s`, in which case `build_case.py` may need `c0` headroom above `10 * u_scale`.

---

## 5. Raw Output SHA-256 Manifest

All raw files live outside git under `/work/particlesimulation-data/validation/runs/M1-036/stage1_op03/`:

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `diag/op03_2mm_pre667.json` | 24,784 | `b6a00ea763490c1d2167b23257784907ebf8f7764e0382b7e460068d078598e5` |
| `diag/op03_2mm_pre667_state_000.bin` | 2,560,336 | `892c10685c06c25f56aa12b5d0fed674e504bed7a308b5e1dae93e5d09acb0e8` |
| `diag/op03_2mm_sgf03_leg1.json` | 47,089 | `5615fa733f8bd0e818a6df4c15c3bb4a92c945c7cdcd324c5896aa72efceb429` |

# M1-036 — Pre-Committed Validation Rules (FROZEN)

> [!IMPORTANT]
> **STATUS: FROZEN (2026-12-23, supervised round 36, prior to any GPU execution).** Operator ruling `lift-m1-035-m1-036-hold` (2026-12-23T16:55Z; Decision 0033 amendment PR #391) lifted the hold on `M1-036`. Limits and verdict rules below are locked and may not be loosened after seeing results.

**Authorship & basis:** LLM-built (R26/A116), not expert-reviewed.
**Reference dataset:** [validation/data/fzg_cpt/operating_points.csv](../../data/fzg_cpt/operating_points.csv) (Liu et al. 2018, CC BY 4.0; Fig. 7 pixel-digitised with `±0.5 W` reading uncertainty).
**Analysis implementation:** [analyse.py](analyse.py) (verified by [test_analyse.py](test_analyse.py)).

---

## 1. Steady Windows & Time-Averaging

All runs use `ramp_s = 0.05 s` linear spin-up. Steady-window averages include every `body_loads` sample with `t_start <= t_s <= t_end`:

| Operating point | `T_sim` (s) | Steady window `[t_start, t_end]` (s) | Pinion / wheel revs in window | Purpose |
| --- | ---: | --- | ---: | --- |
| `OP-03` (`540 rpm`, `2.1 m/s`) | `1.0` | `[0.40, 1.00]` | `5.4 / 3.6` | Oil distribution (Liu Fig. 4 qualitative slices at `t = 0.20, 0.50, 1.00 s`) & health |
| `OP-10` (`2734 rpm`, `10.5 m/s`) | `0.5` | `[0.20, 0.50]` | `13.7 / 9.1` | Churning-loss shakedown & speed trend |
| `OP-11` (`4101 rpm`, `15.7 m/s`) | `0.5` | `[0.20, 0.50]` | `20.5 / 13.7` | Primary quantitative churning-loss gate |
| `OP-12` (`5225 rpm`, `20.0 m/s`) | `0.5` | `[0.20, 0.50]` | `26.1 / 17.4` | High-speed churning-loss extension (Stage 3) |

For each body `k ∈ {pinion, wheel}` with final angular speed `ω_k` (`ω_1 > 0`, `ω_2 = -(16/24) ω_1 < 0`):
- Mean steady torque `T_k = mean(torque_about_axis_nm)` over the steady window (with sample SD `σ_{T_k}`).
- Churning power `P_k = |T_k · ω_k|`, total churning power `P_total = P_1 + P_2`, and pinion power share `f_1 = P_1 / P_total`.
- Note: Liu et al. 2018 subtracts drained-sump bearing/seal drag and windage (`<= 5%`), so single-phase SPH `P_total` compares directly to Fig. 7 without an offset.

---

## 2. Mandatory Health Gates (Every Run)

A run is **healthy** (`health_pass == true`) if and only if **all** of the following hold:

| Gate | Rule / limit | Source in `record.json` |
| --- | --- | --- |
| Program acceptance | `scene.acceptance.pass == true` (`finite == true`, `pose_ok == true`, `fluid_deeper_than_spacing_inside_bodies == 0`) | `scene.acceptance` |
| Mass / ledger closure | Closed housing: `fluid_count_end == fluid_count_start` (implied by `acceptance.pass`); if `circulation` is present: `scene.circulation.ledger_closes_every_step == true` and `stopped is None` | `scene.acceptance`, `scene.circulation` |
| Housing containment | `0` fluid particles inside housing walls at end (`inside == 0`) | `scene.fluid_inside_housing_walls_end.inside` |
| Runaways / excluded oil | Excluded share `<= 1.0%` (`0.01`) of initial fluid particles (and `0` early speed-guard stops) | `scene.circulation.excluded_oil.share` (0 for closed housing) |
| `wall_map_guard` health | `wall_map_guard` present when enabled; top-level `liquid_particles_ever_put_back / initial_fluid <= 0.15` (`15%`); every group in `totals[]` has finite `uses` and `impulse_n_s`; guard torque-equivalent impulse ratio `<= 0.05` (`5%` of `(|T_1| + |T_2|) * T_sim`, where `|J_guard| * r_a2` upper-bounds guard angular impulse) | `scene.wall_map_guard` |
| Device memory | Peak VRAM `<= 12,288 MiB` (`12.0 GiB`, RTX A2000 limit) | `scene.performance.peak_device_memory_mib` |
| Steady sample count | At least `10` `body_loads` samples inside `[t_start, t_end]` | `scene.body_loads` |

---

## 3. Quantitative Fig. 7 Comparison Bands (Churning-Loss Points)

Basis: Liu et al. 2018 Fig. 7 (10 wet minus 10 drained runs, mean `± 1 SD`), pixel-digitised in `operating_points.csv` (`±0.5 W` reading uncertainty):

| OP | Measured `P_meas` (W) | `±1 SD` band (W) | `±2 SD` band (W) | Liu FVM CFD total (W) | Liu CFD pinion share |
| --- | ---: | --- | --- | ---: | ---: |
| `OP-10` | `23.9 ± 14.0` | `[9.9, 37.9]` | `[0.0, 51.9]` | `27.9` | `23.4%` |
| `OP-11` | `98.9 ± 21.5` | `[77.4, 120.4]` | `[55.9, 141.9]` | `102.2` | `13.3%` |
| `OP-12` | `201.1 ± 31.4` | `[169.7, 232.5]` | `[138.3, 263.9]` | `194.2` | `15.0%` |

- **Z-score:** `z = (P_total - P_meas) / SD_meas`.
- **Band classification:**
  - `within_1sd`: `|z| <= 1.0`
  - `within_2sd`: `1.0 < |z| <= 2.0`
  - `outside_2sd`: `|z| > 2.0`
  - `qualitative_only`: non-churning points (`OP-01..OP-09`, including `OP-03`).
- **Pinion power share check:** `0.10 <= f_1 <= 0.30` (paper reports `13–23%` for FVM CFD; wider `10–30%` band flags gross pinion/wheel partition errors without over-constraining SPH vs FVM).

---

## 4. Sensitivity Diagnostics (Informational, Pre-Committed)

Paired comparisons at `1.5 mm` (and `1.0 mm` if `|ΔP_total| > 10%`):
- **`--no-wall-suction` vs `cuda-floor-030` baseline:** reports `ΔP_total (%)`, `ΔP_pinion (%)`, `ΔP_wheel (%)`, and `wall_map_guard` uses ratio (directly tracking M1-118 PR #360 toothed-wheel suction sensitivity).
- **`--monaghan-central` vs `cuda-floor-030` baseline:** reports `ΔP_total (%)`, `Δf_1`, and GPU-h/s overhead (directly tracking M1-118 `couette_050` / central-viscosity torque sensitivity).

---

## 5. Pre-Committed Verdict Ladder

- **`pass_primary_within_1sd`:** All required runs healthy, and primary `OP-11` finest spacing (`1.0 mm`) has `band_status == "within_1sd"` and `pinion_share_ok == true`.
- **`pass_primary_within_2sd`:** All required runs healthy, and primary `OP-11` finest spacing (`1.0 mm`) has `band_status == "within_2sd"`.
- **`pass_health_outside_band`:** All required runs healthy, but primary `OP-11` finest spacing is `outside_2sd` (triggers physics diagnosis using the paired `no_wall_suction` and `monaghan_central` runs).
- **`fail_health`:** Any required run fails a mandatory health gate.
- **`incomplete`:** Required runs missing.

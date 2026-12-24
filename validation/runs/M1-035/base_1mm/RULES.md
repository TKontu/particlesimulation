# M1-035 `base_1.0mm` Pre-Committed Validation Rules (`cuda-floor-030` + `wall_map_sparse`)

**Status:** FROZEN (2026-12-24, supervised round 53, prior to any GPU launch of Stage A or Stage B; unblocked by `M1-116` Phase 1 PR #425 `96de2c2`).
**Authorship:** LLM-built (`R26/A132`), not expert-reviewed.
**Reference measurement:** Leprince et al. (2012), operating point `F047` (`validation/data/leprince_2012/flow_measured.csv`): smooth disk `161 × 25 mm`, `1000 rpm`, oil at `20 °C` (`117 mm²/s`, `885 kg/m³`), `h/R = 0.25` (rest oil level `60.4 mm` below disk axis), `L = 130 mm`, `H = 20 mm`. Measured collector flow: **`177.5 ± 14.2 mL/s`** (`U_exp = 14.2 mL/s`, with `9.9 mL/s` reported beside it per `validation/runs/M1-050/RULES.md`).

> Any change to these rules after the first GPU run of Stage A or Stage B starts requires a dated note in `## Changes` below with a reason that does not come from a simulated flow.

---

## 1. Relationship to `validation/runs/M1-050/RULES.md`

`validation/runs/M1-050/RULES.md` states:

> *"One scheme is chosen before the flows are known; a second scheme is a separate comparison with its own verdict."*

Historical `M1-035` runs (`validation/runs/M1-035/step2_15mm_summary.json`) used the Dec-16 `SCHEME.json` (`cfl = 0.25`, dense `f32` wall maps, no `cuda-floor-030` speed stack) at spacings `(3.0, 2.0, 1.5) mm`:
- `base_3mm`: `50.8 ± 7.6 mL/s` (not steady over `1–3 s`)
- `base_2mm`: `113.4 ± 4.7 mL/s` (not steady over `1–3 s`, level drift `0.735 mm > 0.5 mm`)
- `base_1.5mm`: `64.3 ± 1.5 mL/s` (steady over `1–3 s`, `E = -113.2 mL/s`, `36.2%` of measured)

This `base_1mm` study is a **separate scheme comparison** on the `M1-115` `cuda-floor-030` stack plus `M1-116` Phase 1 `wall_map_sparse = true`, extending the spacing sequence to **`2.0 / 1.5 / 1.0 mm`**. Extending to `1.0 mm` is physically motivated before any `1.0 mm` flow is known: by the paper's film-thickness formula, the oil film on the rotating disk is `~1.3 mm`, which is `<= 1` particle thick at `2.0 mm` and `1.5 mm` and is resolved by **`> 1` particle (`~1.3` layers)** for the first time at `1.0 mm`.

### Geometry & Physical Parameters (Exact `M1-050/RULES.md` Parity)

All three spacings (`2.0`, `1.5`, `1.0 mm`) share the exact `M1-050/RULES.md` base geometry and fluid properties:
- Housing: `[0.394, 0.266, 0.104] m`
- Disk: cylinder `centre = [0.134, 0.1384, 0.052] m` (`up = +0.002 m` applied to `splash_collector.json` disk, window, and return `y`), `radius = 0.0805 m`, `length = 0.025 m`, `omega = 104.71975511965977 rad/s` (`1000 rpm`), `ramp_s = 0.1 s`
- Collector tank: box `centre = [0.304, 0.133, 0.052] m`, `size = [0.080, 0.266, 0.064] m`
- Window: `centre = [0.264, 0.2059, 0.052] m`, `normal = [1, 0, 0]`, `axis_u = [0, 1, 0]`, `half_extents = [0.0475, 0.020] m`
- Return: `centre = [0.368, 0.094, 0.052] m`, `normal = [0, -1, 0]`, `axis_u = [1, 0, 0]`, `half_extents = [0.012, 0.036] m`, `max_flow_m3_s = 0.0004`, `averaging_s = 0.06`
- Fluid: `fill_height_m = 0.078 m` (`60.4 mm` below disk axis), `density_kg_m3 = 885.0`, `viscosity_pa_s = 0.103545` (`117 mm²/s`), `sound_speed_m_s = 100.0`, `clearance_spacings = 0.49`, `end_time_s = 3.0`, `max_particles = 10_000_000`
- Solver scheme (`wcsph`): `validation/runs/M1-035/SCHEME.json` overlaid with `M1-115` `cuda-floor-030`:
  - `cfl = 0.41`
  - `shift_interval_steps = 3`, `shift_single_precision = true`
  - `reorder_every = 1000`
  - `wall_map_corner_convex_only = true`, `wall_map_reach_test = true`, `wall_map_half = true`, `wall_map_fast_f32 = true`
  - `listless_float4 = true`, `listless_slim_f32 = true`
  - `riemann_dissipation_min_beta = 0.5`, `riemann_dissipation_gravity_cut = 0.018`, `riemann_dissipation_froude_scale = 40.0`
  - `wall_map_sparse = true` (required for `1.0 mm` housing `97.95 M` dense nodes `> MAX_MAP_NODES = 76.70 M`; enabled across all three spacings so all spacings share one identical scheme)
  - `wall_map_pinch_relief = false` (smooth disk has no meshing tooth pinch; verified off)

---

## 2. Execution & Gating Sequence

### Stage A — Paired Scheme Controls (`base_2mm` and `base_1.5mm`, `3.0 s` each)
- Run `base_2mm` (`~0.7 GPU-h`) and `base_1.5mm` (`~2.0 GPU-h`) on the exact `cuda-floor-030` + `wall_map_sparse` stack to `3.0 s`.
- **Purpose:**
  1. Separates the scheme-stack delta (`cuda-floor-030` + `wall_map_sparse` vs legacy `SCHEME.json` `base_2mm` `113.4 mL/s` [not steady] and `base_1.5mm` `64.3 ± 1.5 mL/s` [steady]) from spacing refinement (`1.5 -> 1.0 mm`).
  2. Establishes a clean same-scheme `2.0 -> 1.5 -> 1.0 mm` convergence sequence.
- **Gate to enter Stage B:** Both Stage A runs must pass all mandatory health gates in Section 3 (note: if `base_2mm` is not steady over `1–3 s`, it may be extended once to `5.0 s` per Section 4 without blocking `base_1.0mm` launch, provided all health gates pass).

### Stage B — `base_1mm` (`1.0 mm`, 4 Resumable Legs `0.30 -> 1.00 -> 2.00 -> 3.00 s`, `~11–13 GPU-h`)
- Run on one RTX A2000 12 GB (`gq run -c gpu.a2000`) in four resumable legs:
  - Leg 1 (`look`): `0.00 -> 0.30 s` (`--frames` enabled)
  - Leg 2: `0.30 -> 1.00 s` (resumed from latest Leg-1 `.state_*.bin`)
  - Leg 3: `1.00 -> 2.00 s` (resumed from latest Leg-2 `.state_*.bin`)
  - Leg 4 (`final`): `2.00 -> 3.00 s` (`--frames` enabled, resumed from latest Leg-3 `.state_*.bin`)
- **Mandatory Leg-1 (`0.30 s`) Safety Gate (fail-fast before Legs 2–4):**
  Legs 2–4 MUST NOT launch unless Leg 1 (`0.30 s`) passes EVERY condition below:
  1. `scene.acceptance.pass == true` and `circulation.stopped is None` and `steps_done == steps`
  2. Particle ledger closes on every step (`ledger_closes_every_step == true`, `max_abs_residual == 0`, `steps_not_closing == 0`, `steps_checked == steps_done`), `ids_unique == true`, `max_escaped == 0`, `emit_deficit == 0`
  3. Zero fluid particles inside housing walls (`fluid_inside_housing_walls_end.inside == 0`)
  4. Fluid inside collector tank at `0.30 s` satisfies `inside <= 1.0%` of window-counted particles **OR** `inside <= 0.05%` of initial fluid particles (at `0.30 s` window counts are still ramping up, so the `0.05%` initial-fluid floor prevents false aborts during spin-up while still catching tank leaks)
  5. Runaway / excluded particles `<= 1.0%` of initial fluid (`ledger.excluded <= 0.01 * N_init`)
  6. `wall_map_guard` health (`M1-109`): `ever_put_back <= 1.0%` of initial fluid AND `uses_per_step <= 0.02%` of initial fluid
  7. Peak device memory `<= 12,288 MiB` (`12 GiB`, RTX A2000 limit)
  8. Physical activity check: nonzero window crossings (`counted > 0`) **OR** finite nonzero disk churning torque (`body_loads` disk torque finite)

---

## 3. Mandatory Health Gates (Full `3.0 s` / `5.0 s` Runs)

A run **counts** only if it passes EVERY gate below (preserving all `M1-050/RULES.md` gates plus `M1-109` guard health and `M1-084` reporting):

1. **Completion & solver acceptance:** `circulation.stopped is None`, `steps_done == steps`, `scene.acceptance.pass == true`, and `t_end >= 3.0 s` (within `1e-6 s`).
2. **Particle ledger & IDs:** `ledger_closes_every_step == true`, `max_abs_residual == 0`, `steps_not_closing == 0`, `steps_checked == steps_done`, `ids_unique == true`, `ledger.drained == series[-1][1]`, `max_escaped == 0`, `emit_deficit == 0`.
3. **Series integrity:** Time strictly increasing, cumulative count non-decreasing, `t[0] <= 1e-9`, no gap `> 1.5 * readback_interval_steps * dt_s`, all series & level values finite.
4. **No leak into solids (`M1-050` + `M1-067`):** `fluid_inside_housing_walls_end` present; fluid inside `collector_tank` and fluid inside `housing_walls` are each `<= 1.0%` of the particles counted at the window (checked over the whole run and over the steady window `[a, b]`). Fluid inside `disk` is reported, not gated.
5. **Runaway / speed-guard limit (`M1-081` / `M1-084`):** Excluded (runaway) particles `<= 1.0%` of initial fluid (`ledger.excluded / N_init <= 0.01`). Removed vs collected oil mass and ratio (`M1-084`) are always reported for both whole run and steady window.
6. **Wall-map guard health (`M1-109`, duration-scaled per 2026-12-24 amendment):** `ever_put_back_particles / N_init <= 1.0% * max(1.0, T_sim / 1.0 s)` (`<= 3.0%` at `3.0 s`; Leg-1 `0.30 s` stays `<= 1.0%`), `uses_per_step / N_init <= 0.02%`, AND net guard impulse `<= 1.0%` of bath weight `× T_sim` (reported alongside per-group totals).
7. **Exact geometry & scheme parity:** Matches `M1-050/RULES.md` base geometry (`verdict.py::role(case) == "base"`) and all spacings in the comparison share identical `wcsph` scheme fields (differing only in `spacing_m` and `FREE` size/sampling fields).

A run failing any gate receives status `fail_health` with all failing reasons listed; no run is silently dropped.

---

## 4. Steadiness & Extension Rules (`M1-050/RULES.md` Exact Parity)

- **Flow metric:** `Q = (particles counted at window between t_a and t_b) * dp^3 / (t_b - t_a)` in `mL/s`.
- **Steady window:** `t = 1.0 s` to `3.0 s`, divided into `8` equal blocks of `0.25 s` (linearly interpolated between readback rows, identical to `validation/runs/M1-035/verdict.py`).
  - `Q` = mean of the 8 block flows.
  - `U_stat = 2.36 * std_sample(8 blocks) / sqrt(8)` (`95%` confidence, `t_95,7 = 2.36`).
- **Steadiness criterion (both required):**
  - `flow_drift = |Q(2–3 s) - Q(1–2 s)| <= 14.0 mL/s`
  - `near_wall_level_drift = |mean_level(2–3 s) - mean_level(1–2 s)| <= 0.5 mm`
- **Optional `3–5 s` extension rule:**
  - For Stage A controls (`2.0 mm` or `1.5 mm`): if not steady over `1–3 s`, continue **once** to `5.0 s` and re-evaluate over `3–5 s`. If still not steady, status is `not_steady`.
  - For Stage B (`1.0 mm`): if not steady over `1–3 s`, **stop and return to the planner** before authorizing a `3–5 s` extension (an extra `~7–9 GPU-h` on RTX A2000).

---

## 5. Uncertainties & `U_num` for `(2.0, 1.5, 1.0) mm`

- **Experimental uncertainty:** `U_exp = 14.2 mL/s` (`9.9 mL/s` reported beside it).
- **Statistical uncertainty:** `U_stat(1.0)` from the 8 blocks of `base_1mm`.
- **Numerical uncertainty `U_num` (LLM-built first-order generalization of `M1-050/RULES.md`):**
  For spacing pair `(dp_coarse, dp_fine) = (1.5 mm, 1.0 mm)` with refinement ratio `r = 1.5 / 1.0 = 1.5`, the first-order Richardson extrapolation error bound is `1 / (r - 1) = 1 / 0.5 = 2`:
  $$U_{\text{num}} = 2 \, |Q(1.0) - Q(1.5)|$$
  - If a steady same-scheme `Q(2.0)` is also available, check monotonicity and rate-of-change shrinkage across `(2.0, 1.5, 1.0) mm`:
    - Let `a = Q(1.5) - Q(2.0)` (over `Δdp = 0.5 mm`) and `b = Q(1.0) - Q(1.5)` (over `Δdp = 0.5 mm`).
    - If `a * b >= 0` (monotonic) AND `|b| / 0.5 <= |a| / 0.5` (slope shrinks or stays equal): `U_num = 2 |Q(1.0) - Q(1.5)|`.
    - Otherwise (non-monotonic or non-shrinking): `U_num = max(2 |Q(1.0) - Q(1.5)|, max(Q(2.0), Q(1.5), Q(1.0)) - min(Q(2.0), Q(1.5), Q(1.0)))`.
  - If `Q(2.0)` is missing or not steady, `U_num = 2 |Q(1.0) - Q(1.5)|` with a note that `2.0 mm` did not verify the trend.
- **Base combined uncertainty (without `U_in`):**
  $$U_{\text{base}} = \sqrt{U_{\text{stat}}(1.0)^2 + U_{\text{num}}^2}, \qquad E(1.0) = Q(1.0) - 177.5\ \text{mL/s}$$
- **Input-assumption uncertainty `U_in`:** The four `M1-050` assumption tests (tank size, fill level, no-return, housing size) are **NOT** re-run in this study unless `base_1.0mm` is steady and the planner decides an overall `M1-050` verdict (`U_sim = sqrt(U_base^2 + U_in^2)`) is warranted.

---

## 6. Pre-Committed Outcome Ladder

Evaluated in strict priority order on the `cuda-floor-030` + `wall_map_sparse` sequence:

| Priority | Verdict | Exact Condition | Next Action |
| --- | --- | --- | --- |
| 1 | `fail_health` | `base_1mm` or required Stage A control `base_1.5mm` fails any Section 3 health gate (or `base_1mm` fails Leg-1 `0.30 s` safety gate) | Stop; diagnose root cause before further GPU spend |
| 2 | `not_steady` | `base_1mm` (or `base_1.5mm` after optional `5 s` extension) passes health gates but is not steady in its evaluation window | For `base_1mm`, return to planner to decide on `3–5 s` extension |
| 3 | `agrees_base_band` | `base_1mm` and `base_1.5mm` both count & steady, `|E(1.0)| <= U_exp` (`14.2 mL/s`), and `U_base <= U_exp` | Eligible for full `M1-050` verdict; planner decides whether to run the 4 `U_in` assumption tests |
| 4 | `gap_closed_partial` | `base_1mm` and `base_1.5mm` both count & steady, not `agrees_base_band`, and either `|E(1.0)| <= U_exp + U_base` (inside combined base uncertainty band / indeterminate) OR `|E(1.0)| < |E(1.5)|` with `|E(1.0)|` reduced by at least `U_exp` relative to `base_1.5mm` | Report film-resolution convergence gain; planner decides on `0.75 mm` / `U_in` / physics follow-up |
| 5 | `does_not_agree_base` | `base_1mm` and `base_1.5mm` both count & steady, `|E(1.0)| > U_exp + U_base`, and not `gap_closed_partial` | Base simulation misses `177.5 mL/s` beyond `U_exp + U_base` (note: `U_in` not included; adding `U_in` could only widen the band toward indeterminate, never toward `agrees`) |

Every report repeats the film-resolution caveat:
> *"At `1.0 mm`, the `~1.3 mm` disk oil film estimated by Leprince et al. (2012) is `~1.3` particles thick (barely above one layer); three spacings `(2.0, 1.5, 1.0) mm` do not by themselves prove asymptotic convergence order."*

---

## Changes

- **2026-12-24 (supervised round 57, planner ruling — flow-independent duration scaling of §3 Gate #6):** `M1-109`'s `ever_put_back <= 1.0%` threshold was defined for **`1.0 s`** (`0.8426%` at `1.0 s` on `2.0 mm`), whereas `ever_put_back` is a cumulative lifetime particle counter that grows with rotating-disk turnover over **`3.0 s`**. Audit of archived accepted legacy `SCHEME.json` (`cfl = 0.25`, dense `f32` wall maps) `3.0 s` runs confirms even legacy exceeds `1.0%` over `3.0 s` (`base_2mm`: `9,050` = `2.630%`; `base_1.5mm`: `13,331` = `1.651%`, `uses_per_step = 0.00491%`, impulse `0.099%`), while `R26/A133` Stage A controls on `cuda-floor-030` + `wall_map_sparse` improve on legacy across every guard metric (`base_2mm`: `8,202` = `2.384%`, `uses_per_step = 0.00472%`, impulse `0.069%`; `base_1.5mm`: `12,109` = `1.500%`, `uses_per_step = 0.00361%`, impulse `0.041%`). Amended §3 Gate #6 for runs with `T_sim > 1.0 s` to `ever_put_back_particles / N_init <= 1.0% * max(1.0, T_sim / 1.0 s)` (`<= 3.0%` at `3.0 s`) together with the duration-invariant limits `uses_per_step / N_init <= 0.02%` and net guard impulse `<= 1.0%` of bath weight `× T_sim`. Leg-1 `0.30 s` safety gate remains strictly `<= 1.0%`. This change is purely duration-scaling of a cumulative counter and does not depend on any simulated flow.

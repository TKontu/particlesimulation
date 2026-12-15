# M1-099: Exact-wall map crossing cure (`shift_wall_tangent_symmetric` + `wall_map_inward_damping`, opt-in)

LLM-built (R26/A29 executor), not expert-reviewed. Rules: [RULES.md](RULES.md), committed before any GPU validation run (`059667d`). Runs at revision `059667d` on leased RTX A2000 cards (#2 and #4; GPU 3 paused), one run per setting, nothing tuned, no flow compared with a measurement.

## Verdict: wall blocker for M1-035 NOT cleared (stopped before Stage 3)

**The Category E pair (`shift_wall_tangent_symmetric: true` + `wall_map_inward_damping: true`) completely closes wall crossings on both the rotating disk (`-99.96 %` disk guard uses) and the flat-plate jet (`0` behind plate without guard, `0` guard uses over 0.96 s), but `wall_map_inward_damping: true` (unconditional `beta = 1` for `du > 0`) over-repels incoming flow and fails BOTH the Stage 1 primary gate and the Stage 2 jet wall-force gate:**

1. **Stage 1 primary (`splash_4mm_both`, 0.15 s) FAILS torque (`0.0731 N m` vs `>= 0.10 N m` limit):** `wall_map_inward_damping` collapses dipped rim cover from `48.2 %` to `13.5 %` mean (`8.8 %` last) and drops disk torque by 47 % vs `shift_wall_tangent_symmetric` alone (`0.1380 N m`).
2. **Stage 2 flat-plate jet (`jet_map_both` & `jet_guard_both`, 0.96 s) FAILS wall force (`0.7837 +- 0.0060` vs `1.00 +- 0.05` limit):** unconditional `beta = 1` produces massive acoustic repulsion (`rho * c * du ~ 220 kPa >> 0.5 rho U^2 = 3.9 kPa`) in the stagnation zone, bouncing the incoming jet off the plate, opening a `7.35 %` wall gap (`0.0735`, limit `< 0.0265`), and collapsing the pressure layer (`-0.1919`, limit `< 0.065`).
3. **Stopped before Stage 3 (`splash_2mm_both`)** per the pre-committed Stage 3 gate in [RULES.md](RULES.md) (total device time `1.82 h`, well under the `3.0 h` cap).

**Key positive finding from the 4 mm split:** **`shift_wall_tangent_symmetric: true` ALONE (`splash_4mm_sym`) passes EVERY Stage 1 4 mm check** — cutting disk guard uses by **`-97.94 %`** (`5 657` vs `274 700`), keeping distinct particles ever put back at `0.318 %` (`132`), preserving healthy dipped rim cover (`48.2 %` mean / `39.6 %` last) and disk torque (`0.1380 N m >= 0.10 N m`, higher than M1-098 `A1`'s `0.117 N m`), with clumps `2.06 / 2.82 %` (`<= 5 %`) and solid-wall depth `0.0586 dp` (`<= 0.5 dp`).

seen: [summary.json](summary.json), [results.png](results.png), [raw_sha256.txt](raw_sha256.txt).

![M1-099 validation summary: (a) 4 mm splash disk guard uses cut 97.9 percent by sym alone and 99.96 percent by both; (b) 4 mm splash torque and dipped rim cover showing sym alone passes at 0.138 N m and 48.2 percent rim cover while damp blows the film off to 13.5 percent and 0.073 N m; (c) flat-plate jet wall force dropping to 0.784 with both flags vs 1.00 +- 0.05; (d) flat-plate jet guard uses per step dropping to 0.000 percent across all windows](results.png)

## 1. Implementation and Unit/GPU Tests

Two orthogonal opt-in flags were added to `WcsphParams` in `crates/particlesimulation/src/wcsph.rs` (default `false`, omitted from serialized JSON when `false`, existing defaults bit-identical):
- **`shift_wall_tangent_symmetric: bool`** (`wall_mode == 3` in `kernels/wcsph.cu` `particle_shift_impl<true>`): requires `exact_wall_map: true` and `particle_shifting > 0.0`; mutually exclusive with `no_shift_at_walls` and `shift_tangent_at_walls`. Where `S > 0` and `|G| > 1e-12 / h`, unconditionally projects out the entire wall-normal shift component (`ex -= dn * nx; ey -= dn * ny; ez -= dn * nz;`), keeping tangential shifting active and bulk (`S == 0`) bit-identical.
- **`wall_map_inward_damping: bool`** (`kernels/wall_map.cu` `wall_map_rates_impl<R>` for both `double` and `float`, plus host oracle `wall_rates` in `crates/particlesimulation/src/wall_map.rs`): requires `exact_wall_map: true`. When `riemann_dissipation_limiter` is `true`, uses `beta = 1` for `du > 0` and `beta = 0` for `du <= 0` at `exact_wall_map` only, leaving fluid-fluid pairs unchanged.

Verified in `crates/particlesimulation/tests/wall_map_cure.rs` (3 host tests + 2 GPU tests in both `f64` and `f32`, all passing).

## 2. Stage 1 — Small Checks

### Still water (`0.50 s`, `exact_wall_map` + both flags, `particle_shifting: 2.0`, `riemann_dissipation_limiter: true`)

| run | `density_rate_from_new_velocity` | max pressure error (`<= 2 %`) | behind wall (`0`) | residual speed (`<= 1 mm/s`) | pass |
| --- | --- | ---: | ---: | ---: | --- |
| `still_both` (initial) | `false` | `0.653 %` (ok) | `0` (ok) | `22.68 mm/s` (missed) | fail |
| `still_both_neworder` | `true` | `0.630 %` (ok) | `0` (ok) | `23.01 mm/s` (missed) | fail |

Pressure (`<= 0.65 %`) and containment (`0` behind walls across all steps) are clean; the `~23 mm/s` residual speed is undamped interior sloshing from `riemann_dissipation_limiter: true` + `damping_end_s: 0.30` (both update orders give the same amplitude).

### 2 mm rotating ring (`exact_wall_map` + both flags)

- **`ring_2mm_both`:** **`D = 0.8717`** (target `0.85–0.90` -> **pass**; `D_28ms = 1.088`), deepest oil in wall **`-0.4056 dp`** (`0` behind wall, limit `<= 0.5 dp` -> **pass**), `oil_inside_gap: true`, `stopped: null`, `28.3 s`.

### 4 mm splash sanity & split (`0.15 s`, `11 000` steps, `exact_wall_map` + `wall_map_guard`, vs M1-097 baseline)

All three runs completed `0.15 s` cleanly (`stopped: null`, `0` excluded runaways, `194 MiB` peak VRAM, `0` housing/tank guard uses, `0.000 dp` solid tank/housing depth in both window-excluded and legacy M1-064 `deepest()`).

| run | flags | disk guard uses | cut vs M1-097 (`>= 90 %`) | ever put back | impulse share | torque `>= 0.10 N m` | clumps `<= 5 %` (mean / last) | dipped rim (info, mean / last) | deep disk `<= 0.5 dp` | Stage 1 verdict |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| M1-097 baseline | neither | `274 700` | — | `370` (`0.89 %`) | — | `0.201 N m` | `0.16 / 0.12 %` | `47.6 %` | `0.095 dp` | baseline |
| **`splash_4mm_both`** (primary) | `sym + damp` | **`112`** | **`-99.96 %`** | **`8` (`0.019 %`)** | `0.025 %` | **`0.0731 N m` (FAIL)** | `2.45 / 3.15 %` | **`13.5 / 8.8 %`** | `0.029 dp` | **FAIL (torque)** |
| **`splash_4mm_sym`** | `sym` alone | **`5 657`** | **`-97.94 %`** | **`132` (`0.318 %`)** | `0.375 %` | **`0.1380 N m` (PASS)** | `2.06 / 2.82 %` | **`48.2 / 39.6 %`** | `0.059 dp` | **PASS** |
| **`splash_4mm_damp`** | `damp` alone | `201 682` | `-26.58 %` | `183` (`0.441 %`) | `0.784 %` | `0.1524 N m` | `0.38 / 0.52 %` | **`18.7 / 22.0 %`** | `0.032 dp` | fail (cut) |

## 3. Stage 2 — Flat-Plate Jet (`0.96 s`, `28 161` steps, parallel on RTX A2000 #2 & #4)

`jet_map_both` (no guard) and `jet_guard_both` (with guard) produced **bit-identical** results because **zero particles ever crossed the plate** (`0` behind plate at every step, `0` guard uses).

| check | limit | M1-087 (`map & guard`, full shift) | M1-094 (`map & guard`, 1-sided tang.) | M1-099 `jet_map_both` (no guard) | M1-099 `jet_guard_both` (with guard) |
| --- | --- | --- | --- | --- | --- |
| behind plate at once | `<= 4` | `550` (no guard, not kept) | `745` (no guard, not kept) | **`0` (kept)** | **`0` (kept)** |
| wall force / momentum flux | `1.00 +- 0.05` | `1.029 +- 0.003` (kept) | `1.069 +- 0.002` (not kept) | **`0.7837 +- 0.0060` (not kept)** | **`0.7837 +- 0.0060` (not kept)** |
| wall gap (0.15–0.30 s) | `< 0.0265` | `0.029 +- 0.005` (cannot be told) | `0.0229 +- 0.0014` (kept) | **`0.0735 +- 0.0024` (not kept)** | **`0.0735 +- 0.0024` (not kept)** |
| pressure layer | `< 0.065` | `0.023 +- 0.015` (kept) | `0.015 +- 0.007` (kept) | **`-0.1919 +- 0.0068` (not kept)** | **`-0.1919 +- 0.0068` (not kept)** |
| clumps at plate (`>= 0.10 s`) | `<= 5 %` | `0.0 %` (kept) | `0.001 %` (kept) | **`0.062 %` (kept)** | **`0.062 %` (kept)** |
| guard: uses/step | `<= 0.1 %` | `0.095 %` (met) | `0.0051 %` (met) | — | **`0.000 %` (`0` uses, met)** |
| guard: ever put back | `<= 1 %` | `0.59 %` (met) | `1.005 %` (missed) | — | **`0.000 %` (`0`, met)** |
| guard: impulse / jet | `<= 1 %` | `0.005 %` (met) | `0.0096 %` (met) | — | **`0.000 %` (met)** |
| guard: growth (last 0.1 s / whole) | `<= 1.2x` | `2.06x` (missed) | `2.26x` (missed) | — | **`0.0x` (none, met)** |

## 4. Physical Diagnosis & Proposed Next Step (LLM-built; the planner decides)

Both Stage 1 (`splash_4mm_both`) and Stage 2 (`jet_*_both`) reveal the **exact same mechanism**:
- **Why unconditional `wall_map_inward_damping` (`beta = 1` for all `du > 0`) fails:** `beta = 1` multiplies every inward approach speed by the full acoustic impedance `rho * c` (`~88 500 Pa/(m/s)` in oil, `~40 000 Pa/(m/s)` in the water jet). In the jet stagnation zone (`v_n ~ 2.8 m/s`), this creates an artificial `~220 kPa` cushion that bounces the jet off the plate (`7.35 %` gap, `0.784` wall force). On the rotating disk (`8.4 m/s` rim), normal fluctuations and ~1 % curved-rim map errors create ~10 kPa outward kicks that blow the oil film off the dipped rim (`13.5 %` cover, `0.073 N m` torque).
- **Why `shift_wall_tangent_symmetric` alone succeeded on 4 mm splash (`splash_4mm_sym`):** removing both inward and outward normal shift eliminates `-97.94 %` of disk guard uses while preserving the dipped rim film (`48.2 %`) and disk torque (`0.1380 N m`).
- **Proposed next step (M1-100):**
  1. Test **`shift_wall_tangent_symmetric: true` ALONE** (without `wall_map_inward_damping`) on the flat-plate jet (checking whether removing M1-094's outward ratchet returns wall force to `~1.02–1.03` inside `1.00 +- 0.05`) and on the bounded 2 mm splash case (checking whether `-98 %` guard cut alone brings 2 mm splash under all 4 guard backstop limits!).
  2. If slow zero/negative-pressure film drift still needs damping on the jet or 2 mm disk, gate wall-normal inward damping to **very close distance (`d < 0.5 dp`) and/or low pressure (`p <= 0`) and/or a small capped `beta`** (e.g., `beta_max ~ 0.05–0.1` instead of `1.0`) so it never repels high-speed stagnation flow or blows off the dipped rim.

## 5. Cost and Reproducibility

- **Device time (RTX A2000 #2 & #4):** `1.82 h` total across GPU unit tests (`2 m`), Stage 1 (`15 m`), and Stage 2 (`92 m` across both cards; `46 m` wall clock in parallel) — within the `3.0 h` cap.
- **Reproducibility:** `validation/runs/M1-099/analyse.py` run twice against `/work/particlesimulation/.agent-runs/R26/M1-099-out` produces byte-identical `summary.json`, `raw_sha256.txt`, and `results.png`.

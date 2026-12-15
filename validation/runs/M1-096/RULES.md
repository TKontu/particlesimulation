# M1-096: rules, fixed before any GPU validation run

LLM-built (R26/A26 executor), not expert-reviewed. A later change needs a dated note at the end.

**Question.** Does a Marrone-gated two-sided density reset (`wcsph.density_reset_two_sided = true`, run from `t = 0` at the SPHinXsys advection-step interval) cure folded-surface thinning on the M1-093 falling-cube case (`0.004 m`, `2.0 s`), both alone (`noshift`) and combined with `density_follows_shift = first_term` (`shift`), while passing still water (`tank_h40`) and the 2 mm ring?

## Known when this was written

- M1-093 (`validation/runs/M1-093/NOTES.md`, `summary.json`, `reset_check.json`): folded surface oil is `exists, large` (`10.21 pp` calm-window `Delta_fold` in `noshift`, `12.11 %` `surf` vs `1.90 %` `never`; `5.70 pp` in `shift` on top of `9.17 pp` shifting thinning).
- M1-095 (`validation/runs/M1-095/NOTES.md`): `density_follows_shift = first_term` passes closed box (with wall-shift protection) and 2 mm ring (`exact_wall_map = true`, drag `D = 0.8676`, deepest oil in wall `0.0064` spacings, mean false pressure `+12.14 kPa`, `inner` gap `-0.149 %`).
- M1-064 (`validation/runs/M1-064/NOTES.md`): one-sided density reset (`max(rho0 * S, rho0)`) at the SPHinXsys advection-step interval `round(0.25 * h / U / dt)`.
- M1-078 (`crates/particlesimulation/src/wcsph.rs`, `kernels/wcsph.cu`): Marrone et al. (2010) free-surface detector (`ps_surface_flags`, `lambda_lo = 0.2`, `lambda_hi = 0.75`, normal scan `H = 1.33 dp`, `2h` surface band).
- **Not seen:** any GPU validation run with `density_reset_two_sided = true`.

## Premises (checked on host before coding or any GPU validation run)

1. **`launch_density_reset` and `ps_surface_flags` (`crates/particlesimulation/src/wcsph.rs`, `kernels/wcsph.cu`, `kernels/wall_map.cu`): true.**
   - `ps_surface_flags` / `ps_surface_flags_f32` builds `M_i = sum_j V_j (-W'/r) d_ij d_ij^T` and `g_i = sum_j V_j (-W'/r) d_ij` over fluid and wall neighbours, flags `lambda < 0.2`, excludes `lambda > 0.75`, and scans the `45 deg` / `H = 1.33 dp` normal cone in between. The `2h` free-surface band is any particle with `surface[i] != 0` or a fluid neighbour `j` with `surface[j] != 0` within `< 2h`.
   - `launch_density_reset` computes `S = (W(0) + sum_f W + wall_weight * sum_w W) / sigma0` with wall particles (`ps_density_reset` / `ps_kernel_sum`) or exact-wall maps (`ps_wall_map_sums` + `ps_wall_map_kernel_sum`). Exact-wall maps already store `G` and `T` (`ps_wall_map_surface_sums`), which are the exact wall integrals of `g` and `M` for `ps_surface_flags_map`.
2. **Stored M1-093 `noshift` states (`0.22 s` peak-hole splash and `0.00–0.30 s` first-fold transitions): true.**
   - At `t = 0.22 s`, all `29` unflagged `open_surface` particles (`y in [0.2928, 0.2983] m`, `x in [0.2651, 0.2978] m`) and all `35` unflagged `near_open_surface` particles (`y in [0.2878, 0.2981] m`, `x in [0.2712, 0.2976] m`) are splash oil jammed into the top-right corner of the closed tank with `0.2 <= lambda <= 0.75` whose scan cone is blocked by corner wall particles; raw two-sided reset would set `-3.09` to `-0.84 MPa` (median `-2.48 MPa`) on those 29 particles.
   - Across `0.00–0.30 s`, of `9 587` first-fold transitions (leaving Marrone's `2h` band into the interior), `81.7 %` have `S < 1.0` and `74.5 %` have `S < 0.9887` (`p_reset < -100 kPa`; median `S = 0.848`, `-1.35 MPa`; 5th pct `S = 0.580`, `-3.72 MPa`).

## Exact reset rule, clamp, and interval

- **Rule (`wcsph.density_reset_two_sided = true`, requires `density_reset_interval_steps > 0`):**
  - Inside the Marrone `2h` free-surface band (`surface[i] != 0` or any fluid neighbour with `surface[j] != 0` within `< 2h`): keep one-sided `rho_i = max(rho0, rho0 * S_i)`.
  - Outside the `2h` band (interior): two-sided `rho_i = max(rho_min, rho0 * S_i)`, where `rho_min = eos_density(tensile_pressure_floor_pa, rho0, c0)` when `tensile_pressure_floor_pa` is set, and `0.0` (unclamped `rho0 * S_i`) when `tensile_pressure_floor_pa` is `None`.
  - Why this clamp: `tensile_pressure_floor_pa` (`-100 kPa` in M1-093 / splash, `0 Pa` in the 2 mm ring) is already the solver's published cavitation floor (M1-017 / M1-073). Clamping the carried reset density at the same floor prevents misflagged corner-splash particles and freshly folded particles from receiving `-2.3` to `-3.7 MPa` in carried density while still allowing interior thin oil to reset down to `-100 kPa` and pull together.
  - Default `false` leaves all existing runs bit-identical. Flag lifecycle: remove or promote when M1-035 settles the scheme in M1-032.
- **Interval (SPHinXsys advection-step convention, same as M1-064, not tuned):** `N = round(0.25 * h / U / dt)`:
  - Still water (`tank_h40`): `h = 0.00375 m`, `U = sqrt(2 g H) = 1.4007 m/s`, `dt = 6.0845e-5 s` -> **`11` steps** (`11.00`).
  - 2 mm ring (`ring_2mm_map_first_term`): `h = 0.003 m`, `U = omega * r_inner = 8.430 m/s`, `dt = 6.9153e-6 s` -> **`13` steps** (`12.86`, same as M1-064).
  - M1-093 falling-cube (`0.004 m`, `2.0 s`): `h = 0.006 m`, `U = |v0| = sqrt(1^2 + 3^2) = 3.1623 m/s`, `dt = 1.3636e-5 s` -> **`35` steps** (`34.79`).

## Cases, baselines, and checks

Baselines are reused read-only (not rerun): M1-093 `noshift` and `shift` (stored raw states), M1-095 `ring_2mm_map_first_term`, M1-083 `tank_none`.

| # | Case | Settings added over baseline | Pass limits |
| --- | --- | --- | --- |
| 1 | `tank_two_sided` | `cases/hydrostatic/tank_h40.json` + `density_reset_interval_steps = 11`, `density_reset_two_sided = true` | All M1-080 limits: worst pressure error `<= 2 %`, residual speed `<= 0.0099 m/s`, `0` particles behind wall, mass delta `0` |
| 2 | `ring_2mm_map_first_term_two_sided` | M1-095 `ring_2mm_map_first_term` + `density_reset_interval_steps = 13`, `density_reset_two_sided = true` | Drag `D` (first 14 ms) in `0.75–1.25`, deepest oil in wall `<= 0.5` spacings, mass delta `0` |
| 3 | `fall_noshift_two_sided` | M1-093 `noshift` + `density_reset_interval_steps = 35`, `density_reset_two_sided = true` | Finishes cleanly to `2.0 s` without stopping; calm-window (`1.50–2.00 s`) `Delta_fold` cut by `>= 70 %` (below `3.0 pp` vs M1-093's `10.21 pp`); clumps `< 5 %`; deepest oil in wall `<= 0.5` spacings; report `clean` gap, trapped holes, pressure scatter, and cost |
| 4 | `fall_shift_first_term_two_sided` (only if #3 passes) | M1-093 `shift` + `density_follows_shift = first_term`, `density_reset_interval_steps = 35`, `density_reset_two_sided = true` | Finishes cleanly to `2.0 s` without stopping; calm-window `Delta_fold < 3.0 pp` and `clean` gap sharply reduced vs M1-093 `shift` (`13.65 %`); clumps `< 5 %`; deepest oil in wall `<= 0.5` spacings |

## Outcome table

| Outcome | Condition | What follows |
| --- | --- | --- |
| **Pass (full cure)** | Cases 1, 2, 3, and 4 all pass their limits | Ready to pair `density_reset_two_sided` + `first_term` (+ M1-094 wall shifting) toward M1-035 |
| **Pass noshift, fail combined** | Cases 1, 2, 3 pass, Case 4 fails (stops, wall leak, or high `clean` gap / clumps) | Two-sided reset cures folded surface oil, but interaction with `shift + first_term` needs a fix (e.g. wall-shift protection from M1-094) before M1-035 |
| **Fail folded-surface cure** | Case 3 stops, or calm-window `Delta_fold >= 3.0 pp`, or clumps `>= 5 %` / wall penetration `> 0.5` spacings | Skip Case 4; Marrone-gated two-sided reset at the advection-step interval does not cure folded-surface thinning safely |
| **Fail regression** | Case 1 (still water) or Case 2 (2 mm ring) fails any limit | Do not adopt; diagnose regression before any splash run |

## Forecast

- **Case 1 (still water):** passes all M1-080 limits (pressure error `~0.5–1.0 % <= 2 %`, residual speed `< 1 mm/s`, 0 behind wall, 0 mass delta).
- **Case 2 (2 mm ring):** since `tensile_pressure_floor_pa = 0.0`, the two-sided reset clamps at `rho0` (equivalent to one-sided reset); passes with drag `D ~ 0.86–0.89` (inside `0.75–1.25`), deepest oil in wall `< 0.05` spacings, 0 mass delta.
- **Case 3 (`fall_noshift_two_sided`):** finishes to `2.0 s` cleanly; calm-window `Delta_fold` drops from `10.21 pp` to `~0.5–2.5 pp` (`>= 75 %` reduction, passing `< 3.0 pp`), with slightly higher pressure scatter during violent splash (`0.1–0.4 s`) from `-100 kPa` interior resets; clumps `< 1 %`, deepest oil in wall `< 0.2` spacings; cost `~1.05–1.15x` M1-093 `noshift` (`~0.33 h`).
- **Case 4 (`fall_shift_first_term_two_sided`):** finishes to `2.0 s` cleanly; calm-window `clean` gap drops from `13.65 %` (M1-093 `shift`) to `< 3 %` and `Delta_fold < 2.5 pp`; clumps `< 1 %`, deepest oil in wall `<= 0.5` spacings; cost `~0.45 h`.

## Cost

About `~0.9–1.2` device hours total on leased RTX A2000 cards `#2` and `#4` (cap `2.5` device hours).

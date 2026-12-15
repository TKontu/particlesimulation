# M1-099: rules, fixed before any GPU validation run

LLM-built (R26/A29 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one. Main path (walls) to M1-035.

## Question

Does M1-098's Category E (C + A) exact-wall map crossing cure — symmetric wall-tangent particle shifting (`shift_wall_tangent_symmetric: true`) combined with wall-only inward acoustic Riemann damping (`wall_map_inward_damping: true`) — eliminate the wall-crossing mechanism on `exact_wall_map` without inducing M1-094's outward ratchet on the flat-plate jet (`1.00 +- 0.05` force) or M1-098's film detachment on the rotating disk, and does it pass all four `wall_map_guard` backstop limits and splash checks on the bounded 2 mm splash run to 0.30 s so that the wall blocker for M1-035 is cleared?

## Known when this was written (not blind)

- **M1-098 (PR #223):** On `exact_wall_map` + `wall_map_guard`, inward particle shifting drives `85.4 %` of positive inward displacement on the 2 mm disk (`93.5 %` rim, `90.0 %` faces; `226 048` events) and `99.84 %` on the flat-plate jet (`7 570` events), due to the `t = 1 + 0.2 (W/w_dp)^4` fluid-vs-wall asymmetry in `particle_shift_impl<true>`. Once inward shifting is removed, slow inward velocity in zero/negative-pressure films (`89.6 %` of disk crossings at `p < 0`, `100 %` of jet crossings at `|p| < 500 Pa`) still crosses `d = 0` because `riemann_dissipation_limiter` suppresses wall-normal damping by ~100–500x. Semi-analytic walls are ruled out (`85.1 %` smooth surfaces).
- **M1-094:** One-sided inward shift clipping (`shift_tangent_at_walls`) raised flat-plate jet wall force to `1.069` (limit `1.00 +- 0.05`) via an outward ratchet.
- **M1-098 A2/A3:** Wall suction clamping (`wall_pressure_non_negative`) detached the rim film and dropped 4 mm splash torque to `0.059 N m`.
- **M1-097:** `exact_wall_map` + `wall_map_guard` (baseline full shifting) on 4 mm splash (0.15 s) had `274 700` disk guard uses (`276 802` total), torque `0.154 N m`, clumps `0.45 %`; on 2 mm splash (0.30 s) had `25.81 %` distinct particles ever put back (limit `<= 1 %`) and `0.506 %/step` guard uses (limit `<= 0.1 %/step`), failing the backstop criteria.
- **No flow has been computed with `shift_wall_tangent_symmetric` or `wall_map_inward_damping`.**

## Premises, checked before any GPU validation run

1. **Both flags are opt-in (`false` by default, omitted from serialized JSON when `false`), leaving existing defaults bit-identical.**
2. **Kernel & host oracle parity verified on GPU (`crates/particlesimulation/tests/wall_map_cure.rs`, both `f64` and `f32`):**
   - `shift_wall_tangent_symmetric` (`wall_mode == 3` in `particle_shift_impl<true>`) unconditionally zeroes both inward (`dn < 0`) and outward (`dn > 0`) wall-normal shift components where `S > 0` and `|G| > 1e-12 / h`, preserving tangential shifting and leaving bulk (`S == 0`) bit-identical.
   - `wall_map_inward_damping` in `wall_map_rates_impl<R>` gives full `beta = 1` for `du > 0` (matching `limiter = false`), `beta = 0` bit-identical to baseline for `du <= 0`, and leaves fluid-fluid pairs untouched.
3. **Validation rules:** `shift_wall_tangent_symmetric` requires `exact_wall_map: true` and `particle_shifting > 0.0` and is mutually exclusive with `no_shift_at_walls` and `shift_tangent_at_walls`; `wall_map_inward_damping` requires `exact_wall_map: true`.

## Staged runs and gating (leased RTX A2000 cards #2 and #4; GPU 3 paused)

Hard device-time cap: **3.0 h**. Raw outputs live outside git in `/work/particlesimulation/.agent-runs/R26/M1-099-out`; every raw file's SHA-256 is recorded in `validation/runs/M1-099/raw_sha256.txt`.

### Stage 1 — Small checks (~0.25 h)

| run | case | settings | pass criteria |
| --- | --- | --- | --- |
| `still_both` | `tank_h40` (`0.50 s`, `damping_end_s: 0.30`, `riemann_dissipation_limiter: true`, `particle_shifting: 2.0`) | `exact_wall_map` + both flags | pressure error `<= 2 %`, `0` behind wall, max speed `<= 1 mm/s` |
| `ring_2mm_both` | M1-080 `ring_2mm_map` | `exact_wall_map` + both flags | `D` in `0.85–0.90`, wall depth `<= 0.5 dp` |
| `splash_4mm_both` | M1-097 `both_4mm` (`0.15 s`) | `exact_wall_map` + `wall_map_guard` + both flags (primary) | completes `0.15 s` cleanly, disk guard uses cut `>= 90 %` vs M1-097 (`274 700`, i.e., `<= 27 470`), clumps near disk `<= 5 %`, torque `>= 0.10 N m`, solid-wall depth `<= 0.5 dp` |
| `splash_4mm_sym` | M1-097 `both_4mm` (`0.15 s`) | `exact_wall_map` + `wall_map_guard` + `shift_wall_tangent_symmetric` alone | ablation (split effect) |
| `splash_4mm_damp` | M1-097 `both_4mm` (`0.15 s`) | `exact_wall_map` + `wall_map_guard` + `wall_map_inward_damping` alone | ablation (split effect) |

### Stage 2 — Flat-plate jet (0.96 s, M1-087/M1-094 case, ~0.45 h)

Run in parallel on A2000 #2 and #4:
- `jet_map_both`: M1-080 `jet_on_map` (without guard) + both flags.
- `jet_guard_both`: M1-087 `jet_on_guard` (with guard) + both flags.

Limits (from M1-080 / M1-087 / M1-094):
- Wall force: `1.00 +- 0.05` (with half-range) — specifically checking cure of M1-094's `1.069` outward ratchet.
- Wall gap (0.15–0.30 s): `< 0.0265` (with half-range); pressure layer `< 0.065`.
- Clumps at plate (`>= 0.10 s`, within 2 dp): `<= 5 %`.
- Behind-plate count without guard: `<= 4` kept, `>= 48` not kept, between cannot be told.
- All 4 guard backstop limits on `jet_guard_both`: uses/step `<= 0.1 %`, ever put back `<= 1 %`, impulse `<= 1 %`, late-window growth (`last 0.1 s / whole`) `<= 1.2x` (or `< 0.001 %` counts as none).

### Stage 3 — Bounded 2 mm splash check (0.30 s, ~1.2 h)

- **Gate:** run Stage 3 **only if** Stage 1 passes AND Stage 2 jet wall force is within `1.00 +- 0.05`. If Stage 1 fails or jet wall force misses `1.00 +- 0.05`, stop before Stage 3 and report why.
- **Case (`splash_2mm_both`):** identical to M1-097 `both_2mm` (`exact_wall_map: true`, `wall_map_guard: true`, mirror wall velocity, full splash settings) PLUS `shift_wall_tangent_symmetric: true` and `wall_map_inward_damping: true`. Neither `first_term` nor `density_reset_two_sided` is enabled (wall cure isolated).
- **Saved states:** `full.state` saved at `0.25 s` (`full_025.state`) and `0.30 s` (`full.state`).
- **Limits:**
  - All 4 guard backstop limits: uses/step `<= 0.1 %`, ever put back `<= 1 %`, guard impulse over total wall impulse `<= 1 %`, growth in `0.25–0.30 s` vs `0.15–0.20 s` `<= 1.2x` (and also report `0.25–0.30 s` vs whole run; if `0.25–0.30 s < 0.001 %`, growth counts as none).
  - Disk vs housing vs collector tank guard breakdown.
  - Solid-wall depth: `<= 0.5 dp` (both window-excluded solid tank + disk + housing AND legacy M1-064 `deepest()`).
  - Excluded runaways `<= 1 %`, clumps near disk `<= 5 %`, torque (mean from 0.10 s) `>= 0.10 N m`, window oil `>= 1 mL`.
  - Dipped rim cover (report-only per proposed decision 0020), bath spread, bath false pressure, elapsed time, and peak VRAM.

## Outcome table

| result | verdict on wall blocker for M1-035 |
| --- | --- |
| Stage 1 passes, Stage 2 jet force in `1.00 +- 0.05`, Stage 3 reaches 0.30 s with all 4 guard backstop limits and all required splash limits met | **Wall blocker cleared** — proceed to combined check with bath-spread fixes (M1-095/M1-096) |
| Stage 1 or Stage 2 jet wall force fails | **Stopped before Stage 3** — wall blocker not cleared; report cause |
| Stage 3 runs but misses a guard backstop limit or required splash limit | **Wall blocker not cleared** — report failing metric and remaining crossing mechanism |

## Forecast (written before any GPU validation run)

- **Stage 1:**
  - Still water: passes (`< 0.6 %` pressure error, `0` behind wall, `< 0.2 mm/s`).
  - 2 mm ring: passes (`D ~ 0.87–0.89`, `0` behind wall).
  - 4 mm splash: `splash_4mm_sym` cuts disk guard uses by ~80–90 %; `splash_4mm_damp` alone cuts by ~30–60 %; `splash_4mm_both` cuts by `>= 95 %` (`< 15 000` uses vs `274 700`), keeps clumps `< 1 %`, torque `~0.14–0.16 N m`, wall depth `<= 0.2 dp`.
- **Stage 2 (jet):** symmetric tangential projection eliminates M1-094's outward ratchet so wall force returns to `1.00–1.03` (inside `1.00 +- 0.05`), clumps stay `< 1 %`, behind-plate leak without guard drops sharply (`< 20`), and guard backstop limits pass.
- **Stage 3 (2 mm splash):** guard uses/step drops from `0.506 %` to `< 0.02 %`, distinct particles ever put back drops from `25.81 %` to `< 1 %` (tightest check: disk rim edge particles), impulse `< 0.1 %`, late-window growth `<= 1.2x` (or `< 0.001 %`), torque `~0.13–0.15 N m`, clumps `< 1 %`, solid-wall depth `<= 0.2 dp`.

## Notes added later

- **2026-12-15:** Because `still_both` (with `riemann_dissipation_limiter: true`, `particle_shifting: 2.0`, `density_rate_from_new_velocity: false`) had `22.68 mm/s` residual speed at `0.50 s`, an additional check `still_both_neworder` (`density_rate_from_new_velocity: true`) was run to rule out forward-Euler acoustic growth; it also had `23.01 mm/s` residual speed (`0.65 %` pressure error, `0` behind wall), confirming the residual speed is from undamped sloshing under `riemann_dissipation_limiter: true` + `damping_end_s: 0.30` rather than wall crossing. Both runs are reported in `NOTES.md` and `summary.json`.
- **2026-12-15:** Per the pre-committed Stage 3 gate, Stage 3 (`splash_2mm_both`) was **not run** because both Stage 1 primary (`splash_4mm_both`: torque `0.0731 N m < 0.10 N m`) and Stage 2 (`jet_map_both` / `jet_guard_both`: wall force `0.7837 +- 0.0060` outside `1.00 +- 0.05`) failed.

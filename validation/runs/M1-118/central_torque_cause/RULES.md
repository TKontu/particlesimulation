# Rules: central viscosity `splash_4mm` torque +13.2% and film end-of-run cause

LLM-built (R26/A83), not expert-reviewed. Written and committed before running any GPU ablation.
Item: [M1-118](../../../../backlog/items/M1-118.md) step 3; foundation of
[decision 0033](../../../../docs/decisions/0033-cost-of-a-trusted-second.md).
Follow-up to [central_set_result](../central_set_result/NOTES.md) (exit 11 `cannot be told`).

## Questions

`central_set` left two open `cannot be told` questions for `viscosity_form: monaghan_central` with
`exact_wall_map`:

1. **Part 1 (`splash_4mm`, archived data only, zero GPU):** Why does disk steady torque rise by
   **+13.2 %** (95 % CI +11.9 to +14.5 % over 6 memory orders each, wholly above the +7.6 %
   missing-moment desk-study bound) while memory-order scatter collapses 25x (1.23 % to 0.05 %)?
2. **Part 2 (`film_thin` and `film_roll`, archived data + 2-run RTX A2000 ablation):** Why do both
   film cases reach `t = 1.25 s` under `monaghan_central` (while `film_thin` misses its torque
   limit by +130.8 % and `film_roll` throws off 795 particles and misses its torque limit by
   -11.85 %), whereas locked `morris` stopped early on the `0.3 c0 = 3.0 m/s` speed guard?

No solver code (`crates/`, `kernels/`), case limits, defaults, or `SCHEME.json` is modified.

## Part 1: `splash_4mm` diagnostic protocol (archived data)

Inputs: all 12 archived runs (`splash_4mm_without_1..6` and `splash_4mm_with_1..6`) under
`/work/particlesimulation-data/validation/runs/M1-118/central_set/run1`.

1. **Torque time history (`0.005..0.15 s`):**
   - Compute per-run mean torque in the ramp window (`0.005..0.10 s`), steady window
     (`0.10..0.15 s`), and finer sub-windows (`0.005..0.02`, `0.02..0.05`, `0.05..0.08`,
     `0.08..0.10`, and 10 ms bins from `0.10` to `0.15 s`).
   - Report mean, sample std, CV (%), and Welch 95 % CI across the 6 memory orders on each side.
   - Isolate the exact time window and physical/numerical event responsible for the 2.3 % bimodal
     split in `morris` (`without_1,2,5` vs `without_3,4,6`) and check whether that event occurs in
     `monaghan_central` (`with_1..6`).
2. **Flow-field comparison at `0.05, 0.10, 0.15 s` (`watch/state_*.bin` and `record.json`):**
   - Wetted-rim particle count and angular coverage around the disk (`R = 0.0805 m`,
     `length = 0.025 m`, centre `(0.134, 0.1364, 0.052) m`, within `2 h = 0.012 m` of rim and
     end-face surfaces).
   - Rim film thickness (radial distribution of oil above the bath level `y > 0.076 m` on the disk
     rim), bath surface level and spread, clumps near disk, `wall_map_guard` uses and guard
     impulse, oil collected at the window, and near-disk tangential velocity gradient.
3. **Direct formula-change vs flow-feedback decomposition on archived `0.15 s` states:**
   - Evaluate the exact wall-map viscous torque integrals for both `morris` (`4 mu L (u - v_w) -
     4 mu omega x G`, moment at nearest surface point) and `monaghan_central` (`20 mu K (u - v_w)`,
     moment at particle position) directly on the *same* archived `0.15 s` particle states
     (`without_1` and `with_1`), using the cylinder geometry and Wendland C2 kernel (`h = 1.5 dp`).
   - Separate total steady torque shift `ΔT_total = T_with(state_with) - T_without(state_without)`
     into:
     - **Direct formula shift** at fixed state: `T_central(S) - T_morris(S)` (evaluated on both
       `S = state_without` and `S = state_with`, with sub-breakdown of rim vs end-faces,
       missing angular-momentum term, wall-integral discretization factor `1.17` vs `1.12`, and
       anisotropic `5 K_nn` normal-damping contribution).
     - **Flow-feedback shift** at fixed formula: `T_formula(state_with) - T_formula(state_without)`
       (more oil entrained on the disk, thicker film, altered velocity field).
     - **Pressure / guard torque shift** (non-viscous torque difference, including guard impulse).

## Part 2: `film_thin` and `film_roll` ablation protocol

Inputs:
- Archived runs `film_thin_{without,with}` and `film_roll_{without,with}` under
  `/work/particlesimulation-data/validation/runs/M1-118/central_set/run1`.
- Controlled 2-run ablation on a shared RTX A2000 (`gq run -c "gpu.a2000:1GB cpu:2" -e 40m`),
  using the exact archived program
  `/work/particlesimulation-data/validation/runs/M1-118/central_set/run1/program`
  (revision `2ca19a5dcc728768ce3f832c75f10c928419ae7c`):
  1. `film_thin_morris_cfl005`: identical to `film_thin_without.json` plus `"viscous_cfl": 0.05`
     (`viscosity_form` remains locked `morris`).
  2. `film_roll_morris_cfl005`: identical to `film_roll_without.json` plus `"viscous_cfl": 0.05`
     (`viscosity_form` remains locked `morris`; `dt` drops from `1.856e-5 s` to `1.406e-5 s`,
     `88,889` steps, matching `film_roll_with`).
- Raw outputs archived to
  `/work/particlesimulation-data/validation/runs/M1-118/central_torque_cause/run1` with SHA-256
  hashes recorded in `summary.json`.

### Pre-committed decision rules for the ablation

1. **`film_thin` control check:** Because `film_thin` is acoustic-limited
   (`dt_ac = 1.485e-4 s < dt_visc = 9.0e-4 s`), `film_thin_morris_cfl005` must have the same `dt`
   as `film_thin_without` and reproduce its early stop and `first_off` time within the `factor 1.12`
   scatter band. This confirms `viscous_cfl = 0.05` alone has zero effect on `film_thin` and that
   the `film_thin_with` behaviour (`0` thrown off, `+130.8 %` torque error) is 100 % caused by the
   `monaghan_central` viscosity form.
2. **`film_roll` `dt` vs viscosity-form attribution:** Using the `factor 1.12` scatter band from
   `central_set/RULES.md` around `film_roll_without` (`t_off = 0.4304 s`, band `[0.384, 0.482] s`)
   and `film_roll_with` (`t_off = 0.9303 s`, band `[0.831, 1.042] s`):
   - **Viscosity form alone:** `t_off(morris_cfl005) <= 0.482 s` and `film_roll_morris_cfl005`
     stops early on the `3.0 m/s` speed guard.
   - **Time-step size (`dt`) alone:** `t_off(morris_cfl005) >= 0.831 s` and
     `film_roll_morris_cfl005` reaches `t = 1.25 s`.
   - **Mixed (`dt` + viscosity form):** `0.482 s < t_off(morris_cfl005) < 0.831 s`, quantified by
     the fractional log-delay `ln(t_cfl / t_without) / ln(t_with / t_without)`.
3. **End-of-run survival mechanism in `film_roll_with`:** Compare `max_speed(t)` after `t_off`
   against free fall `dv/dt = g = 9.81 m/s^2`:
   - If `dv/dt` after `t_off` is within 15 % of `g` and `t_off + Δt_fall_without > 1.25 s`, then
     `film_roll_with` reaches `1.25 s` only because detachment was delayed long enough that falling
     drops had not yet reached `3.0 m/s` by `t_end = 1.25 s` (not because falling drops are
     arrested).
   - If `dv/dt` after `t_off` is damped by > 15 % below `g`, quantify the drop-braking contribution.
4. **Wall-friction anisotropy check (desk calculation on archived `last_layer`):** Compute the ratio
   of `monaghan_central` to `morris` wall friction in the normal (`5 K_nn / L`) and tangential
   (`5 K_tt / L`) directions as a function of wall distance `d / dp` to explain both the
   `film_thin` `+130.8 %` torque / zero-detachment anomaly and the `film_roll` delayed detachment.

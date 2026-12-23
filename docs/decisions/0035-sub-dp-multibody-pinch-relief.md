# Opt-in `wall_map_pinch_relief` for sub-`dp` multi-body contacts (`M1-036` and `target_casing_srb`)

Proposed by the R26 planner (supervised round 40, 2026-12-23; LLM-built from `R26/A120` PR #400, `R26/A121` PR #401, and one bounded advisory `Gemini Carbon (High)` keystone physics consultation — justified because standard `c0` escalation failed across all FZG speeds and the choice governs both `M1-036` meshing gears and future `target_casing_srb` rolling contacts). Status: **proposed (awaiting operator merge; carrying on with reversible opt-in default `false` in `M1-121`).**

## Context

After [M1-120](../../backlog/items/M1-120.md) (PR #398, `8fe678d`) fixed `exact_wall_map` `start_angle_rad` alignment (`acceptance.pass = true`, `0` deep inside bodies, `< 0.085%` guard ever, bulk `p99 <= 3.6 m/s`), both [M1-036](../../backlog/items/M1-036.md) Stage 1 (`R26/A120`, PR #400, `OP-03`, `2.33 m/s`) and Stage 2a (`R26/A121`, PR #401, `OP-10`/`OP-11`, `11.81`/`17.71 m/s`) independently showed that escalating `c0_mult` across `2.5 -> 3.5 -> 4.5` still aborts on the strict `0.1 c0` speed guard at `t = 0.018–0.046 s`, with peak ejection velocity scaling **linearly with `c0`** (`Ma = |u|/c0 = 0.106–0.196` across all speeds and multipliers).

Raw checkpoint and kernel forensics isolated four interacting defects in sub-`dp` multi-body contacts (FZG C-PT DIN 3960 flank backlash is `0.56 µm << dp = 1.0–2.0 mm`; future ISO 15 `22220` SRB roller-raceway clearance is `80 µm << dp`):

1. **Missing floored-wall Riemann cavitation jump (`wall_map_fast.cu:464,470,667,675`, `wall_map.cu:221,229`, `wall_map.rs:861`):** Momentum floors wall suction at `tensile_pressure_floor_pa = -100 kPa`, but continuity computes `pw` using only `wall_pclamp || thin` (omitting `pfloor`), leaving `pm - pw = 0` for `ksum >= 0.70` and pumping `rho` down to `-12.6` to `-19.7 MPa`.
2. **Uncompensated opposing-wall crush `D_crush` (`wall_map_fast.cu:469-471,650-677`, `wall_map.cu:224-229`):** Between opposing closing flanks (`G_1 ≈ -G_2`, `ksum = 0.56–0.71`, empty air along `±z`), raw `2 rho sum_b (u - v_w,b)·G_b` injects a `u`-independent crush density `Δρ/ρ0 ~ 0.11–0.20` (`+1.3` to `+4.04 MPa`), creating `c0^2`-scaled hydraulic-lock gear torque spikes (`T_pin = +5.24 N·m` = `168×` steady, wrong sign; `T_whl = +12.91 N·m` = `41×` steady) before unloading axially at `|u| ≈ c0 (Δρ/ρ0) ≈ 0.11–0.20 c0`.
3. **Multi-body `ksum > 1` solid overlap (`wall_map_fast.cu:913`, `wall_map.cu:436`):** Summing overlapping `2h` wall kernels from both gears drives `ksum > 1.0`, so `density_reset_two_sided` ratchets `rho` upward instead of relieving pinch compression.
4. **Sequential single-body `wall_map_guard` ping-pong (`wall_map_fast.cu:1058-1096`, `wall_map.cu:450-477`):** Fixed-order pushback bounces ~42–74 trapped particles `160–853` times between opposing pinion and wheel surfaces.

## Alternatives Considered and Rejected

- **Closed-housing runaway/pinch particle deletion:** Violates frozen [M1-036 RULES.md](../../validation/runs/M1-036/RULES.md) §2 (`fluid_count_end == fluid_count_start`, `excluded_oil = 0` for closed housing) and [Decision 0018](0018-runaway-oil-and-raw-outputs.md), fails to remove the pre-ejection `2–13 N·m` hydraulic-lock torque spikes, and projects `~1.2–2.4% > 1.0%` mass loss over `0.5 s` (`547` tooth engagements) on `OP-11`.
- **Uniform `98%` gear scaling (Liu et al. 2018 FVM remeshing workaround):** Shrinks pinion immersion `e_1` by `-9.2%` (`9.0 -> 8.18 mm`) and wheel immersion `e_2` by `-4.4%`, biasing churning torque and pinion share, and cannot generalize to `target_casing_srb` rolling bearings.

## Decision

Add one opt-in `WcsphParams` boolean **`wall_map_pinch_relief`** (default `false`, omitted from JSON when `false`; requires `exact_wall_map = true`; zero `ULP` change to existing defaults and all 39/39 `small_set` checks) implementing four bounded local fixes across both `wall_map_fast.cu` and reference `wall_map.cu` / `wall_map.rs`:

1. **Consistent floored-wall Riemann cavitation jump:** Include `tensile_pressure_floor_pa` in `pw_eff` used by continuity `-(pm - pw_eff) / c0 * w.m`, matching momentum's floor.
2. **Opposing-wall pinch gate & acoustic relaxation:** Using the multi-body opposition invariant `phi_pinch = 1 - |sum G_b| / sum |G_b| ∈ [0, 1]` and smooth ramp `w_pinch = clamp((phi_pinch - 0.35) / 0.30, 0, 1)` (identically `0` for `0` or `1` active body AND `0` at `90°` box corners where `phi_pinch <= 0.293 < 0.35`, activating only when distinct walls oppose by `> 97°`), replace `D_crush` with net-gradient flux `rho (u - v_w_bar)·G_vec` plus CFL-stable acoustic relaxation `-w_pinch * (p / c0) * M_sum`, blend mirrored positive pressure `b_p <- (1 - w_pinch) * b_p` in momentum, and gently relax isolated airborne spray droplets (`ksum < 0.50`) toward `rho0` in `ps_wcsph_integrate` (`alpha = min(0.1, dt * c0 / h)`).
3. **Multi-body `ksum` solid-overlap cap:** Add dominant wall `max_b S_b` normally and cap secondary-body overlap so rigid-body overlap alone cannot push `ksum > 1.0`.
4. **Simultaneous 2-body `wall_map_guard` wedge pushback:** Solve the 2-plane minimum-norm projection (`Δx = α_1 n_1 + α_2 n_2`, capped to `<= 0.5 dp` per step along the open bisecting/axial direction when `1 - (n_1·n_2)^2 < 0.04`) and split impulse conservatively across both groups.

Use `c0_mult = 1.5` (`0.1 c0 = 1.5 v_tip1`, giving physical tip-splash headroom without `4.5×` cost) for FZG C-PT runs once `wall_map_pinch_relief` passes `2.0 mm` full-duration proof (`M1-121`). Keep frozen `RULES.md` and `speed_guard_fraction = 0.1` unchanged.

## Flag Lifecycle

Promote `wall_map_pinch_relief` into the default `exact_wall_map` path (removing the opt-in flag in a follow-up decision) once `M1-036` Stage 1 + Stage 2 pass frozen `RULES.md` and the full 39/39 `small_set` suite passes with `wall_map_pinch_relief = true` at equal accuracy and `< 1%` speed difference.

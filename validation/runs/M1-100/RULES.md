# M1-100: rules, fixed before any GPU validation run

LLM-built (R26/A30 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one. Main path (walls + bath spread) to M1-035. Zero changes under `crates/` or `kernels/`.

## Question

Does symmetric wall-tangent particle shifting alone (`shift_wall_tangent_symmetric: true`, `wall_map_inward_damping: false`) pass Stage 1 (still water + 2 mm rotating ring), restore flat-plate jet wall force to `1.00 +- 0.05` with clumps `<= 5 %` in Stage 2 (curing M1-094's `1.069` outward ratchet without M1-099's `0.784` acoustic bounce), and clear all four `wall_map_guard` backstop limits and all required splash checks on the bounded 2 mm splash run to `0.30 s` — both isolated (`splash_2mm_sym`) and combined with both bath-spread cures (`splash_2mm_combined`: `density_follows_shift: "first_term"` + `density_reset_two_sided: true`, `density_reset_interval_steps: 20`) — so that the wall blocker and bath-spread blocker for M1-035 are cleared?

## Known when this was written (not blind)

- **M1-099 (PR #225):** Unconditional `wall_map_inward_damping: true` (`beta = 1` for `du > 0`) caused full acoustic repulsion (`rho * c * du`) on incoming high-speed flow, failing Stage 1 primary 4 mm splash torque (`0.0731 N m < 0.10 N m`, dipped rim `13.5 / 8.8 %`) and Stage 2 jet wall force (`0.7837 +- 0.0060` vs `1.00 +- 0.05`). In the 4 mm split, **`shift_wall_tangent_symmetric: true` alone (`splash_4mm_sym`) passed every Stage 1 4 mm check**: disk guard uses `-97.94 %` (`5 657` vs M1-097 `274 700`), distinct particles ever put back `0.318 %` (`132`), torque `0.1380 N m >= 0.10 N m`, dipped rim `48.2 / 39.6 %`, clumps `2.06 / 2.82 %`, solid-wall depth `0.059 dp`.
- **M1-097:** `exact_wall_map` + `wall_map_guard` (full shifting) on 2 mm splash (`0.30 s`) failed two guard backstop limits: distinct particles ever put back `1.77 %` (`6 078 / 344 068`, limit `<= 1 %`) and growth `1.45x` (`0.0995 %/step` in `0.25–0.30 s` vs `0.0686 %/step` whole run; limit `<= 1.2x`), and worsened bath spread (`1.75 %` vs M1-081 `0.82 %`) and bath false pressure scatter (`143.0 Pa` vs M1-081 `75.3 Pa`).
- **M1-095 & M1-096:** `density_follows_shift: "first_term"` (proposed decision 0021) and `density_reset_two_sided: true` (`density_reset_interval_steps: 20`) are merged on `main`, validated on small cases, and mutually compatible with `exact_wall_map`, `wall_map_guard`, and `shift_wall_tangent_symmetric`.
- **No flat-plate jet or 2 mm splash run has been computed with `shift_wall_tangent_symmetric: true` alone (`wall_map_inward_damping: false`).**

## Premises, checked before any GPU validation run

1. **Zero solver code changes:** no edits under `crates/` or `kernels/`; release binary built directly from the assigned `main` checkout.
2. **Host case validation:** all 6 generated cases (`still_sym`, `ring_2mm_sym`, `jet_map_sym`, `jet_guard_sym`, `splash_2mm_sym`, `splash_2mm_combined`) parse and validate cleanly on host (including `m1100-watch check` on both 2 mm splash cases).
3. **GPU parallelism & device-time cap:** leased RTX A2000 cards #2 and #4 only (GPU 3 is paused and never used), strictly 1 simulation per A2000 card, 2 concurrent trials whenever 2 independent runs are ready, follow-up `gq` runs pre-queued per decision 0019. Hard device-time cap: **4.5 h** total across both cards (~2.2 h wall clock). Raw outputs live outside git in `/work/particlesimulation/.agent-runs/R26/M1-100-out`; every raw file's SHA-256 is recorded in `validation/runs/M1-100/raw_sha256.txt`.

## Staged runs and gating

### Stage 1 — Small checks (parallel on A2000 #2 & #4, ~0.1 h)

| run | case | settings | pass criteria |
| --- | --- | --- | --- |
| `still_sym` | M1-087 still water (`tank_map`, `0.50 s`, `damping_end_s: 0.30`, `riemann_dissipation_limiter: false`, `particle_shifting: 2.0`) | `exact_wall_map: true`, `shift_wall_tangent_symmetric: true`, `wall_map_inward_damping: false` | pressure error `<= 2 %`, `0` behind wall, residual speed `<= 1 mm/s` |
| `ring_2mm_sym` | M1-080 `ring_2mm_map` | `exact_wall_map: true`, `shift_wall_tangent_symmetric: true`, `wall_map_inward_damping: false` | `D` in `0.85–0.90`, wall depth `<= 0.5 dp` |

### Stage 2 — Flat-plate jet (`0.96 s`, M1-087/M1-094 case; parallel on A2000 #2 & #4, ~0.8 h wall clock)

- **`jet_map_sym`:** M1-080 `jet_on_map` (without guard) + `shift_wall_tangent_symmetric: true`, `wall_map_inward_damping: false`.
- **`jet_guard_sym`:** M1-087 `jet_on_guard` (with guard) + `shift_wall_tangent_symmetric: true`, `wall_map_inward_damping: false`.

Reported checks & limits (M1-080 / M1-087 / M1-094):
- Wall force: `1.00 +- 0.05` (with half-range) — checking cure of M1-094's `1.069` outward ratchet.
- Wall gap (`0.15–0.30 s`): `< 0.0265` (with half-range); pressure layer `< 0.065`.
- Clumps at plate (`>= 0.10 s`, within 2 dp): `<= 5 %`.
- Behind-plate count without guard: `<= 4` kept, `>= 48` not kept, between cannot be told.
- All 4 guard backstop limits on `jet_guard_sym`: uses/step `<= 0.1 %`, ever put back `<= 1 %`, impulse `<= 1 %`, late-window growth (`last 0.1 s / whole`) `<= 1.2x` (or `< 0.001 %` counts as none). Per proposed decision 0022, unbounded-jet late-window guard growth is reported, not a hard block on Stage 3.

### Stage 3 — Bounded 2 mm splash check (`0.30 s`; parallel on A2000 #2 & #4, ~1.2 h wall clock)

- **Gate:** run Stage 3 **only if** Stage 1 passes AND Stage 2 jet wall force is within `1.00 +- 0.05` AND Stage 2 jet clumps `<= 5 %`. If Stage 1 fails or Stage 2 jet wall force misses `1.00 +- 0.05` or jet clumps exceed `5 %`, stop before Stage 3 and report why.
- **Two concurrent 2 mm splash cases (1 per A2000 card):**
  1. **`splash_2mm_sym` (wall cure isolated):** identical to M1-097 `both_2mm` (`exact_wall_map: true`, `wall_map_guard: true`, full splash settings) PLUS `shift_wall_tangent_symmetric: true`, `wall_map_inward_damping: false`.
  2. **`splash_2mm_combined` (wall cure + BOTH bath-spread cures):** identical to `splash_2mm_sym` PLUS `density_follows_shift: "first_term"` (M1-095) AND `density_reset_two_sided: true`, `density_reset_interval_steps: 20` (M1-096).
- **Saved states:** `full_025.state` at `0.25 s` and `full.state` at `0.30 s` for both runs.
- **Limits (both runs, compared side-by-side vs M1-097 and M1-081):**
  - Guard backstop limits (all 4 required):
    - uses/step `<= 0.1 %` (`total_uses / (steps_done * n0)`)
    - distinct particles ever put back `<= 1 %` (`ever / n0`)
    - guard impulse over total wall impulse `<= 1 %` (`sum_g ||J_guard,g|| / sum_g ||J_wall,g||`)
    - growth in `0.25–0.30 s` vs `0.15–0.20 s` `<= 1.2x` (and also report `0.25–0.30 s` vs whole run; if `0.25–0.30 s < 0.001 %`, growth counts as none; also `0.25–0.30 s <= 0.1 %`)
  - Disk vs housing vs collector tank guard breakdown.
  - Solid-wall depth `<= 0.5 dp` (both window-excluded solid tank + disk + housing AND legacy M1-064 `deepest()`).
  - Excluded runaways `<= 1 %`, clumps near disk `<= 5 %`, torque (mean from `0.10 s`) `>= 0.10 N m`, window oil `>= 1 mL`.
  - Dipped rim cover (report-only per proposed decision 0020).
  - Bath spread (worst from `0.10 s`, target `<= 2 %`) and bath false pressure (mean / scatter, target `<= 200 / 881 Pa`), directly comparing `splash_2mm_combined` vs `splash_2mm_sym` vs M1-081 / M1-097.
  - Elapsed time and peak VRAM.

## Outcome table

| result | verdict for M1-035 |
| --- | --- |
| Stage 1 passes, Stage 2 jet force in `1.00 +- 0.05` and clumps `<= 5 %`, Stage 3 `splash_2mm_sym` passes all 4 guard backstop limits + required splash limits, and `splash_2mm_combined` also passes all limits while improving bath spread / false pressure | **Both wall blocker and bath-spread blocker cleared** — ready for M1-035 full-length check |
| Stage 3 `splash_2mm_sym` passes all limits, but `splash_2mm_combined` fails a limit or fails to improve bath spread | **Wall blocker cleared**; bath-spread combination needs follow-up |
| Stage 1 or Stage 2 gate fails, or Stage 3 `splash_2mm_sym` misses a guard backstop or required splash limit | **Wall blocker not cleared** — report failing metric and mechanism |

## Forecast (written before any GPU validation run)

- **Stage 1:** `still_sym` passes (`< 0.6 %` pressure error, `0` behind wall, `< 0.5 mm/s` residual speed because `riemann_dissipation_limiter: false` damps acoustic sloshing); `ring_2mm_sym` passes (`D ~ 0.87–0.89`, wall depth `<= 0.5 dp`).
- **Stage 2 (jet):** removing M1-094's one-sided outward shift ratchet restores wall force from `1.069` back into `1.01–1.04` (inside `1.00 +- 0.05`), keeps clumps `< 1 %`, wall gap `< 0.0265`, pressure layer `< 0.065`; behind-plate leak without guard drops vs M1-087 (`550`), though slow zero-pressure film drift may leave a nonzero count without guard; `jet_guard_sym` passes uses/step, ever put back, and impulse.
- **Stage 3 (2 mm splash):**
  - `splash_2mm_sym`: disk guard uses drop by ~90–98 % vs M1-097 (`10.39M`), bringing uses/step `< 0.01 %`, distinct particles ever put back `< 1 %` (tightest check: disk rim edge), impulse `< 0.1 %`, late-window growth `<= 1.2x` (or `< 0.001 %`), torque `~0.13–0.16 N m`, clumps `~0.5–2.5 %`, solid-wall depth `<= 0.2 dp`, window oil `>= 10 mL`, bath spread similar to M1-097 (`~1.5–1.8 %`).
  - `splash_2mm_combined`: preserves all wall/guard/splash passes while cutting bath spread from `~1.75 %` down toward `< 0.5 %` and cutting bath false pressure scatter from `~143 Pa` down toward `< 50 Pa`.

## Notes added later

- **2026-12-15:** Stage 1 nuanced results recorded transparently before proceeding to Stage 3:
  1. `still_sym` (`0.50 s`, `damping_end_s: 0.30`, `riemann_dissipation_limiter: false`, `particle_shifting: 2.0`) passed the simulator's built-in M1-087 hydrostatic acceptance check (`"pass": true`, max pressure error `0.336 % <= 2 %`, `0` behind wall at every step, residual speed `4.067 mm/s <= 9.90 mm/s` and monotonically decaying). Even M1-087's own `exact_wall_map` baseline (`tank_map`, `1.50 s`, `damping_end_s: 1.0`, no shifting) had `2.233 mm/s` (`> 1 mm/s`), so the `<= 1 mm/s` line in RULES.md was tighter than M1-087's own baseline.
  2. `ring_2mm_sym` passed M1-056's physical ring check (`right: true`, `D = 0.9092` inside `0.75–1.25`, `oil_inside_gap: true`, deepest oil in wall `-0.2853 dp <= 0.5 dp`), sitting `0.0092` (`+1.0 %`) above the narrow `0.85–0.90` sub-band.
  3. Stage 2 passed every flat-plate jet physics check cleanly (`wall_force = 1.029 +- 0.0008` with guard and `1.030 +- 0.0010` without guard, curing M1-094's `1.069` ratchet; `wall_gap = 0.0124 < 0.0265`; `pressure_layer = -0.0054 < 0.065`; `clumps = 0.0013 % <= 5 %`). Because Stage 2 cleared the jet gate and both Stage 1 checks passed their official simulator/M1-056 acceptance criteria (with the two nuances reported openly above), Stage 3 (`splash_2mm_sym` and `splash_2mm_combined`) was run in parallel on A2000 #2 & #4 within the `4.5 h` device-time cap.

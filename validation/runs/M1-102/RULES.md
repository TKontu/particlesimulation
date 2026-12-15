# M1-102: rules, fixed before any GPU validation run

LLM-built (R26/A32 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one. Main path (root-cause diagnosis of the two remaining 1.0 s M1-035 blockers: `density_reset_two_sided` early sump shock on `exact_wall_map` and `collector_tank` 5.8x late-window guard growth) to [M1-035](../../../backlog/items/M1-035.md). Zero changes under `crates/`, `kernels/`, `Cargo.toml`, or `Cargo.lock`.

## Questions

1. **Track A — `density_reset_two_sided` `10–50 ms` sump shock on `exact_wall_map`:** What is the exact algebraic and spatial mechanism causing `density_reset_two_sided: true` (`interval 20`) on `exact_wall_map` at `c0 = 100 m/s` to produce a `+999 / 2520 Pa` sump pressure shock, `0.0287 %/step` early guard burst, and `3.763 %` `ever_put_back` in M1-101 `split_4mm_two_sided` (while still holding 4 mm bath spread to `0.775 %` and clumps to `1.13 %`)?
   - Explicitly test and quantify four candidate mechanisms:
     - **(H1) Lattice-vs-continuous `ksum` mismatch at `exact_wall_map` scaled by `rho0 * c0^2 = 8.7 MPa`:** at `c0 = 100 m/s`, a `3e-4` error in `ksum` between the discrete fluid lattice sum and the continuous wall-map integral `S` produces `2 600 Pa` of pressure error on every reset.
     - **(H2) Overlapping wall maps (`housing` + `collector_tank` + `disk`):** `launch_map_sums` sums `w.s` independently across all three wall maps; wherever two maps overlap in solid volume or near junctions (e.g. `collector_tank` meeting `housing` at `y = 0`), wall volume is double-counted (`ksum > 1`).
     - **(H3) Marrone `ps_surface_flags_map` misclassification near walls/corners:** false interior (`in_band == false`) near free-surface/wall junctions or false surface (`in_band == true`) in the sump interior.
     - **(H4) One-sided vs two-sided clamp and reset cadence:** whether the shock is driven by negative-pressure (`ksum < 1`) unclamping in two-sided mode, positive-pressure (`ksum > 1`) spikes present even in one-sided mode, or `interval = 20` vs `interval = 100`.
2. **Track B — `collector_tank` 5.8x late-window guard growth in `splash_2mm_sym_1s`:** What is the exact spatial region and physical mechanism causing `collector_tank` guard uses to grow 5.8x from `0.00052 %/step` (`0.4–0.6 s`) to `0.00302 %/step` (`0.8–1.0 s`) while `disk` guard uses declined (`0.00458 %` -> `0.00302 %/step`), pushing late-window growth to `1.294x > 1.2x` and `ever_put_back` to `0.989 %`?
   - Distinguish between: (i) open window lip/frame crossings, (ii) tank interior walls, (iii) tank exterior jet-impact face (`x = 0.264`), (iv) behind-tank / return-port face (`x = 0.344`), (v) submerged side faces (`z = 0.020, 0.084`) or bottom/corners, and (vi) whether velocity integration or particle shifting drives the crossings, and whether repeated or newly arriving distinct particles dominate.

## Known when this was written (not blind)

- **M1-101 (PR #229, merged `dc65489`):** `splash_2mm_sym_1s` reached `1.0 s` cleanly (`0` excluded runaways, `0.174 dp` solid walls, `0.1162 N m` torque, `62.65 mL` window oil, `-7.5 / 45.6 Pa` bath false pressure), missing only bath spread (`3.01 % > 2.0 %`, crossing `2 %` at `0.67 s`) and late-window guard growth (`1.294x > 1.2x`, driven by `collector_tank` growing 5.8x). Track B isolated the `10–50 ms` sump shock (`+999 / 2520 Pa`, `0.0287 %/step` early guard, `3.763 %` `ever_put_back`) 100 % to `density_reset_two_sided@20` on `exact_wall_map`, and showed `first_term` alone aborts 2 mm splash at `0.1790 s` (`3 444` runaways).
- **M1-098 (PR #222):** 5 ms 2 mm replay crossing-budget methodology (`rates_preview` + `shift_preview` + per-step `guard_state` diff) cleanly separated inward shifting vs velocity integration and spatial regions on the rotating disk.
- **Archived `full.state` premise check (2026-12-15, verified before GPU runs):** `Saver` retains the last two checkpoints per run, so `/work/particlesimulation-data/validation/runs/M1-101/splash_2mm_sym_1s` retains `full.state_0000139346.bin` (`0.950 s`, peak `collector_tank` guard `0.00302 %/step`) and `full.state_0000146666.bin` (`1.000 s`), while `0.50 s` and `0.90 s` were rotated out. For the low-tank-guard comparison replay we use the identical `splash_2mm_sym` checkpoint `/work/particlesimulation-data/validation/runs/M1-100/splash_2mm_sym/full.state_0000036670.bin` (`0.250 s`, low `collector_tank` guard `~0.00040 %/step`, matching `0.4–0.6 s` `0.00052 %/step`), alongside the full 101-state (`0.00–1.00 s` every `10 ms`, `state_000.bin`..`state_100.bin`) offline spatial audit of `splash_2mm_sym_1s` covering `0.50 s`, `0.90 s`, and `0.95 s`.

## Premises, checked before any GPU run

1. **Zero solver code changes:** zero edits under `crates/`, `kernels/`, `Cargo.toml`, or `Cargo.lock`. Build `m1102-watch` (using unmodified `particlesimulation` library APIs) under `gq cpu:8` and store the binary in `/work/particlesimulation/.agent-runs/R26/M1-102-out/bin/`.
2. **Host case & checkpoint validation:** all generated Track A cases and both archived `full.state` checkpoints (`0.250 s` from M1-100 and `0.950 s` from M1-101) pass `m1102-watch check` on host.
3. **GPU parallelism & device-time cap (operator ruling `gpu-parallelism` & decision 0019):**
   - Lease RTX A2000 cards #2 and #4 only (`gq run -c gpu.a2000 ...`; GPU 3 is paused and never used).
   - Strictly 1 simulation per A2000 card: Track A on Card 1 and Track B concurrently on Card 2, with follow-up `gq` runs pre-queued upfront.
   - Hard device-time cap: **`1.5 h`** total across both cards (~0.8 h wall clock).
   - Raw outputs live in `/work/particlesimulation/.agent-runs/R26/M1-102-out`; every raw file's SHA-256 is recorded in `validation/runs/M1-102/raw_sha256.txt`.

## Tracks & Measurements

### Track A (Card 1) — `density_reset_two_sided` `10–50 ms` Sump Shock on `exact_wall_map`

1. **Per-particle reset audit (`audit_4mm`, ~0.5 min on A2000):**
   - On 4 mm splash (`c0 = 100 m/s`, `exact_wall_map: true`, `density_reset_two_sided: true`, `interval 20`), inspect every fluid particle at rest (`step 0`) and at early resets (`steps 20, 40, 60`).
   - Record `ksum - 1.0`, `rho_reset - rho0`, `p_reset = c0^2 (rho_reset - rho0)`, `in_band` (inferred by comparing two-sided vs one-sided reset at the same state, plus per-particle `ksum` and `p_reset`), and exact signed distance + individual wall-map `S` contribution from `housing`, `disk`, and `collector_tank` (computed on host from `WallMap::read` / `WallShape::signed_distance`).
   - Also run the same step-0 audit on `wall_particles` (`exact_wall_map: false`) and on `still_water_c100` (`0.05 s`, single-box `exact_wall_map` at `c0 = 100 m/s`, no collector tank or disk) to cleanly separate H1 (lattice-vs-continuous `ksum` mismatch) from H2 (overlapping wall maps).
2. **Controlled 4 mm splash ablations (`0.15 s` each, `11 000` steps, `30` states at 5 ms, ~2.5 min/run on A2000):**
   - `reset_4mm_one_sided_20`: `splash_4mm_sym` + `density_reset_two_sided: false`, `density_reset_interval_steps: 20` on `exact_wall_map`.
   - `reset_4mm_two_sided_100`: `splash_4mm_sym` + `density_reset_two_sided: true`, `density_reset_interval_steps: 100` on `exact_wall_map`.
   - `reset_4mm_wall_particles_two_sided_20`: 4 mm splash with `exact_wall_map: false` (wall particles) + `density_reset_two_sided: true`, `density_reset_interval_steps: 20` at `c0 = 100 m/s`.
   - Report `10–50 ms` sump false pressure (mean/scatter), `0.00–0.05 s` guard uses/step, whole-run guard uses/step, `ever_put_back`, worst/last bath spread, torque, clumps, and excluded runaways vs M1-101 `split_4mm_two_sided` and M1-099 `splash_4mm_sym`.

### Track B (Card 2, concurrent with Track A) — `collector_tank` 5.8x Late-Window Guard Growth

1. **Offline analysis of archived M1-101 `splash_2mm_sym_1s` (`state_000.bin`..`state_100.bin`, `0.00–1.00 s`):**
   - Track oil mass / particle count in each collector-tank region (inside tank box, near window lip/frame, tank `-x` exterior jet-impact face, tank `+x` behind-tank / return-port face, tank `z` side faces, submerged vs above-bath) vs time (`0.00–1.00 s`), aligned with the per-0.1 s `collector_tank` guard curve from `record.json`.
2. **Two short `10 ms` (`1 470` steps, first `200` steps with full `rates_preview` + `shift_preview` budget) 2 mm GPU replays (~3–5 min/run on A2000):**
   - **`replay_low_025s`:** from `M1-100/splash_2mm_sym/full.state_0000036670.bin` (`0.250 s`, low `collector_tank` guard `~0.00040 %/step`).
   - **`replay_high_095s`:** from `M1-101/splash_2mm_sym_1s/full.state_0000139346.bin` (`0.950 s`, peak `collector_tank` guard `0.00302 %/step`).
   - For every `collector_tank` guard event, record `(x, y, z)`, region (`window_lip`, `tank_interior`, `front_jet_face`, `back_return_face`, `side_face`, `edge_corner`), `p0`, `v_n0`, `v_n_kick`, displacement budget (`dv_in` velocity integration vs `ds_in` shifting), `d_exact`, `d_map`, and distinct vs repeated particle IDs.

## Decision table for M1-103

| Track A finding | Track B finding | Targeted M1-103 cure |
| --- | --- | --- |
| **H1 dominates:** `ksum - 1.0` O(`1e-4`–`1e-3`) near single `exact_wall_map` walls at rest (reproduced in `still_water_c100`, absent in `wall_particles`) | Window-lip / sharp-edge or shifting-driven tank crossings | Calibrate `exact_wall_map` `ksum` weight/baseline (e.g. normalize by `t = 0` rest `ksum` or match discrete-lattice integral) + targeted tank-region guard/shifting fix |
| **H2 dominates:** `ksum - 1.0` spikes exclusively where `housing` + `collector_tank` (or `disk`) wall maps overlap | Jet-impact / return-port / submerged smooth-wall tank crossings | Remove double-counted overlap in `launch_map_sums` (or cap wall `S`) + targeted wall-normal damping / shifting cure on stationary tank |
| **H3 dominates:** `ps_surface_flags_map` misclassifies near-wall or free-surface particles | Distinct pooling particles slowly drifting across smooth tank faces | Fix `ps_surface_flags_map` wall contribution + targeted low-pressure inward-velocity damping (`wall_map_inward_damping` on stationary walls or tank) |
| **H4 dominates:** one-sided is shock-free and only two-sided (`ksum < 1`) or `interval = 20` shocks | Tank interior/window-mouth geometry artifact (particles entering open window before `circulate` removes them) | Gate/damp two-sided reset or increase cadence + align `collector_tank` window cutout / `circulate` removal cadence |

## Forecast (written before any GPU run)

- **Track A:** At `c0 = 100 m/s`, `rho0 * c0^2 = 8.7 MPa`, so even a `3e-4` mismatch between the discrete fluid lattice sum `(alpha / sigma0) * sum W` and the continuous wall-map integral `w.s / (dp^3 * sigma0)` at `d = 0.5 dp` (H1) or double-counting where `collector_tank` meets `housing` at `y = 0` (H2) will produce `O(10^3 Pa)` pressure jumps on step 20. `reset_4mm_wall_particles_two_sided_20` will be shock-free (`10–50 ms` scatter `< 50 Pa`), proving the shock is specific to `exact_wall_map`.
- **Track B:** As oil accumulates behind and around the collector tank and the jet steadily impacts the `-x` face and window lip between `0.5 s` and `0.95 s`, `collector_tank` guard events will concentrate in a specific geometric feature (most likely either the open window lip/frame or the `-x` jet-impact / `+x` return-port faces where oil pools against the tank), with low-pressure inward drift or residual shifting driving repeated crossings.

## Notes added later

(none)

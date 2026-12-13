# Before/after checks of a scheme change

LLM-built (M1-037); no expert has reviewed it. `run_set.py` runs one scheme setting through hydrostatic tank, Couette, tank drain and dam break. `compare.py` puts two settings
in one table: regressions against their limits, dam-break scores, run cost. Callers: the M1-032 assignments and M1-054.

```sh
# checks with known answers, no device (compare.py needs numpy and scipy)
python3 validation/metrics/scheme_change/run_set.py --check
python3 validation/metrics/scheme_change/compare.py --check
# one set per setting; options not named are off. Try --smoke first (seconds per flow).
cargo build --release
gq run -c gpu.a2000 -e 3h -n "M1-032 before" -- python3 validation/metrics/scheme_change/run_set.py OUT/before --binary target/release/particlesimulation
gq run -c gpu.a2000 -e 3h -n "M1-032 after" -- python3 validation/metrics/scheme_change/run_set.py OUT/after --binary target/release/particlesimulation --set density_diffusion_delta=0.1
python3 validation/metrics/scheme_change/compare.py OUT/before/setting.json OUT/after/setting.json --json OUT/comparison.json --md OUT/comparison.md
```

- **Cases:** copies of the files in `cases/`, and for the dam break the M1-021 cases at 5 mm, changed only in the scheme options. Every option is written out, so a set stays the
  same when a default of the solver changes.
- **Refusals:** `run_set.py` needs exactly one device in `CUDA_VISIBLE_DEVICES` (gq sets it) and a new output folder.
- **Never a pass:** a missing, stopped or smoke run, a record with other scheme options than the set states, and a regression whose case differs from the file in `cases/`.
  `compare.py` also names every other case field that differs between the two settings.
- [example/comparison.md](example/comparison.md) is made from committed records: today's defaults against the M1-017 scheme. The regressions of the second are missing, since none was ever run.

## Limits

| run | limit | source |
| --- | --- | --- |
| hydrostatic | pressure within 2 % of rho0 g d at 0.25, 0.5 and 0.75 H; fastest particle at most 0.01 sqrt(g H) = 9.90e-3 m/s; no particle lost | cases/hydrostatic/README.md |
| Couette | profile within 3 % of omega R1 at each radius; inner torque within 3 %; no particle lost | cases/couette/README.md |
| tank, 55 and 160 mL/s | ledger closes every step, ids unique, nothing non-finite, escaped or left unemitted | validation/runs/M1-011/TOLERANCES.md; the same checks as tests/gpu_pool.rs |
| tank, 160 mL/s | flagged as flooding | validation/runs/M1-011/TOLERANCES.md |
| dam break | four scores | validation/metrics/dam_break/DEFINITIONS.md; its 88 ms impulse and later-pressure limits are unconfirmed proposals |

- **The tank regression covers bookkeeping, not drainage.** The M1-011 limits for a steady drain and for Torricelli have never been met: at 55 mL/s the tank floods, and 70 and
  85 mL/s stopped early. So they cannot pass "before". The table shows the 55 mL/s verdict without judging it. Whether M1-032 should ask for more is open.
- The GPU tests (`gpu_wcsph.rs`, `gpu_couette.rs`, `gpu_pool.rs`) check kernels with fixed options and cannot be given a setting. Run them as the normal GPU gate.

## Which options a flow accepts

All four flows read the same `wcsph` block, so each reads all ten options. All flows accept the first nine: `riemann_dissipation_limiter`, `density_diffusion_delta`, `particle_shifting`, `wall_pressure`
(`pair`, `adami`), `wall_acceleration_pressure`, `wall_pressure_non_negative`, `tensile_pressure_floor_pa`,
`wall_density_prescribed_velocity` (M1-047), `wall_density_ghost_within_spacings` (M1-055; a distance in spacings, refused without the M1-047 option). The tenth, `wall_dissipation_normal_only` (M1-056), needs wall normals and the limiter: **only Couette
accepts it**, the hydrostatic tank, the tank drain and the dam break refuse it and leave a stop record. Checked without a device: for every flow and option the release binary
read and validated the case and stopped only at opening the device; the eighth and ninth were run on a device instead (validation/runs/M1-047, M1-055). That the runs then finish is not shown. Gaps:

- **The wall-acceleration term is hardly tested.** It is zero where walls stand still (hydrostatic, tank, dam break), and about 0.01 Pa in Couette (M1-002). A gear case would be needed.
- **Shifting is hardly tested at rest**, because it scales with speed.
- **A run that stops early writes no run record** (`?` on `solver.step` in `main.rs`, `couette.rs`, `tank_drain.rs`, and the error return in `dam_break.rs`). `run_set.py` therefore
  writes a stop record with the reason. It has no step count or memory.
- The record's `wall_model` text always describes the pair wall in the hydrostatic and Couette records. The options in `params` are right.

## Dam break

- Default: 5 mm, c0 = 80 m/s, 3 draws. A draw is the same case with dt changed by up to 1.4e-5 (M1-021), because one run is one draw from a spread. The scores need 3 complete runs;
  in M1-021 none of 7 runs stopped at 80 m/s, and 4 of 7 at 50 m/s. For 50 m/s use `--dam dp5_c50 --draws 7`. Use the same choice before and after.
- The runs end at 0.56 s. **With today's defaults the front is too slow to reach the wall** (0.29 in M1-012), so the scores read "not scored". With `--dam-end-time 1.2` the front
  speed is scored, at about twice the cost.

## Cost of one setting on an RTX A2000

| run | steps | wall time | solver memory | record |
| --- | --- | --- | --- | --- |
| hydrostatic | 24 653 | 3.2 min | 69 MB | M1-007 |
| Couette | 10 667 | 6.4 min | 69 MB | M1-007 |
| tank 55 mL/s | 48 400 to flooding at 2.2 s; 132 000 if it does not flood | 5.6 min; about 15 min | 69 MB | M1-011 |
| tank 160 mL/s | 10 400 to flooding; at most 88 000 | 1.1 min; about 10 min | 103 MB | M1-011 |
| dam break, 80 m/s, per draw | 26 284 | 20 min to 1.6 h | 103 MB | M1-012, M1-019; steps: M1-021 case |

**About 16 to 35 min for the regressions and 1 to 5 h for three dam-break draws.** The low end is the M1-012 rate (0.044 s per step, all options off), the high end the M1-019 rate
(0.22 s per step at 80 m/s, with shifting and five runs at once on the device). These records predate the faster lists of M1-014. Compare wall times only if each set had the device to itself. Peak memory is
the fall in free device memory: other processes add to it, and 5 mm dam-break records range from 103 to 860 MB.

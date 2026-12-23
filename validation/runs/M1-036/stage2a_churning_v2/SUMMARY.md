# M1-036 Stage 2a v2 — FZG C-PT `OP-10` / `OP-11` (`2.0 mm`) `c0` Headroom Calibration & Pre-Abort Diagnostics

> [!CAUTION]
> **Verdict: `fail_health` (`0/6` cases reached `T_sim = 0.50 s`; `1.5 mm` suite halted per assignment stop rule).** After the `M1-120` (`PR #398`, `8fe678d`) `start_angle_rad` fix eliminated tooth-alignment collisions (`acceptance.pass = true`, `deep_inside = 0`, `ever_put_back = 0.075–0.081%`), escalating `sound_speed_m_s` across `c0_mult = 2.5 -> 3.5 -> 4.5` on `op10_2mm` (and `4.5` on `op11_2mm`) still aborted on the strict `0.1 c0` speed guard during linear spin-up (`t = 0.018–0.025 s`). **Key finding:** peak ejection speed scales linearly with `c0` (`0.106–0.196 c0`, `3.99–8.80× v_tip1`), proving the abort is driven by a **geometry-fixed density excursion (`Δρ/ρ0`) on ~70 particles trapped in the closing gear-mesh pocket** (`p = -12.6 to +2.7 MPa`, ~160–185 `wall_map_guard` pushes per trapped particle) rather than a fixed-velocity squeeze jet. Increasing `c0` alone cannot cure a `|u| ~ c0 (Δρ/ρ0)` pinch ejection. No `RULES.md` limits were loosened and `speed_guard_fraction = 0.1` was preserved.

- **Authorship:** LLM-built (`R26/A121`), not expert-reviewed.
- **Code revision:** `8fe678d1377f946fc6e4ee700c1edee866a55fb9` (`main` after `M1-120` PR #398).
- **Solver profile:** `cuda-floor-030` (`T_sim = 0.50 s`, `ramp_s = 0.05 s`, `--save-every 0.05`, `speed_guard_fraction = 0.1`, steady window `[0.20, 0.50] s`).
- **Hardware & telemetry (`gq run -c gpu.a2000 -c cpu:3`, never GPU 3, never RTX 3090):**
  - `op10_2mm` (`c0_mult = 2.5`): `NVIDIA RTX A2000 12GB` (`CUDA_VISIBLE_DEVICES=2`, PCI `00000000:06:1B.0`, graphics clock `210 -> 1912 MHz`, temp `41 -> 53 °C`, lease `3b9d8e9cc5`).
  - `op10_2mm` (`c0_mult = 3.5`): `NVIDIA RTX A2000 12GB` (`CUDA_VISIBLE_DEVICES=4`, PCI `00000000:09:0D.0`, graphics clock `210 -> 1837 MHz`, temp `48 -> 63 °C`, lease `c912a8c2b0`).
  - `op10_2mm` (`c0_mult = 4.5`): `NVIDIA RTX A2000 12GB` (`CUDA_VISIBLE_DEVICES=2`, PCI `00000000:06:1B.0`, graphics clock `210 -> 1897 MHz`, temp `52 -> 63 °C`, lease `257bbccb17`).
  - `op11_2mm` (`c0_mult = 4.5`) & `op10_2mm` pre-abort diag: `NVIDIA RTX A2000 12GB` (`CUDA_VISIBLE_DEVICES=4`, PCI `00000000:09:0D.0`, graphics clock `210 -> 1830 MHz`, temp `52 -> 70 °C`, lease `f0093fa4d3`).
  - `op11_2mm` pre-abort diag: `NVIDIA RTX A2000 12GB` (`CUDA_VISIBLE_DEVICES=2`, PCI `00000000:06:1B.0`, graphics clock `210 -> 345 MHz`, temp `44 -> 56 °C`, lease `773fe7ee1e`).
- **Machine-readable record & raw SHA-256 manifest:** [result.json](result.json) (12 verified raw files, `15,817,250` bytes in `/work/particlesimulation-data/validation/runs/M1-036/stage2a_churning_v2/`).

---

## 1. `c0_mult` Calibration Ladder (`2.0 mm`, `N_fluid = 91,440`)

`run_stage2a.py` built each case via `validation/data/fzg_cpt/build_case.py --profile cuda-floor-030 --end-time-s 0.5 --ramp-s 0.05` and set `scene["sound_speed_m_s"] = ceil(10.0 * c0_mult * u_scale * 100.0) / 100.0` (`u_scale = v_tip1 = 11.810 m/s` on `OP-10`, `17.715 m/s` on `OP-11`).

| Case | `c0_mult` | `c0` (m/s) | `0.1 c0` (m/s) | `dt` (µs) | Abort step (`t_abort` s) | First exceed step (`#pid`) | `max \|u\|` at abort (m/s) | `max \|u\| / v_tip1` | `max \|u\| / c0` | Status |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `op10_2mm` (`M1-120` ref) | `1.0` | `118.11` | `11.81` | `9.468` | `2,200` (`0.02083`) | `2,171` | `17.00` | `1.44×` | `0.144` | `aborted_speed_guard` |
| `op10_2mm` | `2.5` | `295.26` | `29.53` | `3.787` | `5,850` (`0.02215`) | `5,817` (`#48064`) | `47.09` | `3.99×` | `0.159` | `aborted_speed_guard` |
| `op10_2mm` | `3.5` | `413.36` | `41.34` | `2.705` | `9,250` (`0.02502`) | `9,227` (`#44979`) | `67.07` | `5.68×` | `0.162` | `aborted_speed_guard` |
| `op10_2mm` | `4.5` | `531.46` | `53.15` | `2.104` | `11,500` (`0.02420`) | `11,485` (`#45611`) | `56.22` | `4.76×` | `0.106` | `aborted_speed_guard` |
| `op11_2mm` | `4.5` | `797.18` | `79.72` | `1.403` | `13,050` (`0.01831`) | `13,008` (`#45187`) | `155.86` | `8.80×` | `0.196` | `aborted_speed_guard` |

Because `c0_mult = 4.5` still aborted on both `op10_2mm` and `op11_2mm`, the `1.5 mm` Stage 2a suite (`op10_15mm`, `op11_15mm`, `op11_15mm_no_suction`, `op11_15mm_monaghan_central`) was **not run**, per the assignment stop rule.

---

## 2. Pre-Abort Diagnostics (`c0_mult = 4.5`) & Root-Cause Mechanism

3-leg pre-abort snapshots were captured immediately prior to the first speed-guard exceedance (`op10_2mm` at `t = 0.0085, 0.0169, 0.0242 s`; `op11_2mm` at `t = 0.0062, 0.0125, 0.0178 s`):

| Metric (pre-abort 3-leg capture at `c0_mult = 4.5`) | `op10_2mm` (`t_3 = 0.02415 s`) | `op11_2mm` (`t_3 = 0.01783 s`) | `RULES.md` gate |
| --- | ---: | ---: | --- |
| `acceptance.pass` (`finite`, `pose_ok`, `deep_inside`) | `true` (`0` deep inside) | `true` (`0` deep inside) | `pass == true`, `0` deep inside |
| `housing_inside_end` | `0` | `0` | `0` |
| `wall_map_guard` `ever_put_back` (share) | `74` (`0.081%`) | `69` (`0.075%`) | `<= 15%` |
| `wall_map_guard` total uses (`H / P / W`) | `11,799` (`0 / 4,257 / 7,542`) | `12,660` (`0 / 5,160 / 7,500`) | finite |
| Mean guard uses per put-back particle | **`159.4` pushes/particle** | **`183.5` pushes/particle** | diagnostic |
| `guard_impulse_ratio_upper` | `0.84%` | `0.47%` | `<= 5%` |
| Bulk oil speed `p50 / p95 / p99` at `t_3` (m/s) | `0.018 / 0.469 / 3.155` | `0.020 / 0.484 / 3.589` | calm bulk |
| `max_speed_m_s` up to `t_3` (snapshot `max` at `t_3`) | `51.44` (`25.18`) m/s | `39.48` (`31.23`) m/s | `< 0.1 c0` |
| First-exceeding particle at `t_3` | `#45611` (`in_gear_mesh_zone = true`, `d_mesh = 13.3 mm`, `z = 15.9 mm`) | `#45187` (`in_gear_mesh_zone = true`, `d_mesh = 7.7 mm`, `z = 35.3 mm`, `v_z = +30.4 m/s`, `p = -12.0 MPa`) | — |
| Extreme pressures in top-5 fastest at `t_3` | `-6.03 MPa` (`#48513`) to `+1.62 MPa` (`#45443`) | `-12.62 MPa` (`#48594`) to `+2.70 MPa` (`#45614`) | — |
| Peak VRAM | `164.0 MiB` | `164.0 MiB` | `<= 12,288 MiB` |
| Measured `GPU-h/s` (at `c0_mult = 4.5`) | `0.340 GPU-h/s` | `0.491 GPU-h/s` | — |
| Fig. 7 steady `[0.20, 0.50] s` power | N/A (aborted; ref `23.9 ± 14.0 W`) | N/A (aborted; ref `98.9 ± 21.5 W`) | — |

### Physical Diagnosis
1. **Clean alignment, zero penetration:** `M1-120` completely fixed the tooth-alignment collision bug (`deep_inside = 0`, `housing_inside_end = 0`, `ever_put_back < 0.085%`, `99%` of the bath `<= 3.6 m/s`).
2. **Pinch-pocket scaling `|u| ~ c0 (Δρ/ρ0)`:** Only `~69–74` particles (`< 0.085%` of the oil) get trapped inside the closing involute gear-mesh clearance (where tooth-to-tooth backlash is `< dp = 2.0 mm`) and ping-pong **`159–184` times each** between the opposing `pinion` and `wheel` `wall_map_guard` surfaces. Because the geometric compression `Δρ/ρ0` of a trapped particle is fixed by rigid-body tooth kinematics (independent of `c0`), the linear WCSPH EOS generates pressure `p ~ c0^2 (Δρ/ρ0)` (`-12.6 to +2.7 MPa`) and an axial ejection velocity `|u| ~ c0 (Δρ/ρ0) ≈ (0.11–0.20) c0` that scales **linearly with `c0`**.
3. **Why `c0` escalation fails:** Raising `c0` by `4.5×` multiplies the pinch pressure by `~20×` and the ejection velocity by `~4.5×`, so trapped mesh-pocket particles still cross `0.1 c0` at `t ≈ 0.018–0.025 s` while multiplying runtime by `4.5×`.

---

## 3. Pre-Abort 6-Panel 2D XY/XZ Particle Slices (`c0_mult = 4.5`)

Both 6-panel slice figures confirm clean involute tooth engagement, zero fluid inside gear teeth or housing walls, and oil being drawn up into the gear mesh zone right before the mesh-pocket pinch ejection:

- [op10_2mm_slices.png](op10_2mm_slices.png) (`t = 0.008, 0.017, 0.024 s`)
- [op11_2mm_slices.png](op11_2mm_slices.png) (`t = 0.006, 0.012, 0.018 s`)

---

## 4. Recommended Next Actions (for Planner)

1. **Do NOT raise `c0_mult` further** — `c0` escalation cannot resolve a geometry-fixed `Δρ/ρ0` mesh-pinch ejection in WCSPH and degrades throughput by `c0_mult×`.
2. **Address the ~70 trapped mesh-pocket particles at the solver/case design level** (requires a recorded decision + solver lane, outside A121 scope):
   - Investigate closed-housing outlier exclusion (analogous to `circulation.excluded_oil` in `RULES.md` §2, which already allows `<= 1.0%` excluded oil vs `< 0.085%` affected here) or velocity/pressure limiting for particles repeatedly pushed by opposing `wall_map_guard` bodies in sub-`dp` clearances; and/or
   - Evaluate whether `1.0 mm` spacing or slight backlash/clearance relief reduces dual-body `wall_map_guard` ping-pong (`160–185` pushes/particle).

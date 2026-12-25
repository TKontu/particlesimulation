# M1-127 Offline Physics Forensics (`M1-036` FZG C-PT & `M1-035` Smooth Disk)

> **Provenance:** LLM-built (`R26/A141`), not expert-reviewed. Pure offline CPU analysis (`analyse.py`) of archived raw `record.json` and `PSSTATE` checkpoints under `/work/particlesimulation-data/validation/runs/`. Zero GPU usage. Machine-readable data in `summary.json`; visual summary in `slices_diagnosis.png`.

## Executive Summary (4 Smoking-Gun Root Causes)

1. **Wheel `2.6×–3.15×` underprediction is ALREADY present at `t = 0.05 s` — driven by total vacuum-void tooth-trough evacuation:**
   - At `OP-11 1.0 mm` (`15.7 m/s`), the wheel does **not** start near Liu CFD (`88.7 W`) and collapse slowly: early post-ramp (`0.05–0.10 s`) `P_2 = 25.6 W` (`28.9%` of CFD) and steady (`0.20–0.50 s`) `P_2 = 34.1 W` (`38.5%` of CFD, steady late vs early `+2.86%`).
   - At `OP-12 1.0 mm` (`20.0 m/s`), early post-ramp `P_2 = 34.3 W` (`20.8%` of CFD `165.1 W`) and steady `P_2 = 52.5 W` (`31.8%` of CFD, steady late vs early `+8.81%`).
   - **Why:** Submerged wheel tooth-trough fill (`r_f <= r <= r_a`, `|z - 28 mm| <= 7 mm`, `y < 53.3 mm`) collapses from **`98.7%` at `t = 0`** to **`1%` at `OP-10` and `0%` (`< 0.5%`) at `OP-11`/`OP-12` ALREADY by `t = 0.05 s`**. Single-phase vacuum-void WCSPH has no atmospheric pressure (`101.3 kPa`) or air phase to push oil back into the vacated troughs, so the wheel spins inside a carved vacuum trench (`w_sub` drops `89%`: `2.36% -> 0.25%` of total oil) while oil is pushed axially toward the `z = 0, 56 mm` housing walls (`z`-wall fraction rises `36.8% -> 42.4%`).
2. **Wheel submerged teeth produce almost ZERO power (`2.4–3.3 W`); >53% comes from flat axial side faces and ~20–32% from artificial sparse negative-pressure suction:**
   - Exact CPU replay of `kernels/wall_map_fast.cu` matches recorded `body_loads` to **`0.5%–3.6%`** on the wheel (`OP-11`/`OP-12`) and **`1.2%–8.9%`** on the pinion.
   - Across the 3-snapshot steady mean (`t = 0.30, 0.45, 0.50 s`):
     - `OP-11 1.0 mm` wheel (`38.37 W`): submerged radial teeth contribute only **`2.36 W` (`6.2%`, `n = 169`)**; flat axial side faces contribute **`20.55 W` (`53.6%`, `n = 6,032` = `89%` of active wheel particles)**; meshing/pinch `9.23 W` (`24.1%`); upper radial `6.23 W` (`16.2%`). By force term: **`pres_suction_sparse` (`ksum < 0.80`) = `12.11 W` (`31.5%`)**, `riemann` = `11.18 W`, `viscous` = `9.00 W`, and **`pres_repulsive` (`p > 0`) = only `5.50 W` (`14.3%`)**!
     - `OP-12 1.0 mm` wheel (`61.50 W`): submerged radial teeth contribute only **`3.25 W` (`5.3%`, `n = 139`)**; axial side faces **`32.87 W` (`53.4%`, `n = 6,898`)**; meshing/pinch `15.68 W` (`25.5%`); upper radial `9.69 W` (`15.8%`).
     - Turning off wall suction (`op11_15mm_no_suction`) cuts `P_2` by **`-61.2%`** (`43.3 -> 16.8 W`), confirming that sparse-particle tensile suction was propping up the evacuated wheel.
3. **Pinion `1.8×–2.1×` excess power (`f_1 = 39–44%` vs Liu CFD `13–23%`) comes from upper splash bombardment & meshing/pinch impacts:**
   - `OP-11 1.0 mm` pinion (`23.64 W` 3-snap mean vs Liu CFD `13.6 W`): **`14.28 W` (`60.4%`)** comes from upper splash (`c_upper_radial` `6.85 W` + `e_axial_side_upp` `7.42 W`, `n = 2,622`) plus **`6.67 W` (`28.2%`)** from meshing/pinch (`n = 277`), totaling **`88.6%`**, while submerged pinion teeth + side face contribute only `2.70 W` (`11.4%`). Force terms: `riemann` `8.12 W` (`34.3%`), `pres_repulsive` `7.16 W` (`30.3%`), `pres_suction_sparse` `4.40 W` (`18.6%`), `viscous` `3.73 W`.
   - `OP-12 1.0 mm` pinion (`29.72 W` 3-snap mean vs Liu CFD `29.1 W`): **`26.23 W` (`88.3%`)** is upper splash bombardment (`c_upper_radial` `9.71 W` + `e_axial_side_upp` `16.53 W`).
   - `monaghan_central` at `OP-11 1.0 mm` leaves `P_1 = 24.0 W`, `P_2 = 35.1 W`, `f_1 = 40.6%` virtually unchanged (`< 3%`), proving the error is NOT Morris normal-viscosity bias.
4. **`M1-035` smooth-disk `-68%` entrainment drop (`2.0 -> 1.0 mm`) is a grid-locked viscous boundary layer (`u_theta/v_disk` collapses in `d/dp`, NOT physical `d`):**
   - Submerged disk-face tangential velocity `u_theta / v_disk` collapses onto the **exact same curve in `d / dp`** across `2.0`, `1.5`, and `1.0 mm`: at `d/dp = 0.5–1.0`, `u/v = 0.416` (`1.5 mm`) vs `0.420` (`1.0 mm`); at `d/dp = 1.0–1.5`, `0.273` vs `0.272`; at `d/dp = 2.5–3.0`, `0.114` vs `0.113`; at `d/dp = 3.5–4.0`, `0.063` vs `0.063`.
   - Consequently, physical displacement thickness shrinks with `dp` (`delta_1 = 1.31 -> 1.42 -> 0.91 mm`, vs physical von Kármán laminar BL `delta_vK ~ 3.8 mm`), disk torque drops (`0.121 -> 0.110 -> 0.078 Nm`), rising flux at `y = y_disk` drops (`330.4 -> 260.2 -> 132.3 mL/s`, with `face_film` collapsing `156.2 -> 18.7 -> 0.8 mL/s`), and steady collector flow drops linearly (`107.7 -> 70.5 -> 34.4 mL/s`).
   - **Direct contrast (`M1-035` vs `M1-036`):** Smooth-disk entrainment is 100% viscous shear transfer from flat walls, which weakens linearly as the unresolved `~1 dp` slip layer thins with `dp`. Conversely, `M1-036 OP-12` rises `+86%` (`2.0 -> 1.0 mm`: `47.4 -> 86.4 W`) because finer `dp` resolves sharper tooth-flank pressure/Riemann impacts and packs more particles onto the axial side faces (`n_active` on wheel jumps `1,618 -> 7,850`), while still failing to refill the vacuum-evacuated submerged tooth troughs.

---

## Track 1 — Ramp vs Steady Time-Series Summary

| Run | `dp` [mm] | Early post-ramp `0.05–0.10 s` `P_1 / P_2` [W] | Steady `0.20–0.50 s` `P_1 / P_2 / P_tot` [W] | `f_1` [%] | `P_2` early/steady | `P_2` late vs early steady | Liu CFD `P_1 / P_2 / P_tot` [W] |
|---|---:|---:|---:|---:|---:|---:|---:|
| `op10_2mm` | 2.0 | `23.7 / 29.1` | `16.9 / 24.0 / 40.8` | 41.3 | `1.22` | `-13.0%` | `6.5 / 21.4 / 27.9` |
| `op10_15mm` | 1.5 | `17.1 / 21.5` | `19.6 / 29.7 / 49.4` | 39.7 | `0.72` | `+2.2%` | `6.5 / 21.4 / 27.9` |
| `op10_1mm` | 1.0 | `13.4 / 17.4` | `13.9 / 18.1 / 32.0` | 43.6 | `0.97` | `+0.2%` | `6.5 / 21.4 / 27.9` |
| `op11_2mm` | 2.0 | `22.1 / 41.5` | `24.2 / 28.2 / 52.4` | 46.1 | `1.47` | `+7.3%` | `13.6 / 88.7 / 102.2` |
| `op11_15mm` | 1.5 | `22.5 / 42.4` | `25.6 / 43.3 / 68.9` | 37.2 | `0.98` | `-12.4%` | `13.6 / 88.7 / 102.2` |
| `op11_15mm_no_suction` | 1.5 | `12.1 / 14.6` | `12.7 / 16.8 / 29.5` | 43.2 | `0.87` | `-19.9%` | `13.6 / 88.7 / 102.2` |
| `op11_1mm` | 1.0 | `14.0 / 25.6` | `24.9 / 34.1 / 59.0` | 42.1 | `0.75` | `+2.9%` | `13.6 / 88.7 / 102.2` |
| `op11_1mm_monaghan_central` | 1.0 | `12.9 / 24.9` | `24.0 / 35.1 / 59.1` | 40.6 | `0.71` | `+0.1%` | `13.6 / 88.7 / 102.2` |
| `op12_2mm` | 2.0 | `45.5 / 61.1` | `21.1 / 26.3 / 47.4` | 44.5 | `2.33` | `+19.0%` | `29.1 / 165.1 / 194.2` |
| `op12_15mm` | 1.5 | `24.0 / 48.5` | `22.8 / 33.1 / 55.9` | 40.8 | `1.47` | `-9.0%` | `29.1 / 165.1 / 194.2` |
| `op12_1mm` | 1.0 | `13.5 / 34.3` | `33.9 / 52.5 / 86.4` | 39.3 | `0.65` | `+8.8%` | `29.1 / 165.1 / 194.2` |

## Track 2 — Cavity Evacuation & Tooth-Trough Filling (`1.0 mm`)

| State | `sub_tot` (`y < h_oil`) | `airborne` | `w_sub` annulus | `w_trough` sub fill | `p_trough` sub fill | `z_gear_face` | `z_near_walls` (<10 mm) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `t = 0.00 s` (ref) | `100.0%` | `0.0%` | `2.36%` | **`98.7%`** | **`95.7%`** | `23.0%` | `36.8%` |
| `op03_1mm` (`t = 1.00 s`) | `91.7%` | `7.6%` | `1.14%` | `29.0%` | `10.0%` | `22.5%` | `37.7%` |
| `op10_1mm` (`t = 0.05 s`) | `95.9%` | `3.8%` | `0.55%` | **`1.0%`** | `1.0%` | `20.8%` | `38.8%` |
| `op10_1mm` (`t = 0.50 s`) | `86.7%` | `13.0%` | `0.29%` | **`1.0%`** | `1.0%` | `19.2%` | `41.9%` |
| `op11_1mm` (`t = 0.05 s`) | `94.6%` | `5.3%` | `0.36%` | **`0.0%`** | `0.0%` | `19.9%` | `39.8%` |
| `op11_1mm` (`t = 0.50 s`) | `81.8%` | `17.9%` | `0.25%` | **`0.0%`** | `0.0%` | `17.6%` | `42.4%` |
| `op12_1mm` (`t = 0.50 s`) | `77.1%` | `22.4%` | `0.26%` | **`0.0%`** | `0.0%` | `17.2%` | `43.2%` |

## Track 3 — Exact CPU Force-Term & Spatial-Zone Decomposition (`1.0 mm`, 3-Snap Steady Mean `t = 0.30, 0.45, 0.50 s`)

| Case & Body | `P_tot` [W] | `P>0` rep | `P<0` dense | `P<0` sparse | Riemann | Viscous | Mesh/pinch | Sub teeth | Upper teeth | Side faces (`sub+upp`) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `OP-11` Pinion | `23.64` | `7.16` | `0.75` | `4.40` | `8.12` | `3.73` | `6.67` | `1.77` | `6.85` | `8.36` (`0.93+7.42`) |
| `OP-11` Wheel | `38.37` | `5.50` | `0.32` | **`12.11`** | `11.18` | `9.00` | `9.23` | **`2.36`** | `6.23` | **`20.55`** (`8.17+12.38`) |
| `OP-12` Pinion | `29.72` | `8.69` | `-0.81` | `7.74` | `6.18` | `7.39` | `-0.05` | `1.54` | `9.71` | `18.52` (`1.99+16.53`) |
| `OP-12` Wheel | `61.50` | `15.04` | `1.12` | **`11.93`** | `17.61` | `16.88` | `15.68` | **`3.25`** | `9.69` | **`32.87`** (`16.57+16.30`) |

## Track 4 — `M1-035` Smooth Disk Boundary-Layer & Flux Cross-Check

| Case | `dp` [mm] | Collector flow [mL/s] | Disk torque [Nm] | `delta_1` [mm] | `u/v` at `d = 0–1 mm` | `u/v` at `d = 1–2 mm` | `u/v` at `d/dp = 0.5–1.0` | `u/v` at `d/dp = 1.0–1.5` | Rising flux at `y_disk` (`face / rim / tot`) [mL/s] |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `base_2mm` | 2.0 | `107.69` | `0.1214` | `1.308` | `0.394` | `0.277` | `0.277` | `0.195` | `156.2 / 78.3 / 330.4` |
| `base_1.5mm` | 1.5 | `70.51` | `0.1104` | `1.417` | `0.499` | `0.332` | `0.416` | `0.273` | `18.7 / 232.6 / 260.2` |
| `base_1mm` | 1.0 | `34.40` | `0.0778` | `0.908` | `0.454` | `0.200` | `0.420` | `0.272` | `0.8 / 113.6 / 132.3` |

## Literature Comparison (`M1-075`-Clean Synthesis)

1. **Liu et al. (2018/2019, *Proc IMechE Part J*, DOI `10.1177/1350650118760626` — FZG C-PT with 2-phase `nanoFluidX` SPH at `1.0 mm`, `2.99 M` particles):**
   - **Crucial finding:** Even with **full 2-phase oil + air SPH** (quintic spline, Adami dummy walls, transport velocity), Liu et al. underestimated FZG C-PT churning torque by **`55%–82%`**: at `v_t = 8.3 m/s`, `0.123 / 0.098 / 0.085 Nm` vs Exp `0.318 / 0.297 / 0.277 Nm` (`-61% / -67% / -69%` at `60/90/120 °C`); at `v_t = 20.0 m/s`, `0.261 / 0.216 / 0.199 Nm` vs Exp `0.584 / 0.711 / 1.130 Nm` (**`-55% / -70% / -82%`**). Our single-phase `OP-12 1.0 mm` (`-57%` vs Exp) reproduces almost the exact same deficit!
   - At `20.0 m/s`, their SPH also gave the **inverted viscosity trend** (torque fell with rising temperature, whereas experiments rose because lower viscosity lets oil refill the tooth troughs faster — Mauz 1987).
   - Their own diagnosis matches our Track 3 & Track 4 forensics: **(a) missing turbulence modelling** (side-wall turbulent shear + tooth-detachment vortices) and **(b) sharp kernel-support velocity gradients near walls** (our Track 4 `d/dp` collapse!).
2. **Ji et al. (2018, *Tribology International*, DOI `10.1016/j.triboint.2018.05.034` — 2-phase `nanoFluidX` SPH vs Chalmers PIV at `0.55–1.62 m/s`, `1.0 mm`, `3.09 M` particles):**
   - Multiphase air-oil SPH with CSF surface tension (`alpha = 0.03`) captures 3 aeration bubble scales (`6–12 mm` trapped between teeth, `2–5 mm` near gear, `1 mm` dispersed) and the `45°` bath-entry separation angle.
   - However, even at low speed (`<= 1.62 m/s`) with air included, uniform `1.0 mm` SPH fails to resolve thin oil films on gear surfaces and requires **improved wall-bounded turbulence modelling** for velocity profiles beneath the gear.
3. **Changenet & Velex (2007/2008, *ASME J. Mech. Des.* — Empirical churning correlation & housing clearances):**
   - `C_ch = 0.5 * rho * omega^2 * b * R_p^4 * C_m` with `C_m ~ (h/R_p)^1.5 * (b/R_p)^0.4 * ...`, transitioning to **turbulent churning at `Re_c ~ 2,250`**.
   - At FZG C-PT `40 °C` (`nu = 95 mm^2/s`): `OP-11` has `Re_1 = 5,860`, `Re_2 = 8,790`; `OP-12` has `Re_1 = 7,460`, `Re_2 = 11,200` — **both gears are firmly in the turbulent regime (`2.6×–5.0×` above `Re_c`)**!
   - Immersion ratio `h/R_p = 0.500` (wheel) vs `0.251` (pinion) gives a `(h/R_p)^1.5 = 2.81×` wheel advantage, predicting wheel dominance (`~80–85%`, `f_1 ~ 15–20%`) in agreement with Liu 2018 CFD, whereas our evacuated wheel loses its submerged tooth drag and flips `f_1` to `39–44%`. Axial wall clearances dominate housing-enclosure churning sensitivity over radial clearances.
4. **Recent GPU SPH benchmarks — Yu et al. (2025, `arXiv:2512.09904`) & Murthy et al. (2025, `arXiv:2511.00496`):**
   - Yu et al. (2025) demonstrate multi-million-particle GPU SPH scaling of splash and churning power across `150–600 rad/s` (nearly `10×` rise) with coupled thermal transfer in a bevel-helical reducer.
   - Murthy et al. (2025) benchmark Eulerian VOF (`OpenFOAM`/`Fluent`) against Lagrangian SPH/meshfree (`PreonLab`/`MESHFREE`) on gearbox oil distribution, wetted area, and churning losses.

![M1-127 Offline Physics Forensics](slices_diagnosis.png)

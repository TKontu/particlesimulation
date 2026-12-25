# M1-127 Physics Precision Design Plan (Step 1 Synthesis & Candidate Architecture)

> **Provenance:** LLM-built (`R26/A141`), not expert-reviewed. Combines offline CPU forensics (`validation/runs/M1-127/forensics/summary.json`, `NOTES.md`, `slices_diagnosis.png`) with an authorized bounded advisory **`Gemini Carbon (High)` (`gemini-4-carbon-high`)** consultation (`ruling-fzg-physics-precision.md` §3 Step 1; keystone justification: ranking the physical root causes and designing the parallel A2000 experiment matrix sets the downstream physics accuracy and `0.226 GPU-h/s` speed-preservation trajectory across `M1-127` and `M1-124`–`M1-126`).

---

## 1. Problem Statement & Canonical Benchmark Targets

Archived `1.0 mm` production runs exhibit two complementary discrepancies against published experiments and CFD:

1. **FZG C-PT (`M1-036`, `validation/data/fzg_cpt/operating_points.csv`, Liu et al. 2018 Fig. 7, FVA3 40 °C `rho = 864 kg/m³`, `nu = 95 mm²/s`, `mu = 0.08208 Pa·s`):**
   - `OP-10` (`10.5 m/s`, `2734 rpm`): SPH `32.0 W` (`P_1 = 13.9 W`, `P_2 = 18.1 W`, `f_1 = 43.6%`) vs Exp `23.9 ± 14.0 W` / CFD `27.9 W` (`P_1 = 6.5 W`, `P_2 = 21.4 W`, `f_1 = 23.4%`).
   - `OP-11` (`15.7 m/s`, `4101 rpm`): SPH `59.0 W` (`P_1 = 24.9 W`, `P_2 = 34.1 W`, `f_1 = 42.1%`) vs Exp `98.9 ± 21.5 W` / CFD `102.2 W` (`P_1 = 13.6 W`, `P_2 = 88.7 W`, `f_1 = 13.3%`) — **wheel `2.6×` too low, pinion `1.8×` too high**.
   - `OP-12` (`20.0 m/s`, `5225 rpm`): SPH `86.4 W` (`P_1 = 33.9 W`, `P_2 = 52.5 W`, `f_1 = 39.3%`) vs Exp `201.1 ± 31.4 W` / CFD `194.2 W` (`P_1 = 29.1 W`, `P_2 = 165.1 W`, `f_1 = 15.0%`) — **wheel `3.15×` too low**, while `P_tot` jumped `+55%` from `1.5 -> 1.0 mm`.
2. **Smooth Rotating Disk (`M1-035`, Leprince et al. 2012 F047, `rho = 885 kg/m³`, `nu = 117 mm²/s`, `omega = 104.72 rad/s`):**
   - Steady collector flow drops nearly linearly with `dp`: `107.69 mL/s` (`2.0 mm`) -> `70.51 mL/s` (`1.5 mm`) -> `34.40 mL/s` (`1.0 mm`, `19.4%` of `177.5 ± 14.2 mL/s`).

---

## 2. Ranked Root-Cause Diagnosis (Forensics + Advisory `Gemini Carbon (High)`)

### Rank 1 (Unified Primary Cause) — Fluid-Fluid Riemann Shear-Dilatancy ("Bagnold Repulsion") & Artificial Prandtl Eddy Viscosity
- **Mechanism (`kernels/listless_slim.cu:382-391`):** `WallMap` `Mirror` viscosity (`crates/particlesimulation/src/wall_map.rs:212-265`, `kernels/wall_map_fast.cu:558-569`) has **no algebra or scaling bug** (`+0.90%` vs exact linear extrapolation at `d = 0.5 dp`; `< 0.56%` Couette slip). Instead, the Zhang-limited fluid-fluid Riemann pressure dissipation `p*_Riemann = 1.5 * rho * max(du, 0)^2` (where `c_0` cancels for `du < c_0/3`) fires continuously on **incompressible simple shear (`div v = 0`)** because `du > 0` in the two approaching shear quadrants and `0` in the two receding quadrants.
- **Exact 3D Wendland C2 continuum stresses:**
  1. **Wall-normal shear dilatancy:** `P_nn,Riemann = (3/35) * rho * h^2 * (du_theta/dd)^2` reaches **`1.94 kPa`** (`18.7×` hydrostatic!) in `M1-035` and **`6.61–10.93 kPa`** (`39–65×` hydrostatic!) in FZG `OP-11/12`. This blows **`80%–91%` of Layer-0 fluid particles (`0 < d < 1 dp`, where `88.2%` of `L(d)` lives!) away from the wall** — directly verified on archived `PSSTATE` checkpoints:
     - `M1-035` submerged disk faces (`0.5 R <= r <= 0.95 R`): `fill_0 = 0.200` (`2.0 mm`) -> `0.170` (`1.5 mm`) -> **`0.116` (`1.0 mm`, `88.4%` evacuated!)**, while `fill_2 = 0.808`.
     - `FZG` submerged wheel axial web (`0.5 R_f <= r <= R_f`): `fill_0 = 0.154` (`OP-03 1 mm`) -> **`0.087` (`OP-11 1 mm`, `91.3%` evacuated!)** -> **`0.106` (`OP-12 1 mm`, `89.4%` evacuated!)**.
     - Meanwhile, `shift_wall_tangent_exact_normal` (`kernels/wall_map_fast.cu`, `d < 3.0 dp`), the shifting surface cutoff (`kernels/listless_slim.cu:647-663`, `gam < 0.90`), and one-sided surface-band `density_reset_two_sided` (`kernels/listless.cu`) freeze inward healing of the depleted `Layer-0`.
  2. **Artificial Prandtl mixing-length viscosity:** `nu_Riemann = (8/(35*pi)) * h^2 * |du_theta/dd| ~ 4.7–9.4× nu_phys` in `M1-035`, forcing `u_theta / v_disk` to collapse strictly onto a single curve in `d / dp` (Track 4: `0.416` vs `0.420` at `d/dp = 0.5–1.0`, `0.273` vs `0.272` at `d/dp = 1.0–1.5`, `delta_1: 1.31 -> 1.42 -> 0.91 mm` vs physical von Kármán `delta_vK = 3.81 mm`).
- **Physical impact on FZG & `M1-035`:**
  - At `FVA3 40 °C` (`rho = 864 kg/m³`, `nu = 95 mm²/s`), exact `r^3`-weighted submerged 2-face von Kármán / Daily–Nece laminar wheel shear (`w_r3 = 0.256` for `R_a = 59.2 mm`) is **`25.81 W` (`OP-10`)**, **`71.12 W` (`OP-11`)**, and **`130.31 W` (`OP-12`)** — yet our `1.0 mm` SPH produces only **`8.17 W` (`OP-11`)** and **`16.57 W` (`OP-12`)** on submerged wheel axial faces (`7.9×–8.7×` too low) because `89–91%` of `Layer-0` is missing!
  - In `M1-035`, `100%` of the collector drop (`107.7 -> 34.4 mL/s`) occurs at meniscus emergence (`y = 70 -> 136 mm`) where the `88%`-evacuated `1 mm` face film (`face_film` rising flux `156.2 -> 18.7 -> 0.8 mL/s`) breaks up without capillary cohesion.

### Rank 2 (Explains `75%–100%` of Pinion `1.8×–2.1×` Excess) — Sparse Airborne Wall Suction & Acoustic Wall-Riemann Bounce
- **Mechanism (`kernels/wall_map_fast.cu:594-619`):** For `d >= 0.45 dp`, `pinch_relief` leaves wall pressure unclamped down to `pfloor = -100 kPa` (pair `-200 kPa`) even on **sparse airborne splash (`0.30 < ksum < 0.80`)**, while wall Riemann damping applies `beta * rho * c_0 * (2 u_in) = 12 * rho * u_in^2` (`6×` stagnation pressure!) on droplet impacts against the fast-spinning (`429–547 rad/s`) pinion.
- **Forensic proof (Track 3 & Track 1):**
  - On `OP-11 1.0 mm`, **`88.6%` of pinion power** (`20.94 / 23.64 W`) comes from upper splash (`14.28 W`) + meshing/pinch (`6.67 W`), dominated by `riemann` (`8.12 W`) and `pres_suction_sparse` (`4.40 W`).
  - On `OP-11 1.5 mm`, `no_suction` already dropped pinion `P_1` from `25.6 -> 12.7 W` (vs Liu CFD `13.6 W`), only hurting the wheel (`43.3 -> 16.8 W`) because it stripped dense submerged cohesion (`ksum >= 0.80`) simultaneously.

### Rank 3 (Explains Missing `v_t^3` Wheel Scaling & `35 mm` Axial Liquid Cliffs) — Missing Subgrid Turbulence & Tooth-Trough Evacuation
- **Mechanism:** Both `OP-11` (`Re_2 = 8,790–10,562`) and `OP-12` (`Re_2 = 11,200–13,457`) lie **`3.9×–6.0×` above the Changenet–Velex turbulent churning threshold (`Re_c ~ 2,250`)**. Liu et al. (2018/2019, `liu-2019-fzg-sph.pdf`) proved that **even full 2-phase oil+air SPH (`nanoFluidX`, `1.0 mm`, `2.99 M` particles) underpredicts FZG C-PT churning torque by `55%–82%`**, attributing the deficit to missing turbulence modelling (side-wall shear + tooth-detachment vortices) and sharp kernel-support velocity drops.
- **Forensic proof (Track 2 & Track 3):** Submerged wheel tooth-trough fill collapses from `98.7%` (`t = 0`) to **`0.0%` by `t = 0.05 s`** (`OP-11`/`OP-12 1.0 mm`), leaving submerged teeth contributing only **`2.36 W` (`OP-11`)** and **`3.25 W` (`OP-12`)** while `35 mm`-tall vertical liquid walls stand `1 mm` axially outside the teeth — blocked from refilling by axial shear dilatancy, `1,094 Hz` `corner_exact_normal` kicks, and zero atmospheric/emulsion refill pressure.

### Rank 4 (Geometry Sensitivity, `0.0%` Solver Cost) — Housing Clearances & Rotating Hubs / Static Shafts
- `M1-036` currently uses the shaftless Hildebrand (2022) housing (`260 × 171 × 56 mm`, `rig.csv`). Compact TUM/FZG rig variants (`210 × 175 × 56 mm`, Murthy et al. 2025 Sec. 3.1) and `30–60 mm` OD rotating hubs + static shafts (visible in `liu-2019-fzg-sph.pdf` Fig. 1/5 and `ji-2018-multiphase-sph-piv.pdf` Fig. 2) shield the inner pinion web (`7.4–16.5 W` exposed upper-web drag in Track 3) and tighten axial clearances (which Changenet & Velex 2008 show dominate enclosure churning sensitivity). Kept strictly separated from solver physics as a case-builder sensitivity (`C4`).

### Rank 5 (Free-Surface Film Cohesion) — Capillary Cohesion & Gentle Wall Wetting
- Omitted surface tension (`sigma = 0.0305 N/m`) and gentle Laplace wall wetting (`~ -45 Pa`, NOT `-100 kPa`) allow thin emerging films on `M1-035` (`y = 70 -> 136 mm`) and FZG ceiling/tooth films to detach and atomize into isolated droplets.

---

## 3. Ranked Zero/Minimal-Overhead Candidate Improvements (`C1`–`C5`)

All solver candidates are opt-in (`default = false`, `0 ULP` change when off), preserve **`0 B` `sm_86` register spill**, and target **`<= +5%` step-time overhead** (`mixed_2mm <= 0.250 GPU-h/s`, vs `0.226 GPU-h/s` baseline).

### `C1_shear_clean_riemann` (Rank 1 — Primary Cure)
- **Target files:** `kernels/listless_slim.cu:374-396` (Riemann pressure dissipation), `kernels/listless_slim.cu:647-663` (shifting surface band), `kernels/wall_map_fast.cu` (`shift_wall_tangent_exact_normal` & `wall_map_rates`).
- **Two sub-variants to compare head-to-head:**
  - **`C1a` (Balsara shear-switch Riemann limiter):** Compute `div v` and `|curl v|` in the existing Pass-1 / density-rate loop (zero extra neighbor pass; 4 scalars per particle) and multiply fluid-fluid Riemann `beta` by the Balsara switch `f_B = |div v| / (|div v| + |curl v| + 0.001 * c_0 / h)`. In pure shear (`div v = 0, |curl v| > 0`), `f_B -> 0`, eliminating Bagnold shear dilatancy `P_nn,Riemann` and artificial Prandtl viscosity `nu_Riemann` while preserving full acoustic shock/impact damping where `|div v| >> |curl v|`.
  - **`C1b` (MUSCL linear-reconstructed Riemann velocity jump):** Reconstruct pairwise approaching velocity `du_MUSCL = du - 0.5 * (grad v_i + grad v_j) : (r_ij * e_ij)` using a minmod/Venkatakrishnan slope limiter (exact zero on linear shear profiles `v = gamma * y`, full `du` on shocks/impacts).
  - **Paired wall-layer shift unfreeze (`C1_shift`):** Relax `shift_wall_tangent_exact_normal` normal-projection lock for `d > 0.75 dp` (keeping tangent-only strictly for `d <= 0.75 dp`) and allow inward shifting in depleted `Layer-0` (`fill_0 < 0.75`) so `Layer-0` heals immediately once Bagnold repulsion is removed.
- **Budget:** `0 B` spill, `<= +2–4%` step cost (`C1a` ~`+2%`, `C1b` ~`+4%`).
- **Falsifiable prediction:** On `diag_shear_bl`, `fill_0` rises from `0.12 -> >= 0.75`, `u_theta/v_disk` converges in physical `d` (`mm`) rather than `d/dp`, and `delta_1` moves toward `3.8 mm`; on `diag_disk_film_short`, `1.0 mm` collector flow jumps from `34.4 -> >= 85 mL/s`; on `diag_wheel_only`, submerged wheel side-face drag rises `2×–4×`.

### `C2_ksum_splash_gate` (Rank 2 — Pinion Excess Cure)
- **Target files:** `kernels/wall_map_fast.cu:594-620` (`wall_map_rates_multi_f32_impl`).
- **Design:**
  1. **Smooth `ksum` tensile-suction gate:** Gate negative wall pressure (`a_p < 0, b_p < 0`) by `g_suc(ksum) = smoothstep(0.65, 0.85, ksum)` using the already-computed `ksum` lattice/sum buffer (`0` extra neighbor passes). Preserves dense submerged wall cohesion (`ksum >= 0.85`) while eliminating `-200 kPa` artificial suction on sparse airborne splash (`ksum < 0.65`).
  2. **Inelastic droplet wall-Riemann cap:** For sparse impacts (`ksum < 0.75`), cap wall Riemann `beta` at `min(beta, 0.5 * ksum)` (or `0.5 * rho * u_in^2` stagnation bound instead of `12 * rho * u_in^2`), eliminating the `6×` stagnation bounce on the `429–547 rad/s` pinion.
- **Budget:** `0 B` spill, `< +0.5%` step cost.
- **Falsifiable prediction:** On `diag_fzg_2mm_pair`, pinion `P_1` drops `35%–50%` (toward Liu CFD `13.6 W` at `OP-11`) and `f_1` drops from `40–46%` toward `<= 25%` without losing dense submerged wheel torque (`P_2` drop `< 10%` on dense regions).

### `C3_sps_les_wallfn` (Rank 3 — High-`Re` Turbulent Wheel Scaling)
- **Target files:** `kernels/listless_slim.cu` (sub-particle-scale eddy viscosity), `kernels/wall_map_fast.cu:558-569` (high-`Re_d` wall shear).
- **Design:**
  1. **Zero-extra-pass Smagorinsky SPS-LES:** Using the velocity gradient already assembled in `C1` (or pairwise strain rate `|S_ij|`), add `nu_t = (C_s * dp)^2 * |S|` (`C_s = 0.12`, capped at `nu_t <= 20 * nu_phys` for viscous CFL safety) to the pairwise viscous term.
  2. **Smooth high-`Re_d` turbulent wall stress:** When local wall-layer Reynolds number `Re_d = |u_rel,t| * max(d, 0.5 dp) / nu > 130` (corresponding to `y+ > 11.4`), smoothly blend the wall tangential viscosity from laminar `mu` to the Reichardt/log-law effective wall viscosity `mu_eff = mu * (y+ / u+(y+))` (strictly `1.0×` for `Re_d <= 130`, so all laminar `small_set` benchmarks like Poiseuille/Couette/`OP-03` are `0 ULP` unchanged!).
- **Budget:** `0 B` spill, `<= +2%` step cost.
- **Falsifiable prediction:** Recovers turbulent `v_t^2.7–3.0` wheel scaling (`P_2(OP-12) / P_2(OP-11) >= 2.2`, vs `1.54` baseline) and closes the Liu 2018/2019 laminar-SPH `-55%` deficit at `20 m/s`.

### `C4_fzg_housing_hubs` (Rank 4 — Geometry Sensitivity, Case-Builder Only)
- **Target files:** `M1-127` case generator only (`0` solver edits, `0.0%` runtime overhead).
- **Design:** Clean 2×2 sensitivity matrix comparing:
  - Baseline shaftless Hildebrand 2022 box (`260 × 171 × 56 mm`, `rig.csv`) vs compact FZG box (`210 × 175 × 56 mm`, Murthy et al. 2025 Sec. 3.1),
  - Shaftless vs rotating hubs (`30–50 mm` OD) + static shafts shielding the inner pinion/wheel web faces.
- **Falsifiable prediction:** Quantifies exact geometric sensitivity of `P_1`, `P_2`, and `f_1` cleanly separated from solver physics; shields `~5–10 W` of artificial inner-web splash drag on the pinion.

### `C5_capillary_film_cohesion` (Rank 5 — Free-Surface Film Cohesion)
- **Target files:** `kernels/listless_slim.cu` (free-surface band `0.45 < ksum < 0.90`), `kernels/wall_map_fast.cu` (gentle wall wetting).
- **Design:** Akinci-style pairwise cohesion force strictly inside the free-surface band (`sigma = 0.0305 N/m`, zero in bulk `ksum >= 0.90`) + gentle Laplace wall-wetting attraction (`~ -45 Pa` over `0.5 dp < d < 1.5 dp`, `2,000×` smaller than the `-100 kPa` suction bug).
- **Budget:** `0 B` spill, `<= +1.5%` step cost; evaluated only if `C1` alone leaves `M1-035` `1.0 mm` collector flow `< 130 mL/s`.

---

## 4. Literature Alignment (`M1-075`-Clean)

- **Liu et al. (2018/2019, `liu-2019-fzg-sph.pdf`):** Even full 2-phase oil+air `nanoFluidX` SPH at `1.0 mm` (`2.99 M` particles) underpredicted FZG C-PT torque by `55%–82%` and inverted the `20 m/s` viscosity trend — proving that **adding an air phase alone does NOT cure the `55%` churning deficit**; curing shear-dilatancy wall depletion (`C1`) and missing turbulence (`C3`) is mandatory first.
- **Ji et al. (2018, `ji-2018-multiphase-sph-piv.pdf`):** Confirms uniform `1.0 mm` multiphase SPH still misses thin gear films and requires improved wall-bounded turbulence modelling.
- **Changenet & Velex (2007/2008):** Confirms `OP-11`/`OP-12` (`Re = 5,860–11,200`) are firmly turbulent (`Re_c = 2,250`), wheel immersion `(h/R_p)^1.5` (`2.81×` pinion) requires `f_1 ~ 15–20%`, and axial housing clearances dominate enclosure losses.
- **Yu et al. (2025, `arXiv:2512.09904`) & Murthy et al. (2025, `arXiv:2511.00496`):** Confirm GPU multi-million-particle SPH scaling and benchmark Eulerian VOF vs Lagrangian SPH on gearbox oil distribution and churning losses.

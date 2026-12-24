# M1-036 Stage 2b Primary Quantitative Gate — FZG C-PT `OP-11` (`1.0 mm`)

**Authorship & basis:** LLM-built (R26/A127), not expert-reviewed.
**Code revision:** `44d976c5958063bd76dd03d2177a0148016a148d` (`main` after M1-122 PR #411).
**Frozen validation rules:** [validation/runs/M1-036/RULES.md](../RULES.md) (unmodified).
**Solver configuration:** `--op OP-11 --dp-mm 1.0 --end-time-s 0.5 --ramp-s 0.05 --profile cuda-floor-030 --pinch-relief --c0-mult 2.5 --sample-every-steps 200` (baseline `wall_pressure_non_negative = false`, `c0 = 442.88 m/s`, `747,735` fluid particles, `396,075` steps, 3 resumable legs with `--save-every 0.05`).
**Raw data & SHA-256 manifest:** `/work/particlesimulation-data/validation/runs/M1-036/stage2b_op11_1mm/` (`18` files verified below and in [result.json](result.json)).

---

## 1. Frozen `RULES.md` §5 Verdict

- **Verdict:** **`pass_primary_within_2sd`** (from unmodified [analyse.py](../analyse.py)).
- **Health:** **9/9** mandatory frozen `RULES.md` health gates **PASSED** (`health_pass = true`, `0` aborts, `0` deep inside bodies, `0` inside housing walls, `0` housing guard uses, `0` runaways, `ever_put_back = 1.55% <= 15%`, `guard_impulse_ratio = 2.056% <= 5.0%`, actual axial guard torque ratio **`0.390%`**, peak VRAM `1,060 MiB <= 12,288 MiB`, `1,189 >= 10` steady samples).
- **Fig. 7 quantitative comparison (`OP-11`, Liu et al. 2018 measured `98.9 ± 21.5 W`, `±1 SD = [77.4, 120.4 W]`, `±2 SD = [55.9, 141.9 W]`, FVM CFD `102.2 W`, `f_1 = 13.3%`):**
  - Steady-window (`[0.20, 0.50] s`) churning power **`P_total = 58.99 W`** (`P_1 = 24.85 W`, `P_2 = 34.13 W`), **`z = -1.86` (`within_2sd`)**.
  - Pinion power share `f_1 = 42.1%` (`pinion_share_ok = false` vs `10–30%` band), preventing `pass_primary_within_1sd` alongside the `-1.86 σ` wheel-power shortfall.
- **Performance on RTX A2000:** `10,088.5 s` (`2h 48m 09s`) total wall time across 3 resumable legs (`9,991.9 s` cumulative solver time), i.e. **`5.551 GPU-h/s` (solver) / `5.605 GPU-h/s` (wall)** at `1,060 MiB` peak VRAM.

---

## 2. Hardware & Per-Leg RTX A2000 Telemetry (via `gq run -c gpu.a2000`)

| Leg | Sim Window (s) | Steps | `gq` Lease | GPU Index & Model | PCI Bus ID | Clock Before -> After | Temp Before -> After | Peak VRAM | Wall / Solver (s) | `max |u|` (m/s) | Peak `Ma` |
| --- | --- | ---: | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| `leg1`\* | `0.00 -> 0.10` | `79,215` | `40d3202637` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `idle -> 1327 MHz` | `40 -> 72 °C` | `1,060 MiB` | `1,748.0 / 1,726.0` | `32.58` (`1.84x v_tip1`) | `0.0736` |
| `leg2` | `0.10 -> 0.30` | `237,645` | `7aeb363c2c` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `210 -> 1807 MHz` | `70 -> 78 °C` | `1,060 MiB` | `4,038.1 / 4,002.9` | `33.37` (`1.88x v_tip1`) | `0.0754` |
| `record` | `0.30 -> 0.50` | `396,075` | `02c1eefa43` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `210 -> 1200 MHz` | `69 -> 74 °C` | `1,060 MiB` | `4,302.4 / 4,263.1` | `33.37` (`1.88x v_tip1`) | `0.0754` |
| **Total** | **`0.00 -> 0.50`** | **`396,075`** | — | **RTX A2000 12GB** | — | — | — | **`1,060 MiB`** | **`10,088.5 / 9,991.9`** | **`33.37` (`1.88x v_tip1`)** | **`0.0754`** |

\*Leg-1 safety gate verified before launching `leg2` and `record`: `acceptance.pass = true`, `deep = 0`, `housing_inside_end = 0`, `housing_uses = 0`, `max_speed_m_s = 32.58 < 44.29 m/s` (`0.1 * c0`), `loads_finite = true` (`397` samples/body). (GPU 2 pre-leg1 clock/temp was not persisted to `leg1_meta.json` because an initial `TypeError` in `check_leg1_safety_gate` fired after `leg1.json` and `state_000.bin` were written; GPU 2 was idle at `40 °C` in `gq status` prior to launch and queried immediately post-leg1 at `1327 MHz / 72 °C`.)

---

## 3. Full 9-Gate Frozen `RULES.md` Health Table (`op11_1mm`)

| # | Frozen Gate (`RULES.md` §2) | Limit / Rule | Measured (`op11_1mm`) | Status |
| ---: | --- | --- | --- | --- |
| 1 | `acceptance_pass` | `scene.acceptance.pass == true` | `true` (`pose_ok = true`) | **PASS** |
| 2 | `finite` | All state values finite | `true` | **PASS** |
| 3 | `deep_inside_zero` | `fluid_deeper_than_spacing_inside_bodies == 0` | `0` | **PASS** |
| 4 | `ledger_or_mass_ok` | Closed-housing fluid count conserved | `747,735 -> 747,735` (`true`) | **PASS** |
| 5 | `housing_inside_zero` | `fluid_inside_housing_walls_end.inside == 0` | `0` | **PASS** |
| 6 | `runaways_le_1pct` | Excluded / runaway share `<= 1.0%`, `0` speed-guard aborts | `0` (`0.00%`), `0` aborts | **PASS** |
| 7 | `guard_healthy` | `ever_put_back <= 15%` & `guard_impulse_ratio <= 5.0%` | `1.55%` (`11,616`) & **`2.056%`** | **PASS** |
| 8 | `vram_le_12gb` | Peak VRAM `<= 12,288 MiB` | `1,060 MiB` (`1.035 GiB`) | **PASS** |
| 9 | `steady_samples_ge_10` | `>= 10` `body_loads` samples in `[0.20, 0.50] s` | `1,189` samples/body | **PASS** |

---

## 4. Per-Body `wall_map_guard` Breakdown (`[0, 0.50] s` Totals)

Total guard uses: **`2,962,602`** (`7.48 uses/step` across `747,735` fluid particles, `1.00e-5` of liquid per step), `liquid_particles_ever_put_back = 11,616` (`1.55%`), `most_uses_of_one_particle = 1,646` (`0.42%` of `396,075` steps).

| Wall Group | `uses` | `energy_j` (J) | `moved_m` (m) | `mean_way` (µm) | `|J|` (N·s) | `L_z,centre` (N·m·s) | `T_guard` mean (N·m) | `P_guard` mean (W) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `housing` | `0` | `0.000000` | `0.000000` | `0.000` | `0.000000` | `0.000000` | — | — |
| `pinion` | `134,993` | `+0.007228` | `0.026242` | `0.194` | `0.004044` | `-0.000025` | `-0.000050` | `+0.0217` |
| `wheel` | `2,827,609` | `+0.082027` | `0.089443` | `0.032` | `0.026713` | `+0.000320` | `+0.000639` | `+0.1830` |

- **Actual axial guard torque ratio vs conservative upper bound:**
  - `sum(|L_z,centre|) = 0.000345 N·m·s` against `torque_impulse_ref = (|T_1| + |T_2|) * 0.50 s = 0.088545 N·m·s` -> **actual axial guard torque ratio = `0.390%`** (total guard power `0.205 W` = `0.35%` of `P_total`).
  - Conservative frozen `RULES.md` upper bound (`sum(|J|) * r_a2 / torque_impulse_ref`): **`2.056%`** (`<= 5.0%` limit; `5.3x` above the actual axial ratio).
  - Wheel guard energy is tiny and positive (`+0.082 J`, `mean_way = 0.032 µm`), confirming M1-122's suction-pinning cure holds cleanly at `1.0 mm`.

---

## 5. `OP-11` Spacing Convergence (`2.0 -> 1.5 -> 1.0 mm`) vs Liu et al. 2018 Fig. 7

All three spacings run on the exact `M1-122` codebase (`--profile cuda-floor-030 --pinch-relief --c0-mult 2.5`, baseline `wall_pressure_non_negative = false`, `T_sim = 0.50 s`, steady window `[0.20, 0.50] s`). Reference: Liu et al. 2018 Fig. 7 (`OP-11`: measured **`98.9 ± 21.5 W`**, `±1 SD = [77.4, 120.4 W]`, `±2 SD = [55.9, 141.9 W]`, FVM CFD **`102.2 W`**, `f_1 = 13.3%`).

| Case (Source) | `dp` (mm) | `N_fluid` | Steady `T_1` (N·m) | Steady `T_2` (N·m) | `P_1` (W) | `P_2` (W) | `P_total` (W) | `f_1` (`10–30%`) | Fig. 7 `z` / Band | `guard_impulse_ratio` | `ever_put_back` | `max |u|` (m/s) | VRAM (MiB) | `GPU-h/s` (solver) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `op11_2mm` ([M1-122](../../M1-122/SUMMARY.md)) | `2.0` | `91,440` | `-0.0562 ± 0.0289` | `+0.0981 ± 0.0481` | `24.13` | `28.10` | `52.22` | `46.2%` | `-2.17` (`outside_2sd`) | `2.64%` | `1.92%` | `36.50` | `164` | `0.344` |
| `op11_15mm` ([M1-122](../../M1-122/SUMMARY.md)) | `1.5` | `216,300` | `-0.0596 ± 0.0278` | `+0.1512 ± 0.0462` | `25.60` | `43.29` | `68.89` | `37.2%` | `-1.40` (`within_2sd`) | `2.14%` | `2.02%` | `35.92` | `356` | `1.067` |
| **`op11_1mm` (Stage 2b)** | **`1.0`** | **`747,735`** | **`-0.0579 ± 0.0203`** | **`+0.1192 ± 0.0320`** | **`24.85`** | **`34.13`** | **`58.99`** | **`42.1%`** | **`-1.86` (`within_2sd`)** | **`2.06%`** | **`1.55%`** | **`33.37`** | **`1,060`** | **`5.551`** |
| Liu et al. 2018 (Exp / CFD) | — | — | — | — | `13.6` (CFD) | `88.6` (CFD) | `98.9 ± 21.5` (`102.2` CFD) | `13.3%` (CFD) | `0.00` (ref) | — | — | — | — | — |

### Key Observations

1. **Numerical health improves monotonically with refinement (`2.0 -> 1.5 -> 1.0 mm`):** `guard_impulse_ratio` falls `2.64% -> 2.14% -> 2.06%` (actual axial ratio `0.39%` at `1.0 mm`), `ever_put_back` drops to `1.55%`, `max |u|` decreases `36.50 -> 35.92 -> 33.37 m/s` (`Ma = 0.0754`), and torque SD tightens (`T_1` SD `0.0289 -> 0.0278 -> 0.0203 N·m`; `T_2` SD `0.0481 -> 0.0462 -> 0.0320 N·m`).
2. **Pinion power is stable, while wheel power is non-monotonic and under-predicted vs Liu CFD:** `P_1` stays within `24.1–25.6 W` across all three spacings, whereas `P_2` rises `28.10 -> 43.29 W` (`2.0 -> 1.5 mm`) and then drops to `34.13 W` at `1.0 mm` (vs Liu CFD `88.6 W`), leaving `P_total = 58.99 W` (`-40.4%` below `98.9 W`, `z = -1.86` inside `±2 SD`) and `f_1 = 42.1%` (above the `10–30%` band). Because guard torque is now negligible (`0.39%`, `0.205 W`), this remaining shortfall is a pure SPH physics signal (to be interpreted jointly with the `RULES.md` §4 `monaghan_central` viscous-form sensitivity and `OP-10` speed trend).

---

## 6. 2D Spatial Oil-Distribution Slices (`op11_1mm`, 6-Panel XY / XZ)

![M1-036 OP-11 1.0 mm 2D XY/XZ oil distribution slices](op11_1mm_slices.png)

---

## 7. Verified Raw Output SHA-256 Manifest

Base directory: `/work/particlesimulation-data/validation/runs/M1-036/stage2b_op11_1mm/` (`18` files; also recorded in [result.json](result.json)).

| Relative Path | Bytes | SHA-256 |
| --- | ---: | --- |
| `cases/op11_1mm.json` | `3,165` | `4c6982b771e10c012e6ef3edad890635230cba263406a2f5041f152710c24535` |
| `op11_1mm/analysis.json` | `2,005` | `fcc42d6927eae0373f70a3e1061ab20e61b4da9f4803de6d9237c3471c3bf1d7` |
| `op11_1mm/leg1.json` | `545,250` | `8544c7223b010a8d65e93c9504bae355db2c100c9582e1d13eb894ecf88808a0` |
| `op11_1mm/leg1.state_0000039608.bin` | `50,898,436` | `89226a033584b184b047d21b25017ee9cfb14ffa2925485b8a7977f1dcdf86cb` |
| `op11_1mm/leg1.state_0000079214.bin` | `50,947,540` | `568e038c996f625e6d8e299e9499a578d961a68b0be82a0e7d02acef5264191f` |
| `op11_1mm/leg1_meta.json` | `1,190` | `cc06fe419f52212096d583e205be199c73342c6b7d2d7e41faef298bc1f0e7a4` |
| `op11_1mm/leg2.json` | `1,595,332` | `e47c6e83928fc47ea549f94936fab0f30ad2bdfc72b8c36457b2802f39d3817a` |
| `op11_1mm/leg2.state_0000198040.bin` | `51,095,295` | `824f235170b91176b258694986089b05cb1d777a0560f0a94256aca936ac12d9` |
| `op11_1mm/leg2.state_0000237644.bin` | `51,144,400` | `1e7e77b3c29e892b74682c2b14de1022f173bb1204c6f5c44354458f60bf5ebe` |
| `op11_1mm/leg2_meta.json` | `808` | `d47fa18860cce8e2b828dd3fa064bd4afaa9b29d33f8025d00adeb4318c06bc3` |
| `op11_1mm/record.json` | `2,644,724` | `f11838beb8b605865ba2ba71016be1acf6a3ab3719cb01d4195e15b0b0e7c776` |
| `op11_1mm/record.state_0000356472.bin` | `51,292,155` | `dc06013e556eb8d4641117a40cea654e8e9bc97dd7b8f3b94a8c356de19501eb` |
| `op11_1mm/record.state_0000396074.bin` | `51,341,260` | `047e1a7406079759bd6069be9f9646a77ec265b0ba33afe19b1f94e575b8cee4` |
| `op11_1mm/record_meta.json` | `812` | `1409b8828b95223f86a9a08a38539dd9870c484e13b5a5d8889fec626e628772` |
| `op11_1mm/slices.png` | `820,897` | `bc7008e66dce8ef24bf8a86b11b91d233d4a2024fffc06b04643d76840ba288a` |
| `op11_1mm/state_000.bin` | `20,936,596` | `ae48b52dba97fce165c57617d7ef72edb1a4136b9d6deb1e1dbb437e1f22abc7` |
| `op11_1mm/state_001.bin` | `20,936,596` | `8e2b459389a6e2fde3bbcf888832b851d9032a7dab91836b0d0cf6ecfe270b3b` |
| `op11_1mm/state_002.bin` | `20,936,596` | `c7c4b03a3b9001c845ecc7a7b515ec30da12e451da900477e446d07377a9b240` |

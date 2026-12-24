# M1-036 Stage 3 High-Speed Extension — FZG C-PT `OP-12` (`2.0 / 1.5 / 1.0 mm`)

**Authorship & basis:** LLM-built (R26/A130), not expert-reviewed.
**Code revision:** `c1ab9902562e7f327367de1c8a6ce61d21fe62a0` (`main` after M1-122 PR #411, R26/A128 PR #413, and R26/A127 PR #415).
**Frozen validation rules:** [validation/runs/M1-036/RULES.md](../RULES.md) (unmodified).
**Reference dataset:** [validation/data/fzg_cpt/operating_points.csv](../../../data/fzg_cpt/operating_points.csv) (Liu et al. 2018 Fig. 7, CC BY 4.0; `±0.5 W` digitisation uncertainty).
**Solver configuration:** `--op OP-12 --dp-mm {2.0,1.5,1.0} --end-time-s 0.5 --ramp-s 0.05 --profile cuda-floor-030 --pinch-relief --c0-mult 2.5 --sample-every-steps 200` (baseline `wall_pressure_non_negative = false`, `c0 = 564.26 m/s`, `n_1 = 5225 rpm`, `n_2 = 3483.3 rpm`, `v_t = 20.0 m/s`, `v_tip1 = 22.570 m/s`, `T_sim = 0.50 s`, 3 resumable legs with `--save-every 0.05`).
**Raw data & SHA-256 manifest:** `/work/particlesimulation-data/validation/runs/M1-036/stage3_op12/` (`61` raw files verified below and in [result.json](result.json)).

---

## 1. Executive Findings

- **All 3 `OP-12` spacings (`2.0 / 1.5 / 1.0 mm`) completed `100%` of `T_sim = 0.50 s` with `0` aborts and PASSED `9/9` frozen `RULES.md` health gates** (`health_pass = true`, `deep = 0`, `housing_inside_end = 0`, `housing_uses = 0`, `runaways = 0`, `ever_put_back = 1.05–1.28% <= 15%`, `guard_impulse_ratio = 1.65–2.97% <= 5.0%`, actual axial guard torque ratio **`0.285–0.421%`**, peak VRAM `164–1,060 MiB <= 12,288 MiB`).
- **Stage 3a health gate (`op12_2mm` + `op12_15mm`) PASSED (`9/9` each), unlocking gated 3-leg `op12_1mm`:** `op12_1mm` leg 1 (`0.00 -> 0.10 s`) passed its safety gate cleanly (`acceptance_pass = true`, `deep = 0`, `housing_inside_end = 0`, `housing_uses = 0`, `max_u = 40.88 m/s < 56.43 m/s`, `505` finite load samples/body), and legs 2–3 completed through `0.50 s` (`504,625` steps) in `3h 27m 49s` wall (`6.890 GPU-h/s` solver / `6.927 GPU-h/s` wall) at `1,060 MiB` peak VRAM.
- **Monotonic refinement on `OP-12` (`2.0 -> 1.5 -> 1.0 mm`), remaining below Liu Fig. 7 at `20.0 m/s`:** Steady-window (`[0.20, 0.50] s`) churning power increases monotonically with resolution **`46.47 -> 55.69 -> 86.40 W`** (`+85.9%` from `2.0` to `1.0 mm`, `+55.1%` from `1.5` to `1.0 mm`), while pinion share tightens monotonically toward Liu CFD (`15.0%`): **`44.9% -> 40.9% -> 39.3%`**, and `guard_impulse_ratio` falls monotonically **`2.97% -> 2.12% -> 1.65%`** (actual axial ratio **`0.421% -> 0.361% -> 0.285%`**). At `1.0 mm`, `P_total = 86.40 W` (`z = -3.65`, `outside_2sd`, `verdict = pass_health_outside_band`) remains `-57.0%` below Liu Fig. 7 (`201.1 ± 31.4 W`, CFD `194.2 W`).
- **Three-speed churning curve (`OP-10 -> OP-11 -> OP-12` at `1.0 mm`) is strictly monotonic (`31.99 -> 58.99 -> 86.40 W`):** With guard torque negligible (`0.19–0.39%`), the growing high-speed shortfall (`+33.8%` at `10.5 m/s` -> `-40.4%` at `15.7 m/s` -> `-57.0%` at `20.0 m/s`) and elevated pinion share (`39.3–43.6%` vs CFD `13.3–23.4%`) give a clean physics signal across the full speed range.

---

## 2. CPU `--init-only` Preflight (`0` GPU Time)

| Case | `dp` (mm) | Fluid Count (Expected) | Inside Bodies | `c0` (m/s) | `wall_pressure_non_negative` | `dt_acoustic` (s) | `dt_viscous` (s) | Acoustic-Limited | Preflight |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- | --- |
| `op12_2mm` | `2.0` | `91,440` (`91,440`) | `0` | `564.26` | `false` | `2.180e-06` | `1.184e-02` | `true` | **PASS** |
| `op12_15mm` | `1.5` | `216,300` (`216,300`) | `0` | `564.26` | `false` | `1.635e-06` | `6.661e-03` | `true` | **PASS** |
| `op12_1mm` | `1.0` | `747,735` (`747,735`) | `0` | `564.26` | `false` | `1.090e-06` | `2.961e-03` | `true` | **PASS** |

---

## 3. Hardware & Per-Leg RTX A2000 Telemetry (via `gq run -c gpu.a2000`)

| Case / Leg | Sim Window (s) | Steps | `gq` Lease | GPU Index & Model | PCI Bus ID | Clock Before -> After | Temp Before -> After | Peak VRAM | Wall / Solver (s) | `max |u|` (m/s) | Peak `Ma` |
| --- | --- | ---: | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| `op12_2mm` `leg1` | `0.00 -> 0.10` | `50,463` | `4016178346` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `210 -> 1815 MHz` | `45 -> 73 °C` | `164 MiB` | `149.7 / 142.4` | `41.21` (`1.83x`) | `0.0730` |
| `op12_2mm` `leg2` | `0.10 -> 0.30` | `151,389` | `4016178346` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `1815 -> 1807 MHz` | `72 -> 77 °C` | `164 MiB` | `335.6 / 294.5` | `41.21` (`1.83x`) | `0.0730` |
| `op12_2mm` `record` | `0.30 -> 0.50` | `252,315` | `4016178346` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `1807 -> 1807 MHz` | `77 -> 77 °C` | `164 MiB` | `308.5 / 298.0` | `44.67` (`1.98x`) | `0.0792` |
| **`op12_2mm` Total** | **`0.00 -> 0.50`** | **`252,315`** | **`4016178346`** | **RTX A2000 12GB** | — | — | — | **`164 MiB`** | **`793.8 / 734.9`** | **`44.67` (`1.98x`)** | **`0.0792`** |
| `op12_15mm` `leg1` | `0.00 -> 0.10` | `67,284` | `7d56b4a2ac` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `210 -> 1807 MHz` | `66 -> 77 °C` | `356 MiB` | `474.0 / 431.4` | `39.26` (`1.74x`) | `0.0696` |
| `op12_15mm` `leg2` | `0.10 -> 0.30` | `201,852` | `7d56b4a2ac` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `1200 -> 1807 MHz` | `76 -> 77 °C` | `356 MiB` | `951.4 / 911.0` | `40.23` (`1.78x`) | `0.0713` |
| `op12_15mm` `record` | `0.30 -> 0.50` | `336,420` | `7d56b4a2ac` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `1807 -> 1807 MHz` | `77 -> 77 °C` | `356 MiB` | `975.2 / 962.6` | `40.23` (`1.78x`) | `0.0713` |
| **`op12_15mm` Total** | **`0.00 -> 0.50`** | **`336,420`** | **`7d56b4a2ac`** | **RTX A2000 12GB** | — | — | — | **`356 MiB`** | **`2,400.5 / 2,305.0`** | **`40.23` (`1.78x`)** | **`0.0713`** |
| `op12_1mm` `leg1`\* | `0.00 -> 0.10` | `100,925` | `81f41b8673` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `210 -> 1807 MHz` | `48 -> 77 °C` | `1,060 MiB` | `2,338.4 / 2,315.8` | `40.88` (`1.81x`) | `0.0725` |
| `op12_1mm` `leg2` | `0.10 -> 0.30` | `302,775` | `d28b71fbc1` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `210 -> 1882 MHz` | `63 -> 71 °C` | `1,060 MiB` | `4,909.8 / 4,885.5` | `41.46` (`1.84x`) | `0.0735` |
| `op12_1mm` `record` | `0.30 -> 0.50` | `504,625` | `7610373178` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `210 -> 1545 MHz` | `65 -> 70 °C` | `1,060 MiB` | `5,221.2 / 5,199.9` | `41.46` (`1.84x`) | `0.0735` |
| **`op12_1mm` Total** | **`0.00 -> 0.50`** | **`504,625`** | — | **RTX A2000 12GB** | — | — | — | **`1,060 MiB`** | **`12,469.4 / 12,401.2`** | **`41.46` (`1.84x`)** | **`0.0735`** |

\*`op12_1mm` leg-1 safety gate verified prior to `leg2`/`record`: `acceptance_pass = true`, `deep = 0`, `housing_inside_end = 0`, `housing_uses = 0`, `max_speed_m_s = 40.88 < 56.43 m/s` (`0.1 * c0`), `loads_finite = true` (`505` samples/body), `guard_ever_put_back = 2,150` (`0.29%`).

---

## 4. Full 9-Gate Frozen `RULES.md` Health Table (**3/3 Cases `9/9` PASS**)

| # | Frozen Gate (`RULES.md` §2) | Limit / Rule | `op12_2mm` | `op12_15mm` | `op12_1mm` | Status |
| ---: | --- | --- | --- | --- | --- | --- |
| 1 | `acceptance_pass` | `scene.acceptance.pass == true` | `true` | `true` | `true` | **3/3 PASS** |
| 2 | `finite` | All state values finite | `true` | `true` | `true` | **3/3 PASS** |
| 3 | `deep_inside_zero` | `fluid_deeper_than_spacing_inside_bodies == 0` | `0` | `0` | `0` | **3/3 PASS** |
| 4 | `ledger_or_mass_ok` | Closed-housing fluid count conserved | `91,440` (`true`) | `216,300` (`true`) | `747,735` (`true`) | **3/3 PASS** |
| 5 | `housing_inside_zero` | `fluid_inside_housing_walls_end.inside == 0` | `0` | `0` | `0` | **3/3 PASS** |
| 6 | `runaways_le_1pct` | Excluded share `<= 1.0%`, `0` aborts | `0` (`0.00%`) | `0` (`0.00%`) | `0` (`0.00%`) | **3/3 PASS** |
| 7 | `guard_healthy` | `ever_put_back <= 15%` & `impulse_ratio <= 5.0%` | `1.28%` / `2.97%` | `1.05%` / `2.12%` | `1.12%` / `1.65%` | **3/3 PASS** |
| 8 | `vram_le_12gb` | Peak VRAM `<= 12,288 MiB` | `164 MiB` | `356 MiB` | `1,060 MiB` | **3/3 PASS** |
| 9 | `steady_samples_ge_10` | `>= 10` `body_loads` samples in `[0.20, 0.50] s` | `758` | `1,011` | `1,515` | **3/3 PASS** |

---

## 5. Per-Body `wall_map_guard` Breakdown (`[0, 0.50] s` Totals)

| Case | Body | `uses` | `most_uses` (run) | `energy_j` (J) | `moved_m` (m) | `mean_way` (µm) | `|J|` (N·s) | `L_z,centre` (N·m·s) | `T_guard` (N·m) | `P_guard` (W) | Actual Axial Guard Torque Ratio | `guard_impulse_ratio` Upper Bound |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `op12_2mm` | `housing` | `0` | `909` | `0.000000` | `0.000000` | `0.000` | `0.000000` | `0.000000` | — | — | **`0.421%`** (`0.410%` power) | `2.967%` |
| `op12_2mm` | `pinion` | `19,663` | — | `+0.026487` | `0.013935` | `0.709` | `0.007933` | `-0.000067` | `-0.000133` | `+0.0728` | — | — |
| `op12_2mm` | `wheel` | `113,182` | — | `+0.042224` | `0.011914` | `0.105` | `0.019215` | `+0.000161` | `+0.000323` | `+0.1177` | — | — |
| `op12_15mm` | `housing` | `0` | `1,048` | `0.000000` | `0.000000` | `0.000` | `0.000000` | `0.000000` | — | — | **`0.361%`** (`0.331%` power) | `2.124%` |
| `op12_15mm` | `pinion` | `26,723` | — | `+0.012306` | `0.008618` | `0.322` | `0.003288` | `-0.000028` | `-0.000056` | `+0.0308` | — | — |
| `op12_15mm` | `wheel` | `411,621` | — | `-0.090208` | `0.022892` | `0.056` | `0.020367` | `-0.000210` | `-0.000420` | `-0.1532` | — | — |
| `op12_1mm` | `housing` | `0` | `1,621` | `0.000000` | `0.000000` | `0.000` | `0.000000` | `0.000000` | — | — | **`0.285%`** (`0.253%` power) | `1.654%` |
| `op12_1mm` | `pinion` | `121,258` | — | `+0.003149` | `0.020861` | `0.172` | `0.004045` | `-0.000014` | `-0.000029` | `+0.0158` | — | — |
| `op12_1mm` | `wheel` | `2,223,488` | — | `+0.089695` | `0.066308` | `0.030` | `0.024710` | `+0.000278` | `+0.000557` | `+0.2031` | — | — |

Across all three `OP-12` spacings, `wall_map_guard` stays strictly bounded (`housing_uses = 0`, wheel `mean_way` shrinking `0.105 -> 0.056 -> 0.030 µm`, actual axial guard torque ratio falling `0.421% -> 0.361% -> 0.285%`, total guard power `0.184–0.219 W` = `0.25–0.41%` of `P_total`).

---

## 6. `OP-12` Spacing Convergence (`2.0 -> 1.5 -> 1.0 mm`) vs Liu et al. 2018 Fig. 7

Reference (Liu et al. 2018 Fig. 7, `OP-12`, `n_1 = 5225 rpm`, `v_t = 20.0 m/s`): **Measured `201.1 ± 31.4 W`** (`±1 SD = [169.7, 232.5 W]`, `±2 SD = [138.3, 263.9 W]`), **FVM CFD `194.2 W`**, **CFD pinion share `f_1 = 15.0%`**.

| Case | `dp` (mm) | `N_fluid` | Steady `T_1` (N·m) | Steady `T_2` (N·m) | `P_1` (W) | `P_2` (W) | `P_total` (W) | `f_1` (`10–30%`) | Fig. 7 `z` / Band | `guard_impulse_ratio` (actual axial) | `ever_put_back` | `max |u|` (m/s) | VRAM (MiB) | `GPU-h/s` (solver / wall) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: | ---: |
| `op12_2mm` | `2.0` | `91,440` | `-0.0381 ± 0.0329` | `+0.0702 ± 0.0504` | `20.87` | `25.61` | `46.47` | `44.9%` | `-4.92` (`outside_2sd`) | `2.97%` (`0.421%`) | `1.28%` | `44.67` | `164` | `0.408 / 0.441` |
| `op12_15mm` | `1.5` | `216,300` | `-0.0416 ± 0.0249` | `+0.0903 ± 0.0399` | `22.76` | `32.93` | `55.69` | `40.9%` | `-4.63` (`outside_2sd`) | `2.12%` (`0.361%`) | `1.05%` | `40.23` | `356` | `1.281 / 1.334` |
| **`op12_1mm`** | **`1.0`** | **`747,735`** | **`-0.0620 ± 0.0233`** | **`+0.1439 ± 0.0372`** | **`33.92`** | **`52.48`** | **`86.40`** | **`39.3%`** | **`-3.65` (`outside_2sd`)** | **`1.65%` (`0.285%`)** | **`1.12%`** | **`41.46`** | **`1,060`** | **`6.890 / 6.927`** |
| Liu et al. 2018 (Exp / CFD) | — | — | — | — | `29.1` (CFD) | `165.1` (CFD) | `201.1 ± 31.4` (`194.2` CFD) | `15.0%` (CFD) | `0.00` (ref) | — | — | — | — | — |

---

## 7. Three-Speed Churning Curve Summary (`OP-10` / `OP-11` / `OP-12`, `2.0 / 1.5 / 1.0 mm` vs Liu Fig. 7 & CFD)

All 9 baseline cases run on the identical `M1-122` solver (`--profile cuda-floor-030 --pinch-relief --c0-mult 2.5`, `wall_pressure_non_negative = false`, `T_sim = 0.50 s`, steady window `[0.20, 0.50] s`), and **9/9** passed **9/9** frozen `RULES.md` health gates with `0` aborts.

| Operating Point (`v_t`) | Source (`2.0 / 1.5 / 1.0 mm`) | `P_total` `2.0 mm` (W) | `P_total` `1.5 mm` (W) | `P_total` `1.0 mm` (W) | `f_1` `1.0 mm` | Fig. 7 `z` (`1.0 mm`) | Band (`1.0 mm`) | Liu Fig. 7 Exp (W) | Liu FVM CFD (W, `f_1`) | `1.0 mm` `GPU-h/s` (solver) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| `OP-10` (`10.5 m/s`, `2734 rpm`) | [M1-122](../../M1-122/SUMMARY.md) / [A128](../stage2b_op10_and_visc/SUMMARY.md) | `40.77` | `49.30` | **`31.99`** | `43.6%` | **`+0.58`** | **`within_1sd`** | `23.9 ± 14.0` | `27.9` (`23.4%`) | `3.572` (wall) |
| `OP-11` (`15.7 m/s`, `4101 rpm`) | [M1-122](../../M1-122/SUMMARY.md) / [A127](../stage2b_op11_1mm/SUMMARY.md) | `52.22` | `68.89` | **`58.99`** | `42.1%` | **`-1.86`** | **`within_2sd`** | `98.9 ± 21.5` | `102.2` (`13.3%`) | `5.551` |
| **`OP-12` (`20.0 m/s`, `5225 rpm`)** | **Stage 3 (`R26/A130`)** | **`46.47`** | **`55.69`** | **`86.40`** | **`39.3%`** | **`-3.65`** | **`outside_2sd`** | **`201.1 ± 31.4`** | **`194.2` (`15.0%`)** | **`6.890`** |

### Key Physics Takeaways

1. **All 9 baseline churning cases across `OP-10 / OP-11 / OP-12` × `2.0 / 1.5 / 1.0 mm` are numerically clean (`9/9` health gates each, `0` aborts, `housing_uses = 0`, actual axial guard torque `0.19–0.42%`).**
2. **At `1.0 mm`, `P_total` increases monotonically with speed (`31.99 -> 58.99 -> 86.40 W`), while wheel power under-prediction grows with speed:** At `OP-12` `1.0 mm`, pinion power (`33.92 W`) is already slightly above Liu CFD (`29.1 W`), whereas wheel power (`52.48 W`) is `3.15x` below Liu CFD (`165.1 W`). The `+55.1%` jump from `1.5 mm` (`55.69 W`) to `1.0 mm` (`86.40 W`)—accompanied by visibly richer tooth-tip oil carry and housing-wall spray in the 2D slices below—shows that `OP-12` (`20 m/s`) is not yet grid-converged at `1.0 mm`, alongside single-phase SPH omitting air-phase windage/entrapment.

---

## 8. 2D Spatial Oil-Distribution Slices (6-Panel XY / XZ)

### `op12_2mm` (`2.0 mm`, `t = 0.10, 0.30, 0.50 s`)

![M1-036 OP-12 2.0 mm 2D XY/XZ oil distribution slices](op12_2mm_slices.png)

### `op12_15mm` (`1.5 mm`, `t = 0.10, 0.30, 0.50 s`)

![M1-036 OP-12 1.5 mm 2D XY/XZ oil distribution slices](op12_15mm_slices.png)

### `op12_1mm` (`1.0 mm`, `t = 0.10, 0.30, 0.50 s`)

![M1-036 OP-12 1.0 mm 2D XY/XZ oil distribution slices](op12_1mm_slices.png)

---

## 9. Verified Raw Output SHA-256 Manifest

Base directory: `/work/particlesimulation-data/validation/runs/M1-036/stage3_op12/` (`61` files; also recorded in [result.json](result.json)).

| Relative Path | Bytes | SHA-256 |
| --- | ---: | --- |
| `cases/op12_15mm.json` | `3,166` | `bc350965e46815127ae05cc32dd17b6ddaeb9a0f24cb86512913af21237efc5d` |
| `cases/op12_1mm.json` | `3,165` | `ecc7d7242e133851814d4619f02e2d844fe7bf83fa3f27f23faaf2404498717e` |
| `cases/op12_2mm.json` | `3,165` | `334ffb3151095acf4bf6e68ac3f49b2f79671fcd622e7bad925076cd124a55bb` |
| `op12_15mm/analysis.json` | `2,011` | `defa18d1c087c2392fae3832671e271f47a66ad716ecc874b8a980ba1533525f` |
| `op12_15mm/case_summary.json` | `7,857` | `7d9a051910e1eca53b5c4e111a42d06aa73679c812e1a674249b5171a013ecf1` |
| `op12_15mm/leg1.json` | `464,193` | `fa96698cf5ae39645a4860717831460710727db058ad80c19a413bc95bd0ecd4` |
| `op12_15mm/leg1.state_0000033642.bin` | `14,753,402` | `23d4d0e2c0308f88594c6330ae8b33e11725d1b3c410d00fad452884b2268abd` |
| `op12_15mm/leg1.state_0000067283.bin` | `14,795,081` | `0ecdcc4d4d77cc0845eee547a018071026917c20295c9c6645264af8946783fb` |
| `op12_15mm/leg1_meta.json` | `1,208` | `45230a58ebdee58592cc72af664d5d74c340b90f05e1a9be79a130b116b832a0` |
| `op12_15mm/leg2.json` | `1,352,709` | `14793bd22e939f634cf70964f20ee8b77949a676167f08cb2bb5c5f05f085b3b` |
| `op12_15mm/leg2.state_0000168210.bin` | `14,920,765` | `ae716aada26d51157e6ed5c711e461fb9049558ad0fc6b4e41d1f42a450b4bf7` |
| `op12_15mm/leg2.state_0000201851.bin` | `14,962,429` | `2b12ffac1043ff622d9b65fb8dd71d32b3fcf96f0d8fbcd59febc3ea699f46ae` |
| `op12_15mm/leg2_meta.json` | `799` | `20c35e3c9b8e1cf145442d5cd60e8eb42cbfbd501ee741dbe812616dd5a1ac12` |
| `op12_15mm/record.json` | `2,240,779` | `2b010b911852a52666fab037932b53f48103488aff87f709cd94036db1123023` |
| `op12_15mm/record.state_0000302778.bin` | `15,087,865` | `7f3484d84e68b403eaabf584a00d631ff13a1974e74a2587a669f5e467c960ae` |
| `op12_15mm/record.state_0000336419.bin` | `15,129,777` | `0ac6ed8f1f3274141c6b286083cefd158a3e0060aba9bb6c532b9fe40a2cb31c` |
| `op12_15mm/record_meta.json` | `803` | `6c07274ce6f951f202e83c9ff72dab6357a274ae4dd0a0918af5c6a4c8a2627f` |
| `op12_15mm/slices.png` | `744,739` | `08fff4b3ce8c80f9d96b89abf229b7955c0e6241438a9fd1da3c68f78f914f65` |
| `op12_15mm/state_000.bin` | `6,056,416` | `a529962d14e6864668ef514c6836140d21d09acd5227123543bf99aa1c17c75e` |
| `op12_15mm/state_001.bin` | `6,056,416` | `0b1e61d06268ee255992e361905968b83e7b203ef84a69fc267aef362512e1b4` |
| `op12_15mm/state_002.bin` | `6,056,416` | `3b136f9fe0d5ca2f785d2af8a7c313f7a6503bb10e7650f794669874f7482791` |
| `op12_1mm/analysis.json` | `2,001` | `68bc07ee2d4580e9f077117a1a3ddb50665c29655a47ceb5935f04333ed25dbe` |
| `op12_1mm/case_summary.json` | `7,858` | `54337a6af6290383466398f69aa1b552f05cb4b499945567a74d5dc2c8ae4b6f` |
| `op12_1mm/leg1.json` | `688,117` | `54bc87094ee6f3bfd16460cf2ad3529de863bf4f49e4a05e765a9250fbbd69cf` |
| `op12_1mm/leg1.state_0000050463.bin` | `50,911,829` | `af4ebd865f0b43ca7861e04b78c17eb3eed391358712d864fe495d1364d9bcb1` |
| `op12_1mm/leg1.state_0000100924.bin` | `50,974,325` | `9b194aae42fd4bb0adbe475375edd146091a5f013532399463db7ee178e3721c` |
| `op12_1mm/leg1_meta.json` | `1,214` | `590b99379ccd2ebd70efa92895f529d57db3a2ce6731cee9efb0139e6387ea93` |
| `op12_1mm/leg2.json` | `2,023,357` | `c7b753f8ea53e65e11bff2a32b9f475cd38bda1ed9273c836e12b857e22715cb` |
| `op12_1mm/leg2.state_0000252315.bin` | `51,162,504` | `a39cec9dcd477bc431fd007657820117db46dc5050b4b19c2d525c8e4476e6f2` |
| `op12_1mm/leg2.state_0000302774.bin` | `51,224,999` | `ddc60ee2f91900a1eb80af9cccc8ac6b3e90c78b6fec6183787eac6d3be4d65a` |
| `op12_1mm/leg2_meta.json` | `800` | `d7765dffe0e0cca2ae078fedae49c3aed9e840d7cbfc341371983c9f9abef844` |
| `op12_1mm/record.json` | `3,359,109` | `a2488a49571ed0ffd7c8e75fdd4fdf9829f300871c65805e996baac9a1bd8027` |
| `op12_1mm/record.state_0000454167.bin` | `51,413,179` | `97f267a993167eee256c307f7555f01e186c4bf962e146ab39c5d43a81177798` |
| `op12_1mm/record.state_0000504624.bin` | `51,475,922` | `099737a338ebcd72d30c38c280bd75da20885073183377375a8251f08e38b874` |
| `op12_1mm/record_meta.json` | `805` | `ddb8cc7509e18e8b22a1a3d59de10fb82009e2fab901e6ff4ade253ff39a479d` |
| `op12_1mm/slices.png` | `846,380` | `6e9273ae09be8068380dfeaa852d76b800f1e63ec0aec4c5fe315ae26397696c` |
| `op12_1mm/state_000.bin` | `20,936,596` | `f5b17bc6b6b0481aca6278b3c8c9f5c9dc9ba956dd8c2a93b3da18082f2e4436` |
| `op12_1mm/state_001.bin` | `20,936,596` | `cb3348d7777767ec5ffd6bb160b49489da49ec5f6bb3f1868f235a1e3492e365` |
| `op12_1mm/state_002.bin` | `20,936,596` | `4d051d6ae0271975d429eba2826cf33adf1b63e855ce396e1d3e4de93583a643` |
| `op12_2mm/analysis.json` | `1,994` | `0dda6a5e3289d7b8df1b54908f5b7f42db67d40c2c5502228a3e29258fe46ad4` |
| `op12_2mm/case_summary.json` | `7,829` | `95d1d7c263d137592f178d889e073824968b286156ac1c8bac4a25b0a1843e94` |
| `op12_2mm/leg1.json` | `352,409` | `95da8359138594ac00c44af2223dcc72dfeb4078187dd9f403595a456370be78` |
| `op12_2mm/leg1.state_0000025232.bin` | `6,252,520` | `a712c136d4522b0b36b058ac10025045bb09eabf6e770f56dc7d4d43bcad433c` |
| `op12_2mm/leg1.state_0000050462.bin` | `6,283,768` | `30fbb1bcfa1c8af0e6e6fd48bca29501a45cd0afd57935d4c2894411764ff4c3` |
| `op12_2mm/leg1_meta.json` | `1,205` | `71f1ef27119216ea3fed171fa5126f09699a4baad40f76edcc320a2f4f6cf523` |
| `op12_2mm/leg2.json` | `1,016,700` | `fbe3bc99ea090e487ec5c2c2707bc62c742ba2a0efe0c444d8da865b1f12da9c` |
| `op12_2mm/leg2.state_0000126160.bin` | `6,377,956` | `1a4b552cbbbc6e9326a86772973b783a50df2962d2ae3d4357a91e16a96dcd3f` |
| `op12_2mm/leg2.state_0000151388.bin` | `6,409,203` | `6d7d74725ba31420e5d5de69d1a1d79b23b3ffa35fbbf8b3fe41fb5b7e27b82a` |
| `op12_2mm/leg2_meta.json` | `798` | `cfc84dd5acabda7e8bee42eedd97bd4c30777bfe635988ca57e4e91073d42620` |
| `op12_2mm/record.json` | `1,682,717` | `25410df2af1b36718ed7938129140ce9528e0b18a781eca165fba67f920b297d` |
| `op12_2mm/record.state_0000227088.bin` | `6,503,639` | `65e102668e2295d339c2f2b2a15f79903e536d2eea0346482cbefbfca43939a7` |
| `op12_2mm/record.state_0000252314.bin` | `6,534,886` | `9c9f0502619bfaaf0ca908f321bc14bbb70d2225923064050cb560823b5f190a` |
| `op12_2mm/record_meta.json` | `802` | `a2b9ed9a4aba566abc817b94ea7f75de588da3b7b028ca4af1f803dd8ad0ed65` |
| `op12_2mm/slices.png` | `802,790` | `c9c2d07ff0b116db67a133672e2cc9584dbcede9721b5c05f1ca1a2d770f06a3` |
| `op12_2mm/state_000.bin` | `2,560,336` | `201a3fa1cf8e85023af0244f2c5a7616f6304c941f97476b569cf2938251aada` |
| `op12_2mm/state_001.bin` | `2,560,336` | `c0e1a0f58da55f4e91a42d2755fb9235d7c6584eeaccb96edf1ad7200a3535a1` |
| `op12_2mm/state_002.bin` | `2,560,336` | `92358a0c760985257b847acf8182420218f74a74bf97ef6ae49dea76c7cc79c3` |
| `preflight/op12_15mm_init.json` | `4,391` | `8dbd778b970396117c702f6287b1df05808fe5042d075fb60f6062172d8de461` |
| `preflight/op12_1mm_init.json` | `4,391` | `5c6b9b63ec40549184a979a050aa8ba34af84c588aa614fba478e0ea69719922` |
| `preflight/op12_2mm_init.json` | `4,388` | `393e76d6ae75fae9c00ccb40e9997beba99ecb691571bb105d9c8068122e3008` |
| `preflight/preflight_summary.json` | `1,690` | `2edaa813b6570e6a1fce40102401b832f6f12032ecde29f359e1dd11149d04b4` |

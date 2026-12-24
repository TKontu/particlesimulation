# M1-036 Stage 2b — FZG C-PT `OP-10` (`1.5 / 1.0 mm`) Convergence & `RULES.md` §4 `monaghan_central` Sensitivity

**Authorship & basis:** LLM-built (R26/A128), not expert-reviewed.
**Code revision:** `44d976c5958063bd76dd03d2177a0148016a148d` (`main` after M1-122 PR #411).
**Frozen validation rules:** [validation/runs/M1-036/RULES.md](../RULES.md) (unmodified).
**Reference dataset:** [validation/data/fzg_cpt/operating_points.csv](../../../data/fzg_cpt/operating_points.csv) (Liu et al. 2018 Fig. 7, CC BY 4.0; `±0.5 W` digitisation uncertainty).
**Raw data & SHA-256 manifest:** `/work/particlesimulation-data/validation/runs/M1-036/stage2b_op10_and_visc/` (`57` raw files verified in [result.json](result.json)).

---

## 1. Executive Findings

- **All 3 live Stage 2b cases (`op10_15mm`, `op11_15mm_monaghan_central`, `op10_1mm`) completed `100%` of `T_sim = 0.50 s` with `0` aborts and PASSED `9/9` frozen `RULES.md` health gates** (`health_pass = true`, `housing_uses = 0`, `deep = 0`, `runaways = 0`, `guard_impulse_ratio = 1.72–2.49% <= 5.0%`, actual axial guard torque ratio `0.19–0.24%`).
- **`OP-10` `1.0 mm` (`747,735` fluid particles) landed inside `±1 SD` of Liu Fig. 7:** `P_total = 31.99 W` (`z = +0.58`, `within_1sd` of measured `23.9 ± 14.0 W`, and `+4.09 W` / `+14.7%` above Liu FVM CFD `27.9 W`), completing the `OP-10` `2.0 -> 1.5 -> 1.0 mm` convergence sequence (`40.77 -> 49.30 -> 31.99 W`). Pinion power share `f_1 = 43.6%` remains above the `10–30%` CFD band (`23.4%`), so the combined `analyse.py` verdict reports `pass_primary_within_2sd` per `RULES.md` §5.
- **`RULES.md` §4 `monaghan_central` sensitivity (`OP-11 1.5 mm`) shifted `P_total` by `-17.21%` (`68.89 -> 57.04 W`), triggering a `1.0 mm` `monaghan_central` check:** `P_pinion` dropped `-7.82%` (`25.60 -> 23.60 W`), `P_wheel` dropped `-22.76%` (`43.29 -> 33.44 W`), and `f_1` rose `+4.21 pp` (`37.17% -> 41.38%`, away from Liu CFD `13.3%`), with negligible runtime overhead (`+0.78%` GPU-h/s, `+224 MiB` VRAM). Because `|ΔP_total| = 17.21% > 10%`, `RULES.md` §4 requires a paired `1.0 mm` `monaghan_central` check in follow-on Stage 2/3 work.

---

## 2. Hardware & Device Telemetry (RTX A2000 12 GB via `gq`)

| Case / Leg | `gq` Lease | GPU Index & Model | PCI Bus ID | Clock Before -> After | Temp Before -> After | Wall Time | Peak VRAM |
| --- | --- | --- | --- | --- | --- | ---: | ---: |
| `op10_15mm` (3 legs) | `ee0d4e59c5` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `480 -> 1882 MHz` | `68 -> 73 °C` | `1,190.6 s` (`19.8 m`) | `356 MiB` |
| `op11_15mm_monaghan_central` (3 legs) | `5fcc64bbab` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `435 -> 1807 MHz` | `73 -> 77 °C` | `1,935.2 s` (`32.3 m`) | `580 MiB` |
| `op10_1mm` leg 1 (`0.00 -> 0.10 s`) | `aa0c71d385` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `210 -> 1807 MHz` | `45 -> 77 °C` | `1,217.4 s` (`20.3 m`) | `1,060 MiB` |
| `op10_1mm` leg 2 (`0.10 -> 0.30 s`) | `df911a9df0` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `210 -> 1882 MHz` | `66 -> 72 °C` | `2,538.3 s` (`42.3 m`) | `1,060 MiB` |
| `op10_1mm` leg 3 (`0.30 -> 0.50 s`) | `10f660b797` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `210 -> 1882 MHz` | `65 -> 72 °C` | `2,673.5 s` (`44.6 m`) | `1,060 MiB` |

---

## 3. Frozen `RULES.md` 9-Gate Health & Performance Table (**3/3 Cases `9/9` PASS**)

All runs used `--profile cuda-floor-030 --pinch-relief --c0-mult 2.5 --ramp-s 0.05 --end-time-s 0.5 --sample-every-steps 200` (with `--monaghan-central` added on `op11_15mm_monaghan_central`) and were analysed with unmodified [analyse.py](../analyse.py) (`--render-slices`).

| Case | Fluid Particles | `max |u|` (m/s) | `max |u| / v_tip1` | Peak `Ma` | `accept` / `finite` / `deep` / `housing` / `ledger` / `runaways` | `steady_samples` | `ever_put_back` (`<=15%`) | `guard_impulse_ratio` (`<=5%`) | Peak VRAM (`<=12,288 MiB`) | `health_pass` | `GPU-h/s` |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: |
| `op10_15mm` | `216,300` | `24.51` | `2.08x` | `0.0830` | `true` / `true` / `0` / `0` / `true` / `0` | `529` | `2.68%` (`5,794`) | **`1.72%`** | `356 MiB` | **`true` (9/9)** | `0.661` |
| `op11_15mm_monaghan_central` | `216,300` | `34.31` | `1.94x` | `0.0775` | `true` / `true` / `0` / `0` / `true` / `0` | `793` | `1.90%` (`4,111`) | **`2.49%`** | `580 MiB` | **`true` (9/9)** | `1.075` |
| `op10_1mm` | `747,735` | `24.30` | `2.06x` | `0.0823` | `true` / `true` / `0` / `0` / `true` / `0` | `793` | `2.20%` (`16,441`) | **`2.14%`** | `1,060 MiB` | **`true` (9/9)** | `3.572` |

---

## 4. Per-Body `wall_map_guard` Breakdown

| Case | Body | Uses | `most_uses` (run) | `energy_j` (J) | `moved_m` (m) | `mean_way` (µm) | `Lz_centre` (N·m·s) | `T_guard` (N·m) | `P_guard` (W) | Actual Axial Guard Torque Ratio | `guard_impulse_ratio` Upper Bound |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `op10_15mm` | `housing` | `0` | `1,109` | `0.000000` | `0.000000` | `0.000` | `0.000000` | — | — | **`0.238%`** (`0.222%` power) | `1.716%` |
| `op10_15mm` | `pinion` | `55,755` | — | `+0.008162` | `0.031407` | `0.563` | `-0.000041` | `-8.1e-5` | `+0.0233` | — | — |
| `op10_15mm` | `wheel` | `782,595` | — | `+0.033720` | `0.056614` | `0.072` | `+0.000226` | `+4.52e-4` | `+0.0864` | — | — |
| `op11_15mm_monaghan_central` | `housing` | `0` | `1,316` | `0.000000` | `0.000000` | `0.000` | `0.000000` | — | — | **`0.230%`** (`0.212%` power) | `2.488%` |
| `op11_15mm_monaghan_central` | `pinion` | `47,459` | — | `+0.005933` | `0.018803` | `0.396` | `-0.000027` | `-5.5e-5` | `+0.0236` | — | — |
| `op11_15mm_monaghan_central` | `wheel` | `694,997` | — | `-0.063587` | `0.045945` | `0.066` | `-0.000170` | `-3.40e-4` | `-0.0972` | — | — |
| `op10_1mm` | `housing` | `0` | `1,618` | `0.000000` | `0.000000` | `0.000` | `0.000000` | — | — | **`0.194%`** (`0.173%` power) | `2.138%` |
| `op10_1mm` | `pinion` | `150,383` | — | `+0.001312` | `0.043206` | `0.287` | `-0.000012` | `-2.4e-5` | `+0.0070` | — | — |
| `op10_1mm` | `wheel` | `3,165,828` | — | `+0.017939` | `0.110144` | `0.035` | `+0.000127` | `+2.54e-4` | `+0.0484` | — | — |

Across all 3 runs, the actual axial guard torque (`(|T_guard_pinion| + |T_guard_wheel|) / (|T_1| + |T_2|)`) is **`0.19–0.24%`** (~8–11x smaller than the conservative `|J_guard| * r_a2` upper bound `1.72–2.49%`), confirming that `wall_map_guard` contributes `< 0.11 W` to total churning power.

---

## 5. `OP-10` Spacing Convergence (`2.0 -> 1.5 -> 1.0 mm`) vs Liu et al. 2018 Fig. 7

Reference (Liu et al. 2018 Fig. 7, `OP-10`, `n_1 = 2734 rpm`, `v_t = 10.5 m/s`): **Measured `23.9 ± 14.0 W`** (`±1 SD = [9.9, 37.9] W`, `±2 SD = [0.0, 51.9] W`), **FVM CFD `27.9 W`**, **CFD pinion share `f_1 = 23.4%`**.

| Spacing | Source | Fluid Particles | Steady `T_1` (N·m) | Steady `T_2` (N·m) | `P_pinion` (W) | `P_wheel` (W) | `P_total` (W) | `f_1` | Fig. 7 `z` | Band | `GPU-h/s` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| `2.0 mm` | `M1-122` (`44d976c`) | `91,440` | `-0.0587` | `+0.1255` | `16.81` | `23.96` | `40.77` | `41.2%` | `+1.20` | `within_2sd` | `0.223` |
| `1.5 mm` | `R26/A128` (`op10_15mm`) | `216,300` | `-0.0683` | `+0.1559` | `19.55` | `29.75` | `49.30` | `39.7%` | `+1.81` | `within_2sd` | `0.661` |
| **`1.0 mm`** | **`R26/A128` (`op10_1mm`)** | **`747,735`** | **`-0.0487`** | **`+0.0946`** | **`13.94`** | **`18.06`** | **`31.99`** | **`43.6%`** | **`+0.58`** | **`within_1sd`** | **`3.572`** |
| Reference | Liu et al. 2018 (Exp / CFD) | — | — | — | `6.5` (CFD) | `21.4` (CFD) | `23.9 ± 14.0` / `27.9` | `23.4%` | `0.00` | — | — |

- Refining from `1.5 mm` to `1.0 mm` dropped `P_total` by `-35.1%` (`49.30 -> 31.99 W`), bringing `OP-10` squarely inside `±1 SD` (`z = +0.58`) and within `+4.09 W` of Liu's FVM CFD (`27.9 W`).
- Both pinion (`19.55 -> 13.94 W`, `-28.7%`) and wheel (`29.75 -> 18.06 W`, `-39.3%`) power decreased at `1.0 mm`, leaving `f_1 = 43.6%` still elevated relative to Liu's CFD `23.4%` (consistent with the pinion over-share also observed at `OP-11`).

---

## 6. `RULES.md` §4 `monaghan_central` Sensitivity (`OP-11 1.5 mm`, Paired vs `M1-122`)

Baseline: `M1-122` `op11_15mm` (`44d976c5958063bd76dd03d2177a0148016a148d`, Morris viscosity, `--profile cuda-floor-030 --pinch-relief --c0-mult 2.5`).
Variant: `op11_15mm_monaghan_central` (adds `--monaghan-central`: `viscosity_form = "monaghan_central"`, `viscous_cfl = 0.05`).
Reference (Liu Fig. 7 `OP-11`): **Measured `98.9 ± 21.5 W`**, **FVM CFD `102.2 W`**, **CFD pinion share `f_1 = 13.3%`**.

| Metric | `M1-122` `op11_15mm` (Morris) | `op11_15mm_monaghan_central` | Delta (`monaghan_central` vs Morris) |
| --- | ---: | ---: | ---: |
| `P_total` (W) | `68.89` | `57.04` | **`-17.21%`** (`-11.86 W`) |
| `P_pinion` (W) | `25.60` | `23.60` | **`-7.82%`** (`-2.00 W`) |
| `P_wheel` (W) | `43.29` | `33.44` | **`-22.76%`** (`-9.85 W`) |
| Pinion share `f_1` | `37.17%` | `41.38%` | **`+4.21 pp`** (moves away from CFD `13.3%`) |
| Fig. 7 `z` / Band | `-1.40` (`within_2sd`) | `-1.95` (`within_2sd`) | `-0.55 SD` |
| `guard_impulse_ratio` (upper) | `2.14%` | `2.49%` | `+0.35 pp` (`health_pass = true`) |
| Wall-time cost (`GPU-h/s`) | `1.067` | `1.075` | **`+0.78%`** (`+14.9 s` total wall) |
| Peak VRAM (MiB) | `356` | `580` | `+224 MiB` (`K_kl` map table) |
| **`RULES.md` §4 `1.0 mm` trigger (`|ΔP_total| > 10%`)** | — | — | **`TRIGGERED` (`|-17.21%| > 10%`)** |

- Unlike the single-wheel `M1-118` PR #360 test (where `monaghan_central` increased torque at `1 mm`), in the full dual-gear FZG C-PT gearbox at `1.5 mm` `OP-11`, `monaghan_central` **reduced** `P_total` by `-17.21%` (primarily `-22.76%` on the wheel) and moved both `P_total` (`z = -1.40 -> -1.95`) and `f_1` (`37.2% -> 41.4%`) further from Liu Fig. 7 / CFD.
- Per frozen `RULES.md` §4, because `|ΔP_total| = 17.21% > 10%`, a paired `1.0 mm` `monaghan_central` check is triggered for follow-on Stage 2/3 scheduling.

---

## 7. 2D Spatial Oil-Distribution Slices (6-Panel XY / XZ)

- `op10_15mm` (`OP-10`, `1.5 mm`, `t = 0.10, 0.30, 0.50 s`): [op10_15mm_slices.png](op10_15mm_slices.png)
- `op11_15mm_monaghan_central` (`OP-11`, `1.5 mm`, `monaghan_central`, `t = 0.10, 0.30, 0.50 s`): [op11_15mm_monaghan_central_slices.png](op11_15mm_monaghan_central_slices.png)
- `op10_1mm` (`OP-10`, `1.0 mm`, `t = 0.10, 0.30, 0.50 s`): [op10_1mm_slices.png](op10_1mm_slices.png)

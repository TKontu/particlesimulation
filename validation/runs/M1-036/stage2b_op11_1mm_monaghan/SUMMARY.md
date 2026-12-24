# M1-036 Stage 2b — `RULES.md` §4 Triggered `1.0 mm` `monaghan_central` Sensitivity (`FZG C-PT OP-11`)

**Authorship & basis:** LLM-built (R26/A129), not expert-reviewed.
**Code revision:** `f46f619ff757eea4d6f68937c3c5577eb3947aee` (`main` after `R26/A128` PR #413).
**Frozen validation rules:** [validation/runs/M1-036/RULES.md](../RULES.md) (unmodified).
**Reference dataset:** [validation/data/fzg_cpt/operating_points.csv](../../../data/fzg_cpt/operating_points.csv) (Liu et al. 2018 Fig. 7, CC BY 4.0; `±0.5 W` digitisation uncertainty).
**Raw data & SHA-256 manifest:** `/work/particlesimulation-data/validation/runs/M1-036/stage2b_op11_1mm_monaghan/` (`20` raw files verified in [result.json](result.json)).

---

## 1. Executive Findings

- **`op11_1mm_monaghan_central` (`747,735` fluid particles, `T_sim = 0.50 s`, `396,075` acoustic-limited steps) completed `100%` across 3 resumable RTX A2000 legs with `0` aborts and PASSED `9/9` frozen `RULES.md` health gates** (`health_pass = true`, `housing_uses = 0`, `deep = 0`, `runaways = 0`, `ever_put_back = 1.50% <= 15%`, `guard_impulse_ratio = 2.08% <= 5.0%`, actual axial guard torque ratio `0.351%`, peak VRAM `1,700 MiB <= 12,288 MiB`).
- **Steady churning power landed at `P_total = 59.07 W` (`z = -1.85`, `within_2sd` of Liu Fig. 7 `98.9 ± 21.5 W`, CFD `102.2 W`)**, with `P_pinion = 23.98 W`, `P_wheel = 35.09 W`, and pinion power share `f_1 = 40.6%` (`analyse.py` verdict `pass_primary_within_2sd`).
- **`monaghan_central` spacing refinement (`1.5 -> 1.0 mm`) showed tight convergence (`+3.56%` in `P_total`)** relative to `R26/A128`'s `op11_15mm_monaghan_central` (`57.04 -> 59.07 W`, `P_pinion +1.61%`, `P_wheel +4.94%`, `f_1 -0.78 pp` from `41.38% -> 40.60%`, `z: -1.95 -> -1.85`), at `5.551 GPU-h/s` (`5.16x` wall cost) and `1,700 MiB` VRAM (`2.93x`).
- **Paired `1.0 mm` `monaghan_central` vs Morris `ΔP_total` table:** Pending reconciliation against `R26/A127` (`op11_1mm` Morris baseline) once `A127` merges to `main` (no sibling worktrees were read).

---

## 2. Hardware & Device Telemetry (RTX A2000 12 GB via `gq`)

| Leg | `gq` Lease | GPU Index & Model | PCI Bus ID | Clock Before -> After | Temp Before -> After | Wall Time | Peak VRAM |
| --- | --- | --- | --- | --- | --- | ---: | ---: |
| `leg1` (`0.00 -> 0.10 s`, `79,215` steps) | `cc679acc29` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `210 -> 1200 MHz` | `41 -> 71 °C` | `1,809.5 s` (`30.2 m`) | `1,700 MiB` |
| `leg2` (`0.10 -> 0.30 s`, `237,645` steps) | `6ed3a5d0f6` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `210 -> 1680 MHz` | `59 -> 70 °C` | `3,964.4 s` (`66.1 m`) | `1,700 MiB` |
| `record` (`0.30 -> 0.50 s`, `396,075` steps) | `27a78be571` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `210 -> 1200 MHz` | `64 -> 69 °C` | `4,217.9 s` (`70.3 m`) | `1,700 MiB` |
| **Total (`0.00 -> 0.50 s`)** | 3 legs | GPU `2`, RTX A2000 12GB | `00000000:06:1B.0` | — | `41–71 °C` | **`9,991.8 s` (`166.5 m`)** | **`1,700 MiB`** |

CPU `--init-only` preflight passed prior to GPU launch (`747,735` fluid particles, `0` fluid particles inside solids, `viscosity_form = "monaghan_central"`, `c0 = 442.88 m/s`, acoustic-limited `dt`). Leg-1 safety gate passed (`acceptance.pass = true`, `deep = 0`, `housing_uses = 0`, `max |u| = 32.91 m/s < 0.1 * c0 = 44.29 m/s`, `397` finite load samples per body).

---

## 3. Frozen `RULES.md` 9-Gate Health & Performance Table (**`9/9` PASS**)

Run parameters: `--op OP-11 --dp-mm 1.0 --end-time-s 0.5 --ramp-s 0.05 --profile cuda-floor-030 --pinch-relief --c0-mult 2.5 --monaghan-central --sample-every-steps 200`, analysed with unmodified [analyse.py](../analyse.py) (`--render-slices`).

| Case | Fluid Particles | `max \|u\|` (m/s) | `max \|u\| / v_tip1` | Peak `Ma` | `accept` / `finite` / `deep` / `housing` / `ledger` / `runaways` | `steady_samples` (`>=10`) | `ever_put_back` (`<=15%`) | `guard_impulse_ratio` (`<=5%`) | Peak VRAM (`<=12,288 MiB`) | `health_pass` | `GPU-h/s` |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: |
| `op11_1mm_monaghan_central` | `747,735` | `38.45` | `2.17x` | `0.0868` | `true` / `true` / `0` / `0` / `true` / `0` | `1,189` | `1.50%` (`11,228`) | **`2.08%`** | `1,700 MiB` | **`true` (9/9)** | `5.551` |

---

## 4. Per-Body `wall_map_guard` Breakdown

| Body | Uses | `most_uses` (run) | `energy_j` (J) | `moved_m` (m) | `mean_way` (µm) | `Lz_centre` (N·m·s) | `T_guard` (N·m) | `P_guard` (W) | Actual Axial Guard Torque Ratio | `guard_impulse_ratio` Upper Bound |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `housing` | `0` | `2,024` | `0.000000` | `0.000000` | `0.000` | `0.000000` | — | — | **`0.351%`** (`0.313%` power) | `2.077%` |
| `pinion` | `129,694` | — | `+0.004414` | `0.024085` | `0.186` | `-0.000020` | `-4.0e-5` | `+0.0170` | — | — |
| `wheel` | `2,840,867` | — | `+0.075657` | `0.091317` | `0.032` | `+0.000293` | `+5.87e-4` | `+0.1680` | — | — |

The actual axial guard torque (`(|T_guard_pinion| + |T_guard_wheel|) / (|T_1| + |T_2|)`) is **`0.351%`** (~5.9x smaller than the conservative `|J_guard| * r_a2` upper bound `2.077%`), confirming that `wall_map_guard` contributes `0.185 W` (`0.313%`) to total churning power.

---

## 5. `OP-11` `monaghan_central` Spacing Convergence (`1.5 -> 1.0 mm`) vs `R26/A128` & Liu Fig. 7

Reference (Liu et al. 2018 Fig. 7, `OP-11`, `n_1 = 4101 rpm`, `v_t = 15.7 m/s`): **Measured `98.9 ± 21.5 W`** (`±1 SD = [77.4, 120.4] W`, `±2 SD = [55.9, 141.9] W`), **FVM CFD `102.2 W`**, **CFD pinion share `f_1 = 13.3%`**.

| Spacing / Viscosity | Source | Fluid Particles | Steady `T_1` (N·m) | Steady `T_2` (N·m) | `P_pinion` (W) | `P_wheel` (W) | `P_total` (W) | `f_1` | Fig. 7 `z` | Band | Peak VRAM | `GPU-h/s` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| `1.5 mm` Morris (context) | `M1-122` (`44d976c`) | `216,300` | `-0.0596` | `+0.1512` | `25.60` | `43.29` | `68.89` | `37.2%` | `-1.40` | `within_2sd` | `356 MiB` | `1.067` |
| `1.5 mm` `monaghan_central` | `R26/A128` (`f46f619`) | `216,300` | `-0.0550` | `+0.1168` | `23.60` | `33.44` | `57.04` | `41.4%` | `-1.95` | `within_2sd` | `580 MiB` | `1.075` |
| **`1.0 mm` `monaghan_central`** | **`R26/A129` (this run)** | **`747,735`** | **`-0.0558`** | **`+0.1226`** | **`23.98`** | **`35.09`** | **`59.07`** | **`40.6%`** | **`-1.85`** | **`within_2sd`** | **`1,700 MiB`** | **`5.551`** |
| Reference | Liu et al. 2018 (Exp / CFD) | — | — | — | `13.6` (CFD) | `88.6` (CFD) | `98.9 ± 21.5` / `102.2` | `13.3%` | `0.00` | — | — | — |

- Refining `monaghan_central` from `1.5 mm` to `1.0 mm` changed `P_total` by **`+3.56%`** (`57.04 -> 59.07 W`), `P_pinion` by **`+1.61%`** (`23.60 -> 23.98 W`), `P_wheel` by **`+4.94%`** (`33.44 -> 35.09 W`), and `f_1` by **`-0.78 pp`** (`41.38% -> 40.60%`).
- **Pending reconciliation (`R26/A127`):** The paired `1.0 mm` `monaghan_central` vs Morris `ΔP_total` comparison will be finalized at reconciliation once `R26/A127` (`op11_1mm` Morris baseline) merges to `main`.

---

## 6. 2D Spatial Oil-Distribution Slices (6-Panel XY / XZ)

- `op11_1mm_monaghan_central` (`OP-11`, `1.0 mm`, `monaghan_central`, `t = 0.10, 0.30, 0.50 s`): [op11_1mm_monaghan_central_slices.png](op11_1mm_monaghan_central_slices.png)

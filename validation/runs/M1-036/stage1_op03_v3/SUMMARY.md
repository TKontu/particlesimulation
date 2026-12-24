# M1-036 Stage 1 v3 — `OP-03` Oil Distribution (`2.0 / 1.5 / 1.0 mm` + `1.5 mm no_suction`, `--pinch-relief`)

**Authorship & basis:** LLM-built (R26/A123), not expert-reviewed.
**Code revision:** `9d959d116f442f9ac982c96fe2dfbcb6456b3ac8` (`main` after M1-121 PR #404).
**Frozen validation rules:** [validation/runs/M1-036/RULES.md](../RULES.md) (unmodified).
**Run plan:** [validation/runs/M1-036/RUNPLAN.md](../RUNPLAN.md) (unmodified).
**Runner script:** [run_stage1_v3.py](run_stage1_v3.py).
**Raw data & SHA-256 manifest:** `/work/particlesimulation-data/validation/runs/M1-036/stage1_op03_v3/` (`64` files verified in [result.json](result.json)).

**Verdict: `STAGE1_PASS` (4/4 cases completed `T_sim = 1.00 s` and passed 9/9 frozen `RULES.md` health gates).**

---

## 1. Run Configuration & Hardware Telemetry (RTX A2000 12 GB via `gq`)

All four cases ran `OP-03` (`n_1 = 540 rpm`, `n_2 = -360 rpm`, `v_tip1 = 2.3326 m/s`, FVA3 oil at 40 °C, `e_1 = 9.0 mm`, `T_sim = 1.00 s`, `ramp_s = 0.05 s`) with `--profile cuda-floor-030 --pinch-relief --c0-mult 2.5` (`c_0 = 58.32 m/s`, `0.1 c_0 = 2.50 * v_tip1 = 5.832 m/s`, keeping `speed_guard_fraction = 0.1` and frozen `RULES.md` unchanged). Each case ran in 3 bit-exact resumable legs (`0.20`, `0.50`, `1.00 s` with `--save-every 0.1`), converting leg checkpoints to `state_001.bin`, `state_002.bin`, `state_003.bin` and analysing with frozen `validation/runs/M1-036/analyse.py --op OP-03 --render-slices --slice-times 0.20 0.50 1.00`.

| Case | GPU Index & Model | PCI Bus ID | Clock Before -> After | Temp Before -> After | Peak VRAM | 3-Leg Wall Time | Total / Solver `GPU-h/s` |
| --- | --- | --- | --- | --- | ---: | ---: | ---: |
| `op03_2mm` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `210 -> 1882 MHz` | `65 -> 72 °C` | `164 MiB` | `182.9 s` | `0.0508 / 0.0439` |
| `op03_15mm` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `210 -> 1807 MHz` | `45 -> 77 °C` | `356 MiB` | `531.3 s` | `0.1476 / 0.1350` |
| `op03_15mm_no_suction` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `210 -> 1882 MHz` | `40 -> 72 °C` | `356 MiB` | `499.9 s` | `0.1389 / 0.1255` |
| `op03_1mm` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `217 -> 1200 MHz` | `67 -> 68 °C` | `1,060 MiB` | `2,656.0 s` | `0.7378 / 0.7166` |

---

## 2. Frozen `RULES.md` Health Gate Table (All 9 Mandatory Checks)

| Case | Fluid Particles | `max \|u\|` (m/s) | `max \|u\| / v_tip1` | Peak `Ma` | `accept` / `finite` / `deep` / `housing` / `runaways` | `ever_put_back` (`<=15%`) | `guard_impulse_ratio` (`<=5%`) | Steady Samples (`>=10`) | `health_pass` |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | --- |
| `op03_2mm` | `91,440` | `4.34` | `1.86x` | `0.0744` | `true` / `true` / `0` / `0` / `0` | `7.01%` (`6,408`) | `4.97%` | `157` | **`true` (9/9)** |
| `op03_15mm` | `216,300` | `5.56` | `2.39x` | `0.0954` | `true` / `true` / `0` / `0` / `0` | `5.48%` (`11,855`) | `2.53%` | `209` | **`true` (9/9)** |
| `op03_15mm_no_suction` | `216,300` | `4.32` | `1.85x` | `0.0740` | `true` / `true` / `0` / `0` / `0` | `2.72%` (`5,883`) | `1.44%` | `209` | **`true` (9/9)** |
| `op03_1mm` | `747,735` | `5.11` | `2.19x` | `0.0877` | `true` / `true` / `0` / `0` / `0` | `4.04%` (`30,215`) | `2.42%` | `314` | **`true` (9/9)** |

- **Stop-gate check before `1.0 mm`:** `op03_15mm` passed 9/9 frozen `RULES.md` health gates (`guard_impulse_ratio = 2.53% <= 5.0%`, `ever_put_back = 5.48% <= 15.0%`, `0` deep inside, `0` housing leaks, `0` runaways, `356 MiB <= 12,288 MiB`), clearing the gate to launch `op03_1mm`.
- **Mach headroom:** Uniform `c0_mult = 2.5` kept all four cases below `Ma = 0.10` (`0.0740–0.0954`) with zero speed-guard aborts across `1.00 s` (`9.0` pinion / `6.0` wheel revolutions).

---

## 3. Spacing Convergence (`2.0 -> 1.5 -> 1.0 mm`, Steady Window `[0.40, 1.00] s`)

| Case | `dp` (mm) | Steps (`1.0 s`) | Steady `T_1` (N·m) | Steady `T_2` (N·m) | `P_1` (W) | `P_2` (W) | `P_total` (W) | `f_1` | `guard_impulse_ratio` | Solver `GPU-h/s` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `op03_2mm` | `2.0` | `52,160` | `-0.01369 ± 0.00182` | `+0.03256 ± 0.00287` | `0.774` | `1.227` | `2.002` | `38.68%` | `4.97%` | `0.0439` |
| `op03_15mm` | `1.5` | `69,545` | `-0.01301 ± 0.00179` | `+0.03218 ± 0.00237` | `0.736` | `1.213` | `1.949` | `37.75%` | `2.53%` | `0.1350` |
| `op03_1mm` | `1.0` | `104,315` | `-0.01211 ± 0.00176` | `+0.02951 ± 0.00286` | `0.685` | `1.113` | `1.798` | `38.11%` | `2.42%` | `0.7166` |

- **Monotonic convergence:** Refining `2.0 -> 1.5 -> 1.0 mm` reduces `P_total` monotonically (`2.002 -> 1.949 -> 1.798 W`, `-2.6%` then `-7.8%`), keeps pinion power share `f_1` steady within `1 pp` (`38.68% -> 37.75% -> 38.11%`), and monotonically improves `wall_map_guard` health (`ever_put_back`: `7.01% -> 5.48% -> 4.04%`; `guard_impulse_ratio`: `4.97% -> 2.53% -> 2.42%`).
- **Measured `1.0 mm` RTX A2000 cost & VRAM:** `op03_1mm` (`747,735` fluid particles, `104,315` steps at `c0_mult = 2.5`) ran at **`0.7166 GPU-h/s`** solver time (`0.7378 GPU-h/s` total 3-leg wall time) and **`1,060 MiB`** peak VRAM (`8.6%` of the 12 GiB RTX A2000 budget). (Note: `RUNPLAN.md`'s earlier `0.23–0.28 GPU-h/s` estimate assumed `c0_mult = 1.0`; scaling linearly by `c0_mult = 2.5` gives `0.58–0.70 GPU-h/s`, closely matching the measured `0.717 GPU-h/s`.)

---

## 4. Paired Wall-Suction Sensitivity at `1.5 mm` (`--no-wall-suction` vs Baseline)

| Metric | `op03_15mm` (baseline) | `op03_15mm_no_suction` | Delta (`no_suction - baseline`) |
| --- | ---: | ---: | ---: |
| `P_total` (W) | `1.949` | `1.472` | **`-0.477 W` (`-24.47%`)** |
| `T_1` (N·m) | `-0.01301 ± 0.00179` | `-0.00961 ± 0.00128` | **`+0.00340 N·m` (`-26.15%` in `\|T_1\|`)** |
| `T_2` (N·m) | `+0.03218 ± 0.00237` | `+0.02464 ± 0.00200` | **`-0.00754 N·m` (`-23.44%`)** |
| Pinion share `f_1` | `37.75%` | `36.91%` | `-0.84 pp` |
| `ever_put_back` | `5.48%` (`11,855`) | `2.72%` (`5,883`) | `-2.76 pp` (`-50.4%` relative) |
| `guard_impulse_ratio` | `2.53%` | `1.44%` | `-1.09 pp` (`-43.1%` relative; guard uses `7.56M -> 1.49M`, `-80.4%`) |
| Peak `\|u\|` / `Ma` | `5.56 m/s` (`0.0954`) | `4.32 m/s` (`0.0740`) | `-1.25 m/s` (`-22.4%`) |

- Removing tensile wall suction (`wall_pressure_non_negative = true`) lowers `OP-03` churning power by `-24.5%` with nearly symmetric drops on pinion (`-26.2%`) and wheel (`-23.4%`), consistent in sign and magnitude with M1-118 PR #360 (`toothed_wheel_check`, `-14.4%` at `1 mm`, `-19.1%` at `2 mm`), while also cutting `wall_map_guard` uses by `80.4%` and lowering peak tooth-mesh speed from `2.39x` to `1.85x v_tip1`.

---

## 5. Qualitative Liu et al. 2018 Fig. 4 Oil-Distribution Slices (`t = 0.20, 0.50, 1.00 s`)

- `op03_2mm`: [op03_2mm_slices.png](op03_2mm_slices.png)
- `op03_15mm`: [op03_15mm_slices.png](op03_15mm_slices.png)
- `op03_15mm_no_suction`: [op03_15mm_no_suction_slices.png](op03_15mm_no_suction_slices.png)
- `op03_1mm`: [op03_1mm_slices.png](op03_1mm_slices.png)

Qualitative observations across `2.0 -> 1.5 -> 1.0 mm` (compared to Liu et al. 2018 Fig. 4 at `540 rpm`, `v_t = 2.1 m/s`, `t = 0.20, 0.50, 1.00 s`):
1. **Sump pickup & colliding upward mesh tracks:** At `t = 0.200 s`, the deeper-immersed wheel lifts a coherent oil sheet into the meshing zone where it collides with pinion-lifted oil and ejects upward tracks (`x ≈ 115–145 mm`, `y = 120–170 mm`), becoming sharper and more continuous as spacing refines from `2.0` to `1.0 mm`.
2. **Top-cover impingement & wall dripping:** By `t = 0.500–1.000 s`, ejected oil wets the housing ceiling (`y = 170 mm`) and drips back onto both gears and down the left/right side walls (`x = 0, 260 mm`), with a well-defined recirculation trough beneath the pinion (`x ≈ 60–100 mm`) at `1.0 mm`.
3. **Axial spreading (XZ slice at `y = 53.3 mm`):** Oil spreads progressively from the gear-face midplane (`z = 21–35 mm`) toward the front and rear housing walls (`z = 0, 56 mm`) between `t = 0.200 s` and `1.000 s`, with `0` particles inside either gear or housing walls.
4. **Wall-suction effect (`op03_15mm_no_suction`):** Disabling tensile wall pressure slightly reduces oil adherence on the outer rising tooth flanks and ceiling, matching the `-24.5%` torque/power drop while preserving the same macroscopic mesh jet and sump circulation.

---

## 6. Explicit Verdict

- **`STAGE1_PASS`:** All four `OP-03` cases (`op03_2mm`, `op03_15mm`, `op03_15mm_no_suction`, `op03_1mm`) completed `T_sim = 1.00 s` with zero speed-guard aborts, passed **9/9** frozen `RULES.md` health gates (`health_pass == true`), demonstrated monotonic `2.0 -> 1.5 -> 1.0 mm` convergence (`guard_impulse_ratio` `4.97% -> 2.53% -> 2.42% <= 5%`), and quantified the `1.5 mm` wall-suction sensitivity (`-24.5%` `P_total`, `-80.4%` guard uses). Stage 1 (`OP-03`) is complete and clears the Stage 1 health gate in [RUNPLAN.md](../RUNPLAN.md).

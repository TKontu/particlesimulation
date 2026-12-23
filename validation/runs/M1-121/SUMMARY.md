# M1-121 — Opt-in `wcsph.wall_map_pinch_relief` & `2.0 mm` Full-Duration FZG C-PT Proof

**Authorship & basis:** LLM-built (R26/A122), not expert-reviewed.
**Code revision:** `62b5d1d714c3b2793a29406fb11a8f57ff9dc0c4` (implementation commit on `task/m1-121-wall-map-pinch-relief`).
**Frozen validation rules:** [validation/runs/M1-036/RULES.md](../M1-036/RULES.md) (unmodified).
**Raw data & SHA-256 manifest:** `/work/particlesimulation-data/validation/runs/M1-121/` (`155` files verified in [result.json](result.json)).

---

## 1. Hardware & Device Telemetry (RTX A2000 12 GB via `gq`)

| Case | GPU Index & Model | PCI Bus ID | Clock Before -> After | Temp Before -> After | Peak VRAM |
| --- | --- | --- | --- | --- | ---: |
| `op03_2mm` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `210 -> 1882 MHz` | `44 -> 71 °C` | `164 MiB` |
| `op10_2mm` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `1897 -> 1882 MHz` | `68 -> 72 °C` | `164 MiB` |
| `op11_2mm` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `210 -> 1807 MHz` | `49 -> 78 °C` | `164 MiB` |
| `op11_2mm_c0_30` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `405 -> 1800 MHz` | `75 -> 80 °C` | `164 MiB` |

---

## 2. RED -> GREEN, `ptxas` Spill, & Regression Gates

- **RED (pre-fix, `wall_map_pinch_relief = false`):** `gpu_wall_map_pinch::sub_dp_dual_gear_pinch_bounded_and_c0_invariant` on RTX A2000 aborted at step `425` (`t = 2.38 ms`, half-speed ramp) with `max |u| = 20.76 m/s > 0.1 c0 = 20.0 m/s` (particle `46503`).
- **GREEN (`wall_map_pinch_relief = true`, `gpu_wall_map_pinch` 2/2 PASS):**
  - `c0 = 355 m/s`: `pass = true`, `max |u| = 30.04 m/s` (`1.70x v_tip`, `Ma = 0.0846`), `ever = 774`, `deep = 0`, `max |T| = (1.385, 3.382) N·m`.
  - `c0 = 532 m/s`: `pass = true`, `max |u| = 29.69 m/s` (`1.68x v_tip`, `Ma = 0.0558`), `ever = 767`, `deep = 0`, `max |T| = (1.451, 3.464) N·m`.
  - `c0 = 710 m/s`: `pass = true`, `max |u| = 34.02 m/s` (`1.92x v_tip`, `Ma = 0.0479 < 0.05`), `ever = 750`, `deep = 0`, `max |T| = (1.622, 3.641) N·m`.
  - **`c0`-invariance:** `max_u(710) / max_u(355) = 1.132` (vs `2.00` for linear scaling).
  - **`wall_map_fast_f32` vs FP64 reference parity:** `max |u| = 19.840` vs `19.788 m/s` (`0.26%`), `guard_uses = 13,862` vs `13,745` (`0.85%`).
- **`ptxas` (`sm_86`) register/spill audit (`kernels/wall_map_fast.cu`):** **`0 B` stack frame, `0 B` spill stores, `0 B` spill loads** across all 15 entry points (`ps_wall_map_rates_multi_f32_000`: 56 regs; `ps_wall_map_drho_multi_f32_clamp`: 64 regs; `ps_wall_map_sums_multi_f32`: 39 regs; `ps_wall_map_guard_multi_f32`: 30 regs).
- **Existing GPU suites (42/42 PASS):** `gpu_wall_map_start_angle` (4/4), `gpu_wall_map_fast` (7/7), `gpu_wall_map` (12/12), `gpu_wall_map_half` (8/8), `gpu_listless_slim` (6/6), `gpu_elementwise_fusions` (5/5).
- **`small_set/run.py quick` (`wall_map_pinch_relief = false` default):** **0 regressions, 0 ULP change** vs last accepted (`rest_4mm` `69.26 Pa`, `ring_2mm` `0.9075`, `splash_4mm` `93.19 Pa / 0.1447 N·m / 0.005% / 0.0843%`, `mixed_2mm` `1` runaway / `0.11936 N·m`).
- **CPU workspace & licence gates:** `cargo test --workspace` (169 unit + all integration tests, including `wall_map::tests::pinch_relief_floored_wall_cavitation_and_helpers`), `cargo deny --locked check licenses`, `validation/data/fzg_cpt/test_data.py`, and `validation/runs/M1-036/test_analyse.py` (6/6) all passed.

---

## 3. Live `2.0 mm` Full-Duration FZG C-PT Proof (`--profile cuda-floor-030 --pinch-relief`)

### Headroom Calibration (`c0_mult = 1.5` vs `2.0`)
With `wall_map_pinch_relief = true`, the `c0`-linear pinch blowup and multi-`N·m` hydraulic-lock spikes (`+5.24 / +12.91 N·m` pre-fix) are eliminated. Across all three operating points (`OP-03`, `OP-10`, `OP-11`), the physical tooth-mesh ejection peak speed is **`1.53–1.98 * v_tip1`**, which slightly exceeds `0.1 * c0 = 1.50 * v_tip1` at `c0_mult = 1.5` (`OP-03` hit `3.56 m/s = 1.53 * v_tip1` at `t = 0.073 s`; `OP-10` hit `18.02 m/s = 1.53 * v_tip1` at `t = 0.051 s`; `OP-11` hit `27.94 m/s = 1.58 * v_tip1` at `t = 0.045 s`). Raising `c0_mult` to **`2.0`** (`0.1 * c0 = 2.0 * v_tip1`) allowed **100% full-duration completion** on all four proof cases (`op03_2mm` `1.0 s`, `op10_2mm` `0.5 s`, `op11_2mm` `0.5 s`, `op11_2mm_c0_30` `0.5 s`) with `0` speed-guard aborts.

### Frozen `RULES.md` Health & Performance Table

| Case | `T_sim` (s) | `c0_mult` | `max |u|` (m/s) | `max |u| / v_tip1` | Peak `Ma` | `accept` / `deep` / `housing` / `runaways` | `ever_put_back` (`<=15%`) | `guard_impulse_ratio` (`<=5%`) | `health_pass` | `GPU-h/s` |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- | ---: |
| `op03_2mm` | `1.00` | `2.0` | `4.20` | `1.80x` | `0.0899` | `true` / `0` / `0` / `0` | `6.98%` (`6,381`) | **`4.40%`** | **`true`** | `0.035` |
| `op10_2mm` | `0.50` | `2.0` | `23.35` | `1.98x` | `0.0989` | `true` / `0` / `0` / `0` | `5.41%` (`4,947`) | `14.25%` | `false` (guard impulse) | `0.173` |
| `op11_2mm` | `0.50` | `2.0` | `33.09` | `1.87x` | `0.0934` | `true` / `0` / `0` / `0` | `3.96%` (`3,624`) | `17.32%` | `false` (guard impulse) | `0.265` |
| `op11_2mm_c0_30` | `0.50` | `3.0` | `34.67` | `1.96x` | `0.0652` | `true` / `0` / `0` / `0` | `3.24%` (`2,967`) | `18.21%` | `false` (guard impulse) | `0.400` |

### Preliminary `2.0 mm` Churning Powers & `c0`-Invariance (`OP-11`: `2.0x` vs `3.0x`)

| Case | Steady `T_1` (N·m) | Steady `T_2` (N·m) | `P_1` (W) | `P_2` (W) | `P_total` (W) | `f_1` | Liu Fig. 7 (W) | `z`-score / Band |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `op03_2mm` | `-0.0138 ± 0.0017` | `+0.0323 ± 0.0023` | `0.78` | `1.22` | `2.00` | `39.2%` | qualitative | `qualitative_only` |
| `op10_2mm` | `-0.0598 ± 0.0226` | `+0.1258 ± 0.0408` | `17.12` | `24.01` | `41.13` | `41.6%` | `23.9 ± 14.0` | `+1.23` (`within_2sd`) |
| `op11_2mm` (`2.0x`) | `-0.0663 ± 0.0464` | `+0.1106 ± 0.0633` | `28.46` | `31.68` | `60.13` | `47.3%` | `98.9 ± 21.5` | `-1.80` (`within_2sd`) |
| `op11_2mm_c0_30` (`3.0x`) | `-0.0601 ± 0.0400` | `+0.1036 ± 0.0594` | `25.80` | `29.67` | `55.47` | `46.5%` | `98.9 ± 21.5` | `-2.02` (`outside_2sd`) |

- **`c0`-invariance (`op11_2mm` `c0_mult = 2.0` vs `3.0`, `+50% c0`, `+125% c0^2`):** `max |u|` shifted by **`+4.8%`** (`33.09 -> 34.67 m/s`, `Ma` dropped `0.0934 -> 0.0652`) and steady `P_total` shifted by **`-7.7%`** (`60.13 -> 55.47 W`), confirming the `c0`-linear pinch instability is resolved.

### 2D Spatial Oil-Distribution Slices (6-Panel XY/XZ)
- `OP-03` (`1.0 s`, Liu Fig. 4 times `0.10, 0.20, 0.50 s`): [op03_2mm_slices.png](op03_2mm_slices.png)
- `OP-10` (`0.5 s`, `0.10, 0.30, 0.50 s`): [op10_2mm_slices.png](op10_2mm_slices.png)
- `OP-11` (`0.5 s`, `0.10, 0.30, 0.50 s`): [op11_2mm_slices.png](op11_2mm_slices.png)

---

## 4. Explicit `GO` / `NO-GO` Verdict for `M1-036` `1.5/1.0 mm` Runs

- **`M1-036` Stage 1 (`OP-03` `1.5/1.0 mm` at `c0_mult = 2.0`, `--pinch-relief`): `GO`.** `op03_2mm` passed **9/9** frozen `RULES.md` health gates (`health_pass == true`, `guard_impulse_ratio = 4.40% <= 5%`, `0.035 GPU-h/s`, smooth churning torques, clean Liu Fig. 4 oil tracks).
- **`M1-036` Stage 2 (`OP-10`/`OP-11` `1.5/1.0 mm` at `c0_mult = 2.0`, `--pinch-relief`): `CONDITIONAL GO` (residual `guard_impulse_ratio` at `2.0 mm`).** Both `op10_2mm` and `op11_2mm` completed `100%` of `T_sim = 0.50 s` with `0` speed-guard aborts, `0` deep inside, `0` inside housing, `0` runaways, `3.2–5.4%` ever put back (`<= 15%`), `within_2sd` preliminary churning power, and verified `c0`-invariance. However, `guard_impulse_ratio` at `2.0 mm` was `14.25%` (`OP-10`) and `17.32%` (`OP-11`) vs the frozen `5.0%` limit (driven by `3.0–4.9M` repeated tooth-flank guard touches because `w_pinch = 1` zeros mirrored `b_p` and relaxes `p -> 0`, leaving particles resting at `d = 1e-5 dp` on advancing tooth flanks, which also inflates `f_1` to `42–47%`). Before committing full Stage 2/3 GPU hours, run a single `1.5 mm` `OP-11` check (or add a small non-locking residual normal separation in a follow-up) to confirm `guard_impulse_ratio <= 5%` at finer spacing.

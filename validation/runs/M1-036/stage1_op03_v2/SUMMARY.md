# M1-036 Stage 1 v2 (`OP-03`, `--c0-mult` Calibration) — Health-Gate Verdict & Pinch-Zone Diagnosis

> [!CAUTION]
> **STAGE 1 VERDICT: `STAGE1_FAIL` — Stage 2b `1.0 mm` churning runs remain GATED / BLOCKED.**
>
> Raising `c0_mult` across `2.5 -> 3.5 -> 4.5` on `op03_2mm` (`--profile cuda-floor-030`, `ramp_s = 0.05 s`) did **not** clear the strict `0.1 c0` WCSPH speed guard: peak particle speed in the gear-mesh pinch zone scales **proportionally to `c0`** (`Ma = |u|/c0 ≈ 0.11–0.14` at `t ≈ 0.042–0.046 s` for all three `c0_mult` values). Per the assignment gate, calibration stopped at `c0_mult = 4.5`, pre-abort 2D slices and particle diagnostics were captured, and `1.5 mm` / `1.0 mm` runs were **not** launched.

- **Authorship:** LLM-built (R26/A120), not expert-reviewed.
- **Code revision:** `8fe678d1377f946fc6e4ee700c1edee866a55fb9` (includes M1-120 `PR #398` `exact_wall_map` `start_angle_rad` fix) + backwards-compatible `--c0-mult` in `validation/data/fzg_cpt/build_case.py`.
- **Devices (via `gq run -c gpu.a2000`):**
  - GPU 4 (`NVIDIA RTX A2000 12GB`, PCI `00000000:09:0D.0`, `210 -> 1852 MHz`, `46 -> 56 °C`, lease `cc1dd5e3b0`).
  - GPU 2 (`NVIDIA RTX A2000 12GB`, PCI `00000000:06:1B.0`, `210 -> 1912 MHz`, `48 -> 59 °C`, leases `43a1a3a414`, `744faf2090`, `259166b35a`, `c7ce1a8e71`).
- **Machine-readable record:** [result.json](result.json) | **Runner:** [run_stage1.py](run_stage1.py).
- **Raw outputs (outside git):** `/work/particlesimulation-data/validation/runs/M1-036/stage1_op03_v2/`.

---

## 1. `c0_mult` Calibration Results on `op03_2mm` (`2.0 mm`, `v_tip1 = 2.333 m/s`)

| Trial | `c0_mult` | `c0` (m/s) | `0.1 c0` limit (m/s) | `dt` (µs) | First exceeding step / `t` (s) | Check step | Peak `max \|u\|` (m/s) | `\|u\| / v_tip1` | `Ma = \|u\| / c0` | Particle ID | Status |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `op03_2mm` | `2.5` | `58.32` | `5.832` | `19.17` | `2197` (`0.04212 s`) | `2200` | `6.276` | `2.69x` | `0.1076` | `48530` | `aborted_speed_guard` |
| `op03_2mm_c0_35` | `3.5` | `81.65` | `8.165` | `13.69` | `3160` (`0.04326 s`) | `3200` | `11.084` | `4.75x` | `0.1358` | `45630` | `aborted_speed_guard` |
| `op03_2mm_c0_45` | `4.5` | `104.97` | `10.497` | `10.65` | `4348` (`0.04631 s`) | `4350` | `12.146` | `5.21x` | `0.1157` | `48594` | `aborted_speed_guard` |

- `1.5 mm` (`op03_15mm`, `op03_15mm_no_suction`) and `1.0 mm` (`op03_1mm`, `op03_1mm_no_suction`): **skipped** per stop-on-`4.5`-abort gate.
- `c0_mult = 2.0` sensitivity check: **skipped** (`c0_mult = 2.5` aborted).

---

## 2. Pre-Abort Diagnostics & Root-Cause Mechanism

Two clean pre-abort diagnostic runs were captured just prior to speed-guard abort:

| Diagnostic run | `c0_mult` | End `t` (s) / steps | `acceptance.pass` / deep inside | Peak VRAM (MiB) | `max \|u\|` (m/s) | `wall_map_guard` ever put back | `wall_map_guard` uses (`housing` / `pinion` / `wheel`) | Most uses (1 particle) |
| --- | ---: | --- | --- | ---: | ---: | ---: | --- | ---: |
| `diag_c0_25_pre2197` | `2.5` | `0.0415` (`2165`) | `true` (`0` deep) | `164.0` | `5.492` (`2.35x v_tip1`) | `44` (`0.048%`) | `0 / 2,291 / 2,076` | `455` |
| `diag_c0_45_pre4348` | `4.5` | `0.0455` (`4273`) | `true` (`0` deep) | `164.0` | `8.361` (`3.58x v_tip1`) | `42` (`0.046%`) | `0 / 3,634 / 1,819` | `655` |

**Key findings from particle positions & velocities:**
1. **Gear alignment is clean (M1-120 fix confirmed):** `acceptance.pass == true`, `0` fluid particles deeper than `1 dp` inside bodies, `0` housing wall breaches, and only `42–44` particles (`< 0.05%` of `91,440`) ever touched `wall_map_guard` (symmetric between pinion and wheel).
2. **All fastest particles sit directly inside the tooth-mesh pinch zone:** Pinion centre `(84.25, 85.5, 28) mm`, wheel centre `(175.75, 85.5, 28) mm`, pitch point `x = 120.85 mm, y = 85.5 mm`, face width `z ∈ [18, 38] mm`. At `t = 0.0415 s` (`c0_mult = 2.5`), the top-3 particles are:
   - `id=45630`: `pos = (124.73, 80.33, 22.27) mm`, `u = (-0.42, +3.25, -3.26) m/s`, `|u| = 4.622 m/s` (`1.98x v_tip1`).
   - `id=48610`: `pos = (124.97, 79.80, 31.06) mm`, `u = (+0.03, +2.06, +3.75) m/s`, `|u| = 4.275 m/s` (`1.83x v_tip1`).
   - `id=48611`: `pos = (126.35, 78.69, 34.79) mm`, `u = (+0.19, +1.91, +3.07) m/s`, `|u| = 3.617 m/s` (`1.55x v_tip1`).
   Notice the symmetric axial outflow (`vz = -3.26 m/s` at `z = 22.3 mm < 28 mm` vs `vz = +3.75 m/s` at `z = 31.1 mm > 28 mm`) plus upward `+y` jetting out of the converging tooth space.
3. **Why `c0_mult` cannot cure a sub-`dp` tooth-mesh pinch:** In the FZG C-PT gear pair (`m_n = 4.5 mm`, `a = 91.5 mm`), the tooth-tip-to-root clearance (`~1.125 mm`) and flank backlash are **smaller than `dp = 2.0 mm` (and far smaller than `2h = 6.0 mm`)**. When a few trapped oil particles are squeezed between converging pinion and wheel `WallMap` flanks (`most_uses_of_one_particle = 455–655`), Tait/linear WCSPH pressure `p ~ ρ c0² (Δρ/ρ)` grows as `c0²`, driving an acoustic ejection velocity `|u| = O(c0)` (`Ma ≈ 0.11–0.14 > 0.1` regardless of `c0_mult`).

---

## 3. Pre-Abort 2D XY/XZ Particle Slices (`op03_2mm_c0_45_pre4348`, `t = 0.020, 0.035, 0.0455 s`)

In the 6-panel figure below, oil aligns cleanly with both meshing involute gears (`0` particles inside teeth), is lifted into the lower meshing zone by `t = 0.035 s`, and forms the bright axial (`±z` in XZ) and upward (`+y` in XY) squeeze plume at `t = 0.0455 s` just before step `4348` aborts.

![OP-03 2.0 mm pre-abort 2D XY/XZ slices at c0_mult=4.5](op03_2mm_c0_45_pre4348_slices.png)

---

## 4. Recommended Follow-Up (Outside A120 Scope)

1. **Solver / pinch-handling diagnosis (needs architecture/solver decision):** Because `max |u|` scales with `c0` in the sub-`dp` tooth-mesh pinch (only `~42` particles affected, `< 0.05%` of fluid), raising `c0_mult` further only adds cost (`∝ c0_mult`) without keeping `Ma <= 0.1`. Candidates to evaluate in a dedicated solver item:
   - Check whether finer spacing (`dp = 1.0 mm`, where `dp < c_root = 1.125 mm`) still triggers the pinch or still has flank-contact pinch.
   - Evaluate targeted pinch/over-compression handling (e.g., `wall_map_inward_damping`, local pressure/velocity clamping or `c0`-independent viscous/damping treatment in sub-`dp` dual-body pinches, or a small meshing-clearance offset) vs Liu et al. 2018 SPH gear-mesh practice.

---

## 5. Raw Output SHA-256 Manifest

All raw files live outside git under `/work/particlesimulation-data/validation/runs/M1-036/stage1_op03_v2/`:

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `cases/op03_2mm.json` | 3,128 | `1bef609dd58920d2d95220c73c4f33f3e5c8b750451140c8befd3948be68a99b` |
| `cases/op03_2mm_c0_35.json` | 3,128 | `8dd2082ffa143dea8c8a41d1ffdb85e031427b8ce85f23e38bd3cbeb9698e580` |
| `cases/op03_2mm_c0_45.json` | 3,129 | `fd964c3c5056c4c0cd2b51f70863d0e4a645db9467e80e348d122daf00bf3585` |
| `diag/op03_2mm_c0_25_pre2197/record.json` | 34,153 | `da501e73c5b99051c420573184301f6ff32b460ea5e6b1bc2940384afca5046e` |
| `diag/op03_2mm_c0_25_pre2197/record.state_0000002164.bin` | 6,223,726 | `520250a6faaf3213a1a67eedc59d0cbe5562ed2066c6267d529f2c7cd8ca9825` |
| `diag/op03_2mm_c0_25_pre2197/state_000.bin` | 2,560,336 | `dd40f831d3ac8978d56792b8b7529b800f940984075730ff7353b93ba087e017` |
| `diag/op03_2mm_c0_45_pre4348/analysis.json` | 1,782 | `c9b52c59da9aab07b8b20f646b63574748530c98033dd9e02baf812f6230e2fd` |
| `diag/op03_2mm_c0_45_pre4348/leg1.json` | 32,658 | `421aff663d2279b32ce29b264032bfbf6970daa39c855423842089ae1ff72d1f` |
| `diag/op03_2mm_c0_45_pre4348/leg1.state_0000001877.bin` | 6,223,480 | `9aba430e8c3cc1f5a4b76c8d0ac091ceac3cabb2f4915f04025d7a60636884ee` |
| `diag/op03_2mm_c0_45_pre4348/leg2.json` | 42,891 | `a2da01a9955cd45f3a94bc769cfbe54721a174ebc9c4dd87ef8bacb2fc954626` |
| `diag/op03_2mm_c0_45_pre4348/leg2.state_0000003286.bin` | 6,225,672 | `cdca3b53afe64d25b8de618f670f779fe067c53ed13362a0124112789b0ea675` |
| `diag/op03_2mm_c0_45_pre4348/record.json` | 50,200 | `a0df66595167e7b1fb567ce00cb80bcab1357c4f6bb556c155e17e9a754769bc` |
| `diag/op03_2mm_c0_45_pre4348/record.state_0000004272.bin` | 6,227,371 | `bffd46f01cbf93d418c10ae02f6fe964a10d225c31dd7746e8c01e5788fca423` |
| `diag/op03_2mm_c0_45_pre4348/state_000.bin` | 2,560,336 | `1431d2dde75a43959f7d08596906363e44c712a290e6ea00ce4eda1d8d2c678b` |
| `diag/op03_2mm_c0_45_pre4348/state_001.bin` | 2,560,336 | `7f3753b5b06e39f4f965dbd32e7aaa53aeca5af85992831fcb44c4433b212b38` |
| `diag/op03_2mm_c0_45_pre4348/state_002.bin` | 2,560,336 | `e8a8485c855349cd6509ea393205a2d0bf24c3f20a2d3f420f023435462aabe6` |

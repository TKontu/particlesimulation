# M1-098: why particles cross `exact_wall_map` on the rotating disk and jet (diagnostic)

LLM-built (R26/A28 executor), not expert-reviewed. Diagnostic study only; zero changes under `crates/`, `kernels/`, `Cargo.toml`, or `Cargo.lock`. One run per ablation, nothing tuned, no flow compared with a measurement. Rules: [RULES.md](RULES.md), committed before any GPU run (`07f45c1`).

## Answer

**Inward particle shifting into `exact_wall_map` is the dominant crossing driver on both the rotating disk (`85.4 %` of positive inward displacement; `97.9 %` cut in 4 mm disk guard uses when removed) and the stationary flat-plate jet (`99.8 %` of positive inward displacement in `0.11–0.16 s`).** However, once inward shifting is removed, a **second mechanism** — slow inward velocity in zero/negative-pressure films where `riemann_dissipation_limiter` suppresses wall-normal damping by ~100–500x (plus centrifugal wall suction on the disk when `wall_pressure_non_negative` is `false`) — still drives distinct particles across `d = 0` (`112` particles in `A1`, `1166` / `1.005 %` and `2.26x` growth in M1-094).

**Semi-analytic walls (D) are ruled out:** `85.1 %` of all 2 mm disk guard events occur on smooth surfaces (`58.6 %` outer rim, `26.5 %` flat faces) where `d_map - d_exact` is `0.00000–0.00056 dp`; only `14.9 %` occur at sharp rim-face edges.

**Recommendation for M1-099 (Category E — specific pair of C + A):**
1. **(C) Force-preserving wall-normal shifting fix at `exact_wall_map`:** remove the inward shifting bias into the wall without M1-094's one-sided outward ratchet (e.g., symmetric tangential projection — removing both inward and outward wall-normal shift near the wall — and/or removing the `t = 1 + 0.2 (W/w_dp)^4` fluid-vs-wall asymmetry and global-`|v|` speed scaling on moving walls).
2. **(A) Wall-normal inward-velocity damping at `exact_wall_map` only:** set `beta = 1` for `du > 0` in `ps_wall_map_rates` alone, keeping `riemann_dissipation_limiter: true` on all fluid-fluid pairs (stopping zero/negative-pressure film drift on both disk and jet without `A5`'s global fluid overdamping and without `A2`/`A3`'s torque/rim-cover loss).

seen: [summary.json](summary.json), [diagnosis.png](diagnosis.png), [raw_sha256.txt](raw_sha256.txt).

![M1-098 diagnosis: (a) 4 mm splash ablation disk guard uses, (b) 2 mm disk replay spatial region and pressure regime, (c) step-to-step inward crossing budget on 2 mm disk and flat-plate jet, and (d) 2 mm disk crossing state p_0 vs v_n showing both the shifting-dominated outward-velocity cloud and the linear negative-pressure suction branch](diagnosis.png)

## 1. Spatial and state diagnosis of 2 mm disk crossings (5 ms replay from M1-097 at 0.25 s)

Replayed `735` steps (`5.01 ms`, `0.25002–0.25503 s`) from M1-097's saved `full.state_0000036670.bin` (`226 048` disk guard uses logged — exact match with `guard_totals` delta; `591` distinct disk particles; `46 771` detailed events with `rates_preview` + `shift_preview` over the first `150` steps).

### Where crossings occur on the rotating disk

| region | events (5 ms) | share | distinct particles | `p < 0` | `p < -500 Pa` | median `p_0` | median `d_map - d_exact` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **(b) outer cylindrical rim (`rim`)** | `132 514` | **`58.6 %`** | `313` | `96.1 %` | `61.2 %` | `-561 Pa` | `+0.00056 dp` |
| **(a) flat side faces (`face`)** | `59 840` | **`26.5 %`** | `160` | `73.8 %` | `50.3 %` | `-516 Pa` | `0.00000 dp` |
| **(c) sharp rim-face edges (`edge`)** | `33 694` | `14.9 %` | `158` | `92.2 %` | `85.3 %` | `-2875 Pa` | `0.00000 dp` (p90 `0.040 dp`) |
| **(d) hub / shaft or other (`hub_other`)** | `0` | `0.0 %` | `0` | — | — | — | — |
| **all disk events** | **`226 048`** | **`100.0 %`** | **`591`** | **`89.6 %`** | **`61.9 %`** | **`-606 Pa`** | `+0.00037 dp` |

- **Azimuth:** `86.3 %` of crossings occur out of the bath in the carried film (`top 31.1 %`, `falling 27.9 %`, `rising 27.2 %`) and only `13.7 %` in the dipped bottom.
- **Pressure buckets (all `226 048` events):** `p < -500 Pa`: **`61.9 %`**; `-500 <= p < 0 Pa`: **`27.7 %`** (total `p < 0`: **`89.6 %`**); `|p| < 500 Pa`: **`36.5 %`**; `p > 500 Pa`: **`1.5 %`**.
- **Consistent with stored M1-097 2 mm states (`state_020..060.bin`, `0.10–0.30 s`):** across all 41 full-speed states, `9 172` particle-states sit at `d_exact < 0` (`78.9 %` rim, `21.1 %` edge, `0.0 %` face; `88.8 %` at `p < 0`, median `-559 Pa`), because the curved rim's `+0.00056 dp` trilinear map bias leaves guard-projected rim particles slightly inside `d_exact = 0`.

### Step-to-step inward displacement budget (first 150 steps, `46 771` disk events)

| term (along inward normal `n_in`) | positive inward share (all) | rim | face | edge | dominant term | would cross alone | `> 0` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **particle shifting (`ds_in`)** | **`85.4 %`** | **`93.5 %`** | **`90.0 %`** | **`55.7 %`** | **`85.0 %`** | **`91.7 %`** | **`95.7 %`** |
| **disk rotation / map grid (`drot_in`)** | `11.7 %` | `5.6 %` | `0.0 %` | `38.0 %` | `4.4 %` | `31.1 %` | `48.6 %` |
| **velocity integration (`dv_in`)** | **`2.9 %`** | **`0.9 %`** | `10.0 %` | `6.3 %` | `10.6 %` | `31.1 %` | `37.1 %` |

- **Why shifting pushes into the wall (`kernels/wcsph.cu`, `particle_shift_impl<true>`):**
  1. Fluid neighbours include the tensile-instability repulsion factor `t = 1 + 0.2 (W/w_dp)^4` in `gc`, while `exact_wall_map`'s wall gradient `wg` has `t = 1.0`. This produces an outward `gc` bias beside the wall, so `-D * gc` pushes liquid **into** the wall.
  2. `D = coef * h * u * dt` uses the **global** speed `u = |v|` (`~8.4 m/s` on the rotating disk rim), making shifting ~10x stronger on the rotating disk than on the stationary housing/tank — explaining why `96.0 %` of M1-097's guard uses were on the disk.
- **Two clear branches in Panel (d) (`p_0` vs `v_n_kick`):**
  1. **Shifting-driven re-entry cloud (`62.9 %` of events have `v_n_kick <= 0`, median `-0.022 m/s`):** particles are moving *away* from the disk, yet `ds_in` (`median +0.00035 dp`) overwhelms `dv_in` (`median -0.000074 dp`) and shoves them back across `d = 0`.
  2. **Linear suction branch (`v_n_kick ~ -(p_0 / (rho dp)) dt > 0` for `p_0 < 0`):** particles put on the surface at `v_n0 = 0` with negative pressure (`p_0` down to `-12 kPa`, reinforced by centrifugal `a_w ~ 883 m/s^2` making `p_m < 0`) are accelerated straight back into the disk on the very next step.

## 2. Flat-plate jet comparison (stationary wall, no corners, `wall_pressure_non_negative: true`)

- **Live per-step budget (`jetdiag`, `0.11–0.16 s`, `7 570` logged events of `37 944` uses, `53` distinct particles, `y_rel` median `0.75 m`):**
  - **Shifting (`ds_in`) = `99.84 %`** of positive inward displacement (`dominant` on `99.96 %`, `> 0` on `100.0 %`, median `+6.39e-5 dp`).
  - **Velocity (`dv_in`) = `0.16 %`** of positive inward displacement (median `-1.1e-12 dp` because the guard zeroes `vx` on every repeated step, while shifting re-pushes it across `d = 0` every step).
  - **Pressure:** `100.0 %` have `|p| < 500 Pa` (`99.99 %` have `p < 0`, median `-70.6 Pa`).
- **Stored late-film states without guard (`M1-087` and `M1-094`):**
  - `M1-087` (`t = 0.96 s`, full shift): `550` behind plate, `100.0 %` at `|p| < 500 Pa` (`75.1 %` at `p < 0`), `62.2 %` with `vx > 0` (median `+0.0033 m/s`, median `y_rel = 3.22 m`).
  - `M1-094` (`t = 0.96 s`, inward shift clipped): `744` behind plate, `99.1 %` at `|p| < 500 Pa` (`64.5 %` at `p < 0`), **`73.1 %` with `vx > 0`** (`90.9 %` at `t = 0.50 s`, median `+0.0070 m/s`).
- **Conclusion on jet vs disk:** they share the **exact same two-part mechanism**. Inward shifting causes ~85–99.8 % of repeated guard uses on both; once inward shifting is removed, slow inward velocity in the zero/negative-pressure film (facing zero pressure and ~480x-suppressed quadratic `beta`) still carries distinct particles across `d = 0`.

## 3. Controlled 4 mm splash ablations (0.15 s, `11 000` steps, RTX A2000)

All 5 ablations completed `0.15 s` cleanly (`stopped: None`, `0` excluded particles, ledger closed every step, `194 MiB` peak VRAM, `0` housing/tank guard uses, `0.000 dp` solid tank/housing depth in both window-excluded and legacy M1-064 `deepest()`).

| run | disk guard uses (`%` vs base) | uses / step `%` | ever put back `%` (`N`) | impulse `%` (disk-only `%`) | clumps near disk (mean / last) | torque (`>= 0.10 N m`) | dipped rim (mean / last) | disk depth (solid = legacy) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `M1-097` baseline | `274 700` (base) | `0.0602 %` | `0.894 %` (`371`) | `0.982 %` (`71.2 %`) | `0.16 / 0.12 %` | `0.2009 N m` | `55.2 / 57.2 %` | `0.0729 dp` |
| `A1_tangent_shift` | **`5 830` (`-97.9 %`)** | `0.0013 %` | `0.270 %` (`112`) | `0.253 %` (`15.8 %`) | `0.82 / 1.50 %` | `0.1167 N m` | `45.3 / 42.9 %` | `0.0700 dp` |
| `A2_no_wall_suction` | `99 857` (`-63.7 %`) | `0.0219 %` | `0.578 %` (`240`) | `0.178 %` (`12.3 %`) | `0.59 / 0.75 %` | `0.1401 N m` | `34.6 / 28.1 %` | `0.0796 dp` |
| `A3_tangent_plus_no_suction` | **`1 899` (`-99.3 %`)** | `0.0004 %` | `0.104 %` (`43`) | `0.033 %` (`2.0 %`) | `1.52 / 2.03 %` | **`0.0587 N m`** | `29.0 / 23.1 %` | `0.0514 dp` |
| `A4_no_shifting` | `17 342` (`-93.7 %`) | `0.0038 %` | `0.472 %` (`196`) | `0.481 %` (`23.8 %`) | **`35.3 / 39.1 %`** | `0.1550 N m` | `56.4 / 56.7 %` | `0.0526 dp` |
| `A5_unlimited_riemann`\* | **`860` (`-99.7 %`)** | `0.0002 %` | `0.048 %` (`20`) | `0.383 %` (`10.8 %`) | `0.00 / 0.00 %` | `0.1160 N m` | `84.4 / 82.6 %` | `0.0160 dp` |

\* **`A5_unlimited_riemann` side effect:** disabling `riemann_dissipation_limiter` globally overdamped fluid-fluid motion (`umax = 2.08 m/s` vs `7.06 m/s` baseline; `0` particles lifted above the disk axis vs `766` in baseline). Thus `A5` confirms strong Riemann damping stops crossings even with full shifting and suction on, **but** any solver cure MUST keep `riemann_dissipation_limiter: true` on fluid-fluid pairs and apply un-limited `beta = 1` (`du > 0`) **at `exact_wall_map` only**.

## 4. Forecast vs actual

- **Right on:** crossings occur mainly on smooth rim + flat faces (`85.1 %`) rather than sharp corners (`14.9 %`), ruling out semi-analytic walls (D); `p < 0` dominates disk crossings (`89.6 %`); `A2_no_wall_suction` cut disk uses substantially (`-63.7 %`); jet crossings occur in the near-zero-pressure film (`100 %` at `|p| < 500 Pa`).
- **Surprise:** inward particle shifting turned out to be far more dominant than expected (`85.4 %` of disk inward displacement, `99.8 %` on the jet; `-97.9 %` in `A1` vs `-63.7 %` in `A2`), driven by the `t = 1 + 0.2 (W/w_dp)^4` vs `t = 1` wall asymmetry in `particle_shift_impl<true>` amplified by global `u = |v|` on the rotating disk. Also, clamping wall suction (`A2`/`A3`) detached the rim film and dropped torque in `A3` below `0.10 N m`, making wall-normal damping (A) much safer than suction clamping (B) as the partner to a force-preserving shifting fix (C).

## Cost, limits, and raw data

- **Device time:** `0.281 h` (`16.9 min`) active GPU time across RTX A2000 cards #2 and #4 (`A1` `108.7 s`, `A2` `110.7 s`, `A3` `113.1 s`, `A4` `61.1 s`, `A5` `111.3 s`, `replay2mm` `124.0 s`, `jetdiag 0.16 s` `382.0 s`; plus `236.7 s` for the initial `0.09 s` `jetdiag` run -> `0.347 h` total, well below the `1.5 h` cap). Peak VRAM `194 MiB` (4 mm), `1122 MiB` (2 mm replay), `500 MiB` (jet).
- **Limits:** ablations are at 4 mm to 0.15 s (one run each); 2 mm replay covers 5 ms at 0.25 s; no comparison with measured flow.
- **Raw outputs (not in git):** `120` files, `198 MB` total (`A1..A5`, `replay2mm`, `jet_diag`). Every file and its SHA-256 is listed in [raw_sha256.txt](raw_sha256.txt). See [RAW_OUTPUTS.md](../../RAW_OUTPUTS.md).

## Repeat

```sh
python3 validation/runs/M1-098/make_cases.py CASES_DIR
python3 validation/runs/M1-098/make_watch.py TOOLS_DIR
(cd TOOLS_DIR && cargo build --release)
# host premise check:
TOOLS_DIR/target/release/m1098-watch check CASES_DIR M1_097_RAW_DIR/both_2mm/full.state_0000036670.bin
# under a gq gpu.a2000:2GB lease (GPU #2 or #4):
for k in A1_tangent_shift A2_no_wall_suction A3_tangent_plus_no_suction A4_no_shifting A5_unlimited_riemann; do
  ./validation/runs/M1-098/on_gpu.sh TOOLS_DIR/target/release/m1098-watch run CASES_DIR/$k.json RAW_DIR/$k REVISION 0.15 15
done
./validation/runs/M1-098/on_gpu.sh TOOLS_DIR/target/release/m1098-watch replay2mm CASES_DIR/both_2mm.json M1_097_RAW_DIR/both_2mm/full.state_0000036670.bin RAW_DIR/replay2mm 735 150
./validation/runs/M1-098/on_gpu.sh TOOLS_DIR/target/release/m1098-watch jetdiag CASES_DIR/jet_diag_160ms.json RAW_DIR/jet_diag 0.110 5
python3 validation/runs/M1-098/analyse.py RAW_DIR M1_097_RAW_DIR M1_087_RAW_DIR M1_094_RAW_DIR
```

Running `analyse.py` twice produced byte-identical `summary.json`, `diagnosis.png`, and `raw_sha256.txt`.

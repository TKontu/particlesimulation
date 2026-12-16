# M1-109: Gentler density-reset cadence/relaxation (`@50`/`@100`, `beta = 0.02–0.10`) for 8/8 M1-035 1.0 s 2 mm splash clearance (zero solver changes)

LLM-built (R26/A39 executor), not expert-reviewed. Evaluated gentler `(density_reset_interval_steps, density_reset_relaxation)` pairs (`@50`/`@100`, `beta = 0.02–0.10`) on top of the exact [M1-108](../M1-108/NOTES.md) cure stack (`exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal + wall_map_corner_exact_normal + wall_map_ksum_lattice + density_reset_two_sided`) with **ZERO solver code changes** (no edits under `crates/`, `kernels/`, `Cargo.toml`, or `Cargo.lock` from base revision `a4b1eb3`). Rules: [RULES.md](RULES.md), committed before any live GPU validation run (`1ee4fd2`). Executed on leased RTX A2000 cards #2 and #4 (GPU 3 paused, never used; strictly 1 simulation per card, Stage 1 and Stage 2 cards concurrent per operator ruling `gpu-parallelism` and decision 0019). Total active GPU device time: **`5.230 h`** (`0.138 h` Stage 1 + `5.092 h` Stage 2, well within the `8.0 h` hard cap).

## Verdict: **GO FOR M1-035 — 8 / 8 M1-035 `1.0 s` 2 mm splash gates PASS (`@100, beta = 0.02`) + M1-084 removal check `BETTER` + `ring_2mm_win` PASS (`D_14ms = 0.9075`, `0` guard)**

1. **Stage 1 (`0.138 h` active GPU across A2000 #2 & #4) cleanly isolates `@100, beta = 0.02` (`splash_4mm_rel002_100`) as the sole 5/5 passing candidate:**
   - **`splash_4mm_rel002_100` (`@100, beta = 0.02`, PASS 5/5):** `10–50 ms` sump scatter drops **1.9x** vs M1-108 (`124.24 -> 65.34 Pa < 124 Pa`), `guard_ever_put_back` drops **1.9x** (`0.161 % -> 0.0843 % < 0.161 %`, `35` particles; `0.00016 %/step`, `0` housing, `736` disk, `0` collector_tank), **`0` excluded runaways**, torque **`0.1447 N m`** (`[0.10, 0.20] N m`), and late bath spread **`0.0049 %`** (`< 0.5 %`).
   - The other three candidates (`rel005_50`: `129.83 Pa`, `0.1108 %`; `rel005_100`: `132.24 Pa`, `0.0819 %`; `rel010_50`: `180.25 Pa`, `0.0867 %`) all improved `guard_ever_put_back`, held `0` runaways, valid torque, and `< 0.01 %` late bath spread, but missed only the `< 124 Pa` scatter gate because larger `beta` (`0.05–0.10`) injects a stronger per-reset acoustic kick.
   - Per pre-committed [RULES.md](RULES.md) ("select the top 2 passing candidates, or top 1 if only 1 passes"), Stage 2 ran `splash_2mm_1s_cand1` (`@100, beta = 0.02`) and `ring_2mm_win` (`@100, beta = 0.02`) concurrently, saving ~3.5 h GPU.
2. **Stage 2 `splash_2mm_1s_cand1` (`1.0 s`, 344 068 particles, 146 667 steps, `@100, beta = 0.02`, `5.083 h` on A2000 #2 — 11.6 % faster than M1-108's `5.75 h`) clears ALL 8 / 8 M1-035 `1.0 s` gates (and 9 / 9 `splash_required` gates) with healthy margins:**
   - **Sole M1-108 blocker cleared with 15.7 % margin:** `guard_ever_put_back` drops **`-20.1 %`** (`1.055 % -> 0.8426 %`, `2 899 / 344 068` particles, `-730` particles vs M1-108, **`<= 1.0 %` PASS**). Early `0.00–0.10 s` spin-up disk guard uses drop **5.0x** (`49 305 -> 9 840`), overall guard rate drops **`-20.6 %`** (`0.003995 % -> 0.003171 %/step`), and guard impulse share drops **`-39.4 %`** (`0.1344 % -> 0.08139 %`).
   - **Both M1-101 `1.0 s` blockers remain decisively cured:** bath spread plateaus around `~1.0 %` over `0.50–1.00 s` (worst **`1.150 %`**, last `1.04 %`, **`<= 2.0 %` PASS**, `2.6x` below M1-101's `3.01 %`), and guard late-window growth (`0.80–1.00 s` vs `0.40–0.60 s`) is **`0.9906x`** (literally flat/declining, **`<= 1.20x` PASS**, better than both M1-101 `1.294x` and M1-108 `1.068x`; `collector_tank` steady at `0.00025–0.00038 %/step`).
   - **All remaining gates & checks PASS:** `0` excluded runaways (`0.0 %`), solid-wall depth **`0.1882 dp`** (`<= 0.50 dp`), clumps near disk **`1.414 %`** max / `1.055 %` mean (`<= 5.0 %`), torque **`0.1369 N m`**, window oil **`91.23 mL`** (`11 404` particles = `0.08074 kg`), dipped rim cover `31.8 %` mean / `29.7 %` last (info, decision 0020), bath false pressure `-55.7 / 408.0 Pa` (`10–50 ms`: `-3.42 / 53.2 Pa`).
   - **M1-084 removal regression check:** **`BETTER` (PASS)** — `0` removed (`0.0 kg`) vs `11 404` collected (`0.08074 kg`, ratio `0.0`) over `0–1.0 s`, and `0` removed over `0–0.30 s` vs M1-081's `18`-particle reference.
3. **Stage 2 `ring_2mm_win` (`@100, beta = 0.02`, `30.5 s` on A2000 #4) PASSES:**
   - **`D_14ms = 0.9075`** (`>= 0.80` **PASS**, `D_28ms = 1.1188`, deepest `-0.321462 dp`, all `26 688` particles inside gap, **`0` guard uses**).

seen: [summary.json](summary.json), [results.png](results.png), [slices_stage1_pressure.png](slices_stage1_pressure.png), [slices_2mm_1s.png](slices_2mm_1s.png), [raw_sha256.txt](raw_sha256.txt).

![M1-109 Stage 1 and Stage 2 validation summary](results.png)

![M1-109 Stage 1 2D xy mid-plane pressure slices at t = 15 ms](slices_stage1_pressure.png)

![M1-109 Stage 2 splash_2mm_1s_cand1 2D xy mid-plane speed slices at 0.15, 0.50, and 1.00 s](slices_2mm_1s.png)

## 1. Stage 1 Gate Summary (`a4b1eb3` / `1ee4fd2`, RTX A2000 #2 & #4)

| Run | `(interval, beta)` | `10–50 ms` Scatter | `guard_ever` | Guard `/step` | Runaways | Torque | Late Bath Spread | Stage 1 Gate | GPU Time |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| *M1-108 ref* | `@20, 0.10` | `124.24 Pa` | `0.161 %` | `0.00051 %` | `0` | `0.1534 N m` | `0.005 %` | *baseline* | `131.3 s` |
| **`splash_4mm_rel002_100`** (**winner**) | `@100, 0.02` | **`65.34 Pa`** | **`0.0843 %`** (`35`) | **`0.00016 %`** | **`0`** | **`0.1447 N m`** | **`0.0049 %`** | **PASS (5/5)** | `126.9 s` |
| `splash_4mm_rel005_50` | `@50, 0.05` | `129.83 Pa` | `0.1108 %` (`46`) | `0.00028 %` | `0` | `0.1383 N m` | `0.0060 %` | FAIL (scatter) | `122.0 s` |
| `splash_4mm_rel005_100` | `@100, 0.05` | `132.24 Pa` | `0.0819 %` (`34`) | `0.00030 %` | `0` | `0.1421 N m` | `0.0051 %` | FAIL (scatter) | `122.6 s` |
| `splash_4mm_rel010_50` | `@50, 0.10` | `180.25 Pa` | `0.0867 %` (`36`) | `0.00014 %` | `0` | `0.1409 N m` | `0.0075 %` | FAIL (scatter) | `126.1 s` |

## 2. Stage 2 M1-035 `1.0 s` Gate Table (`a4b1eb3` / `1ee4fd2`, RTX A2000 #2 & #4)

| M1-035 2 mm Splash Gate | M1-101 (`1.0 s`, no reset) | M1-108 (`1.0 s`, `@20, 0.10`) | **M1-109 (`1.0 s`, `@100, 0.02`)** | Limit | M1-109 Status |
| --- | --- | --- | --- | --- | --- |
| Bath spread (worst) | `3.01 %` (MISS) | `0.622 %` (PASS) | **`1.150 %`** (last `1.04 %`) | `<= 2.0 %` | **PASS** |
| Guard growth (late/ref) | `1.294x` (MISS) | `1.068x` (PASS) | **`0.9906x`** (`0.80–1.00` vs `0.40–0.60 s`) | `<= 1.20x` | **PASS** |
| Guard ever put back | `0.989 %` (PASS) | `1.055 %` (MISS) | **`0.8426 %`** (`2 899 / 344 068`) | `<= 1.0 %` | **PASS** |
| Guard uses / step | `0.00456 %` (PASS) | `0.003995 %` (PASS) | **`0.003171 %`** (`10.91 / step`) | `<= 0.10 %` | **PASS** |
| Guard impulse share | `0.0842 %` (PASS) | `0.1344 %` (PASS) | **`0.08139 %`** | `<= 1.0 %` | **PASS** |
| Solid-wall depth (max) | `0.174 dp` (PASS) | `0.1637 dp` (PASS) | **`0.1882 dp`** | `<= 0.50 dp` | **PASS** |
| Clumps near disk (max) | `1.885 %` (PASS) | `1.098 %` (PASS) | **`1.414 %`** (mean `1.055 %`) | `<= 5.0 %` | **PASS** |
| Excluded runaways | `0` (`0.0 %`) (PASS) | `0` (`0.0 %`) (PASS) | **`0`** (`0.0 %`) | `<= 1.0 %` | **PASS** |
| M1-084 removal check | `BETTER` (`0` vs `18`) | `BETTER` (`0` vs `18`) | **`BETTER`** (`0` vs `18`; `0 / 0.08074 kg`) | not `WORSE` | **PASS** |
| `ring_2mm_win` (`D_14ms`) | — | `0.9107` (`0` guard) | **`0.9075`** (`0` guard, `30.5 s`) | `>= 0.80`, `0` guard | **PASS** |
| Torque (info) | `0.1162 N m` | `0.1363 N m` | **`0.1369 N m`** | `[0.10, 0.20] N m` | PASS |
| Window oil (info) | `62.65 mL` | `92.21 mL` | **`91.23 mL`** (`11 404` pts) | `> 0` | PASS |
| Dipped rim cover (info, dec 0020) | — | — | `31.8 %` mean / `29.7 %` last | info | — |
| Bath false pressure (info) | `-7.5 / 45.6 Pa` | `-31.8 / 220.0 Pa` | `-55.7 / 408.0 Pa` (`10–50 ms`: `-3.42 / 53.2 Pa`) | info | PASS |

## 3. Recommended M1-035 Production Configuration (Zero Solver Changes)

All 8 / 8 M1-035 `1.0 s` 2 mm splash gates, the M1-084 removal check, and the 2 mm turning ring sanity check pass with the existing solver (`a4b1eb3`) using:

- `exact_wall_map: true`, `wall_map_guard: true`, `density_follows_shift: "none"`
- `shift_wall_tangent_symmetric: false`, `shift_wall_tangent_exact_normal: true`, `wall_map_corner_exact_normal: true`
- `wall_map_ksum_lattice: true`, `wall_map_inward_damping: false`
- `density_reset_two_sided: true`, `density_reset_interval_steps: 100`, `density_reset_relaxation: 0.02`

## 4. Cost & Reproducibility

- **Device time:** **`5.230 h`** active GPU time (`0.138 h` Stage 1 + `5.092 h` Stage 2) across RTX A2000 #2 & #4 (well within the `8.0 h` hard cap).
- **Raw outputs (not in git):** `274` files in `/work/particlesimulation/.agent-runs/R26/M1-109-out`, all listed with SHA-256 in [raw_sha256.txt](raw_sha256.txt).
- **Reproducibility:** `python3 validation/runs/M1-109/analyse.py /work/particlesimulation/.agent-runs/R26/M1-109-out` run twice produced byte-identical `summary.json`, `raw_sha256.txt`, and `results.png`.

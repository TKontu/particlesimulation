# M1-101: Long-window (1.0 s) `splash_2mm_sym` gate and isolation of `first_term` vs `density_reset_two_sided` early sump shock on `exact_wall_map`

LLM-built (R26/A31 executor), not expert-reviewed. Zero changes under `crates/` or `kernels/`. Rules: [RULES.md](RULES.md), committed before any GPU validation run (`a0ee8e7`). Runs at revision `a0ee8e7` on leased RTX A2000 cards (#2 and #4; GPU 3 paused; strictly 1 simulation per card, Track A and Track B concurrent per operator ruling `gpu-parallelism`, follow-ups pre-queued per decision 0019), one run per setting, nothing tuned, no flow compared with a measurement.

## Verdict: **`splash_2mm_sym` NOT YET CLEARED for 3–5 s M1-035 (misses bath spread `3.01 % > 2 %` and collector-tank-driven guard growth `1.294x > 1.2x` by `1.0 s`, despite `0` runaways and `0.174 dp` solid walls); `density_reset_two_sided` causes M1-100's early sump shock, and `first_term` alone aborts 2 mm splash at `0.179 s` (`3 444` runaways)**

1. **Track A (`splash_2mm_sym_1s`, `0.0 -> 1.0 s`, `146 667` steps on A2000 #2) reaches `1.0 s` cleanly with `0` excluded runaways, but misses two limits between `0.30 s` and `1.0 s`:**
   - **What passes over the full `1.0 s`:** reaches `1.0 s` (`4.757 h`, `116.8 ms/step`, `1122 MiB` VRAM), ledger closes every step, **`0` excluded runaways** (`0.000 %`, vs M1-085 `104` / `0.030 %`), max solid-wall depth **`0.174 dp`** (`<= 0.5 dp`: disk `0.133 dp`, housing `0.000 dp`, solid tank `0.174 dp`), clumps near disk **`1.20 / 1.89 %`** (`<= 5 %`), torque **`0.1162 N m`** (`>= 0.10 N m`, steady `0.110–0.123 N m`), window oil **`62.65 mL`** (`>= 1 mL`), bath false pressure **`-7.5 / 45.6 Pa`** (`<= 200 / 881 Pa`), and 3 of 4 guard limits: uses/step **`0.00456 %`** (`<= 0.1 %`), impulse **`0.0842 %`** (`<= 1 %`), and distinct particles ever put back **`0.989 %`** (`3 403 / 344 068`, `<= 1 %`, right at the `1 %` ceiling).
   - **Missed limit 1 — Bath spread (`3.01 % > 2.0 %`):** reproduces M1-100 at `0.30 s` (`0.573 %` worst, `0.543 %` at `0.30 s`), then climbs steadily past `2.0 %` at **`0.67 s`** to **`3.01 %` at `1.00 s`** (slower than M1-085's `2 %` at `0.535 s` and `4.2 %` at `1.0 s`, but still climbing `~+0.30 pp` per `0.1 s`).
   - **Missed limit 2 — Guard late-window growth (`1.294x > 1.2x`):** `0.80–1.00 s` (`0.00599 %/step`) vs `0.40–0.60 s` (`0.00463 %/step`) = **`1.294x`** (`1.224x` vs `0.25–0.30 s`, `1.313x` vs whole run). **Crucial breakdown:** disk guard uses are *declining* (`0.00458 %` in `0.6–0.7 s` -> `0.00302 %` in `0.9–1.0 s`), while **collector-tank guard uses grew 5.8x** (`0.00052 %` in `0.4–0.6 s` -> `0.00302 %` in `0.9–1.0 s`), driving both the growth ratio and `ever_put_back` toward `1 %`.
2. **Track B.1 (4 mm sump-shock split, `0.15 s` each on A2000 #4) isolates the smoking gun:**
   - **`split_4mm_two_sided` (`density_reset_two_sided: true`, `interval 20` ONLY)** causes M1-100's early sump pressure shock: `10–50 ms` sump false pressure explodes to **`+999 / 2520 Pa`**, `0.00–0.05 s` guard uses/step jumps to **`0.0287 %`**, and `ever_put_back` reaches **`3.763 %`** (`1 562`).
   - **`split_4mm_first_term` (`density_follows_shift: "first_term"` ONLY)** is completely shock-free in `10–50 ms` (**`-3.67 / 7.89 Pa`**, `0.00–0.05 s` guard **`0.0000066 %`**), clearing the Track B gate (`< 150 Pa` and `< 0.005 %`).
3. **Track B.2 (`splash_2mm_first_term`, `0.30 s` target on A2000 #4) FAILS — proposed decision 0021 is NOT safe alone on 2 mm splash:**
   - Although shock-free in `10–50 ms` (`-3.51 / 15.3 Pa`, `5.1e-5 %/step` early guard), `density_follows_shift: "first_term"` alone triggers a massive runaway storm after `0.10 s` (`26` excluded in `0.0–0.1 s` -> **`3 418`** in `0.10–0.179 s`), hitting **`3 444` excluded particles (`1.001 % > 1 %`)** and **aborting at `0.1790 s`** (step `26 250 / 44 000`).
4. **Host M1-035 preflight PASSES 4/4:** `base_3mm`, `base_2mm`, `base_1.5mm`, and `housing_2mm` generated from `validation/runs/M1-035/make_cases.py` with `splash_2mm_sym`'s `SCHEME.json` all pass `particlesimulation run --init-only` with `rest_check.ok = true`.

seen: [summary.json](summary.json), [results.png](results.png), [raw_sha256.txt](raw_sha256.txt).

![M1-101 summary: (a) Track A 1.0 s bath spread climbing from 0.54 percent at 0.30 s past 2.0 percent at 0.67 s to 3.01 percent at 1.0 s vs M1-085 4.2 percent; (b) Track A per-0.1 s guard uses/step showing disk declining while collector-tank rises to match disk by 1.0 s; (c) Track B 4 mm split isolating the 10-50 ms sump shock to two_sided@20 (2520 Pa scatter, 0.0287 percent early guard) while first_term is quiet (7.9 Pa, 0.0000 percent); (d) 2 mm 0.30 s comparison of sym, combined, and first_term (which stopped at 0.179 s with 3444 runaways)](results.png)

## 1. Track A — Long-Window 2 mm Splash (`splash_2mm_sym_1s`, `0.0 -> 1.0 s`)

### Cross-check `0.0–0.30 s` vs M1-100 `splash_2mm_sym`

| metric (`0.0–0.30 s`) | M1-100 `splash_2mm_sym` (5 ms states) | M1-101 `splash_2mm_sym_1s` (10 ms states) |
| --- | ---: | ---: |
| guard uses/step (`0.0–0.30 s`) | `0.00283 %` (`428 456`) | `0.00272 %` (`412 434`) |
| bath spread worst (`0.10–0.30 s`) | `0.649 %` | `0.573 %` (`0.543 %` at `0.30 s`) |
| bath false pressure scatter (`0.10–0.30 s`) | `38.0 Pa` | `33.6 Pa` |
| excluded runaways (`0.0–0.30 s`) | `0` | `0` |
| mean torque (`0.10–0.30 s`) | `0.1129 N m` | `0.1114 N m` |

The `0.0–0.30 s` segment matches M1-100 closely (minor `~3–10 %` differences come from normal GPU atomic non-determinism and 10 ms vs 5 ms state sampling).

### Full `0.0–1.0 s` limits vs M1-085 (`wall particles`, `1.0 s`) and M1-100 (`0.30 s`)

| measure | limit | M1-085 (`1.0 s`, wall part.) | M1-100 `splash_2mm_sym` (`0.30 s`) | M1-101 `splash_2mm_sym_1s` (`1.0 s`) |
| --- | --- | --- | --- | --- |
| reaches end (`elapsed` / VRAM) | `1.0 s` | `1.0 s` (`6.4 h/s`) | `0.30 s` (`1.184 h`, `1122 MiB`) | **`1.0 s` (`4.757 h`, `1122 MiB`, met)** |
| ledger closes every step | `true` | `true` | `true` | **`true` (`146 667 / 146 667`, met)** |
| **guard: uses / step** | `<= 0.1 %` | n/a | `0.00283 %` (met) | **`0.00456 %` (`2.302M`, met)** |
| **guard: ever put back** | `<= 1 %` | n/a | `0.217 %` (`745`, met) | **`0.989 %` (`3 403`, met — at ceiling)** |
| **guard: impulse / total wall** | `<= 1 %` | n/a | `0.0699 %` (met) | **`0.0842 %` (disk torque `0.558 %`, met)** |
| **guard: late-window growth** | `<= 1.2x` | n/a | `0.836x` (`0.25–0.30 / 0.15–0.20`, met) | **`1.294x` (`0.80–1.00 / 0.40–0.60`, MISSED)** |
| guard growth (other ratios) | report | n/a | `1.419x` vs whole | `1.224x` vs `0.25–0.30 s`; `1.313x` vs whole |
| guard breakdown (disk / tank / housing) | report | n/a | `409.5k / 12.9k / 6.1k` | `1.754M / 523.7k / 24.9k` |
| solid-wall depth (disk / housing / solid tank) | `<= 0.5 dp` | `0.93 / — / 1.0* dp` | `0.133 / 0.000 / 0.069 dp` (met) | **`0.133 / 0.000 / 0.174 dp` (met)** |
| legacy M1-064 `deepest()` tank (window mouth) | report | `1.00 dp` | `0.958 dp` | `0.995 dp` |
| excluded runaways (`0–1.0 s`) | `<= 1 %` | `0.030 %` (`104`) | `0.000 %` (`0`) | **`0.000 %` (`0`, met; max `9.73 m/s`)** |
| clumps near disk (mean / last `>= 0.10 s`) | `<= 5 %` | `0.2 / 0.1 %` | `0.983 / 0.783 %` (met) | **`1.201 / 1.885 %` (met)** |
| torque on disk (mean `>= 0.10 s`) | `>= 0.10 N m` | `0.120 N m` | `0.1129 N m` (met) | **`0.1162 N m` (met)** |
| oil at collector window | `>= 1 mL` | `86 mL` (after `0.30 s`) | `10.38 mL` (met) | **`62.65 mL` (`7 831` particles, met)** |
| dipped rim cover (mean / last) | info (0020) | `38 / 34 %` | `26.9 / 27.0 %` | `23.9 / 24.2 %` |
| **bath spread (worst / last `>= 0.10 s`)** | `<= 2 %` | `4.2 %` (`>2%` @ `0.535 s`) | `0.649 / 0.633 %` (met) | **`3.01 / 3.01 %` (`>2%` @ `0.67 s`, MISSED)** |
| **bath false pressure (mean / scatter)** | `<= 200 / 881 Pa` | `-11 / 75 Pa` | `-11.7 / 38.0 Pa` (met) | **`-7.5 / 45.6 Pa` (met)** |

### Per-0.1 s trajectory (`splash_2mm_sym_1s`)

| window [s] | bath spread end [%] | bath scatter [Pa] | guard total [%/step] | guard disk [%/step] | guard tank [%/step] | excluded | torque [N m] | counted / returned [kg] | gauges near_wall / behind_tank [mm] |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `0.0–0.1` | `0.32 %` | `11.8` | `0.00016 %` | `0.00016 %` | `0.00000 %` | `0` | `0.076` | `0.0000 / 0.0000` | `78.0 / 78.0` |
| `0.1–0.2` | `0.39 %` | `26.2` | `0.00369 %` | `0.00366 %` | `0.00002 %` | `0` | `0.113` | `0.0055 / 0.0031` | `77.3 / 78.0` |
| `0.2–0.3` | `0.54 %` | `41.0` | `0.00432 %` | `0.00391 %` | `0.00040 %` | `0` | `0.110` | `0.0043 / 0.0031` | `73.3 / 78.5` |
| `0.3–0.4` | `0.97 %` | `35.7` | `0.00546 %` | `0.00436 %` | `0.00101 %` | `0` | `0.120` | `0.0048 / 0.0031` | `70.7 / 79.3` |
| `0.4–0.5` | `1.55 %` | `51.7` | `0.00493 %` | `0.00425 %` | `0.00052 %` | `0` | `0.123` | `0.0060 / 0.0061` | `69.0 / 80.2` |
| `0.5–0.6` | `1.73 %` | `42.9` | `0.00434 %` | `0.00374 %` | `0.00052 %` | `0` | `0.119` | `0.0053 / 0.0061` | `69.7 / 80.9` |
| `0.6–0.7` | `2.14 %` | `47.2` | `0.00543 %` | `0.00458 %` | `0.00080 %` | `0` | `0.120` | `0.0081 / 0.0061` | `70.4 / 80.3` |
| `0.7–0.8` | `2.45 %` | `55.2` | `0.00532 %` | `0.00396 %` | `0.00133 %` | `0` | `0.115` | `0.0064 / 0.0061` | `71.0 / 79.6` |
| `0.8–0.9` | `2.75 %` | `49.8` | `0.00592 %` | `0.00313 %` | `0.00275 %` | `0` | `0.113` | `0.0076 / 0.0092` | `70.4 / 79.1` |
| `0.9–1.0` | `3.01 %` | `59.4` | `0.00606 %` | `0.00302 %` | `0.00302 %` | `0` | `0.113` | `0.0075 / 0.0061` | `70.3 / 78.4` |

- **Flow & level settling:** Torque is steady (`0.113–0.123 N m`). Counted oil settles around `0.0064–0.0081 kg` per `0.1 s` (`0.0075 kg` in `0.9–1.0 s`, matched by `0.0061–0.0092 kg` returned). Near-wall bath level drops from `78.0` to `69.0 mm` by `0.4–0.5 s` and holds steady near `70.3 mm` from `0.6–1.0 s`, while behind-tank level peaks at `80.9 mm` (`0.5–0.6 s`) and is still easing down (`79.1 -> 78.4 mm`).

## 2. Track B — 4 mm Sump-Shock Split & Gated 2 mm `first_term` Check

### Track B.1 — 4 mm sump-shock split (`0.15 s`, `11 000` steps each)

| measure | M1-099 `splash_4mm_sym` | M1-101 `split_4mm_first_term` (`first_term` only) | M1-101 `split_4mm_two_sided` (`two_sided@20` only) |
| --- | ---: | ---: | ---: |
| `10–50 ms` sump false pressure (mean / scatter) | n/a | **`-3.67 / 7.89 Pa` (gate `< 150 Pa`: PASS)** | **`+999 / 2520 Pa` (SHOCK — 320x scatter)** |
| `0.00–0.05 s` guard uses/step | n/a | **`0.0000066 %` (gate `< 0.005 %`: PASS)** | **`0.02874 %` (4 350x higher)** |
| whole-run guard uses/step | `0.00124 %` (`5 657`) | `0.00498 %` (`22 722`) | `0.04355 %` (`198 823`) |
| guard `ever_put_back` | `0.318 %` (`132`) | `0.402 %` (`167`) | **`3.763 %` (`1 562` — 11.8x M1-099)** |
| bath spread (worst / last `>= 0.10 s`) | n/a | `4.04 / 2.37 %` | `1.91 / 0.775 %` |
| torque (mean `>= 0.10 s`) | `0.138 N m` | `0.156 N m` | `0.267 N m` |
| clumps near disk (mean / last `>= 0.10 s`) | `2.06 / 2.82 %` | `4.59 / 7.34 %` | `1.13 / 1.17 %` |
| excluded runaways | `0` | `0` | `0` |
| solid-wall max depth | `0.059 dp` | `0.132 dp` | `0.139 dp` |

**Cause isolated:** `density_reset_two_sided: true` (`interval 20`) on `exact_wall_map` is 100 % responsible for M1-100's early `10–50 ms` sump pressure shock (`+999 / 2520 Pa`), early guard burst (`0.0287 %/step`), and `ever_put_back` failure (`3.763 %`).

### Track B.2 — 2 mm `first_term` isolated check (`splash_2mm_first_term`, `0.30 s` target, gated)

Because `split_4mm_first_term` passed both gate criteria (`7.89 Pa < 150 Pa` and `6.6e-6 % < 0.005 %`), `splash_2mm_first_term` was launched on A2000 #4 (`0.934 h`, `1122 MiB`).

| measure | M1-100 `splash_2mm_sym` (`0.30 s`) | M1-100 `splash_2mm_combined` (`0.30 s`) | M1-101 `splash_2mm_first_term` (`stopped @ 0.179 s`) |
| --- | --- | --- | --- |
| reaches `0.30 s` | `0.30 s` (met) | `0.30 s` (met) | **`STOPPED at 0.1790 s` (step `26 250 / 44 000`, MISSED)** |
| `10–50 ms` bath false pressure (mean / scatter) | `-1.72 / 10.8 Pa` | `-401 / 1300 Pa` | **`-3.51 / 15.3 Pa` (no early shock)** |
| `0.00–0.05 s` guard uses/step | `0.00003 %` | `0.0163 %` | **`0.00005 %` (no early burst)** |
| excluded runaways (`<= 1 %`) | `0` (`0.000 %`, met) | `344` (`0.100 %`, WORSE) | **`3 444` (`1.001 % > 1 %`, ABORTED)** |
| excluded by `0.1 s` | `0 / 0 / 0` | — | `26` (`0.0–0.1 s`) -> **`3 418`** (`0.10–0.179 s`) |
| guard: uses / step / `ever_put_back` / impulse | `0.00283 %` / `0.217 %` / `0.070 %` | `0.0190 %` / `2.796 %` / `0.861 %` | `0.00477 %` / `0.339 %` (`1 165`) / `0.303 %` |
| bath spread (worst / last `>= 0.10 s`) | `0.649 / 0.633 %` | `4.22 / 0.453 %` | `0.645 / 0.641 %` (to `0.179 s`) |
| bath false pressure (`>= 0.10 s` mean / scatter) | `-11.7 / 38.0 Pa` | `-14.3 / 552.0 Pa` | `-30.2 / 132.0 Pa` |
| clumps near disk (mean / last) | `0.983 / 0.783 %` | `1.14 / 2.28 %` | `2.776 / 2.108 %` |
| torque / window oil | `0.1129 N m` / `10.38 mL` | `0.255 N m` / `36.22 mL` | `0.245 N m` / `0.12 mL` (missed) |
| solid-wall max depth | `0.133 dp` | `0.262 dp` | `0.136 dp` |
| M1-084 check | `BETTER` (`rc=0`) | `WORSE` (`rc=1`) | `REFUSED` (run stopped early) |

**Result on proposed decision 0021:** `density_follows_shift: "first_term"` alone on 2 mm `exact_wall_map` splash does NOT cause an early sump shock, **but** drives a severe runaway instability in the high-speed rim film once the disk reaches full speed (`3 418` particles exceeding `10 m/s` in `0.079 s`), aborting the run at `0.1790 s`. `first_term` alone is therefore **not** a drop-in bath-spread cure for `splash_2mm_sym`.

## 3. Host M1-035 Preflight (`--init-only`, 0 GPU time)

Generated with `python3 -I validation/runs/M1-035/make_cases.py . SCHEME.json <out>` using the exact `splash_2mm_sym` `wcsph` block (omitting `end_time_s`) and checked with `particlesimulation run <case> --init-only`:

| M1-035 case | exit code | `pass` / `rest_check.ok` | fluid particles | wall particles | realised mass [kg] |
| --- | ---: | --- | ---: | ---: | ---: |
| `base_3mm` | `0` | `true` / `true` | `98 731` | `0` | `2.359` |
| `base_2mm` | `0` | `true` / `true` | `344 068` | `0` | `2.436` |
| `base_1.5mm` | `0` | `true` / `true` | `807 514` | `0` | `2.412` |
| `housing_2mm` | `0` | `true` / `true` | `305 292` | `0` | `2.161` |

All 4 preflight cases pass cleanly without refusals.

## 4. Physical Interpretation & Proposed Next Step (LLM-built; the planner decides)

- **Why this 1.0 s gate paid off:** Running `splash_2mm_sym_1s` (`4.76 h`) before M1-035 (`63–150 h`) caught two real `0.30 -> 1.0 s` drifts that were invisible at `0.30 s`:
  1. **Bath spread still drifts past `2 %` (`0.67 s` -> `3.01 %` at `1.0 s`),** though 28 % slower than M1-085 (`4.2 %` at `1.0 s`) and with zero runaways (`0` vs `104`).
  2. **Collector-tank guard uses grow 5.8x between `0.4–0.6 s` and `0.8–1.0 s`** (from `0.00052 %` to `0.00302 %/step`), pushing late-window growth to `1.294x` (above `1.2x`) and `ever_put_back` to `0.989 %` (at the `1.0 %` cap) while **disk guard uses actually fall** (`0.00458 %` -> `0.00302 %`). Inspecting the `collector_tank` crossings in `splash_2mm_sym_1s`'s saved `full.state` / `state_*.bin` (e.g., whether oil is being pushed into the collector-tank exterior/window lip as the jet hits it) is a low-cost diagnostic.
- **Why neither bath-spread cure worked as-is on `exact_wall_map`:**
  1. `density_reset_two_sided: true` (`interval 20`) creates a `+999 / 2520 Pa` early sump shock on `exact_wall_map` (likely from incomplete fluid-only kernel support `S` near the exact-wall-map boundary vs wall particles — worth checking in `ps_density_reset` on `exact_wall_map`).
  2. `density_follows_shift: "first_term"` alone is quiet in the sump (`7.89 / 15.3 Pa`) but explodes in the high-speed thin rim film on 2 mm splash (`3 444` runaways by `0.179 s`), so it should **not** be adopted as-is (proposed decision 0021).
- **Proposed next step:** Do **not** launch M1-035 yet. First: (a) diagnose the `exact_wall_map` `density_reset_two_sided` `10–50 ms` sump shock (which, if fixed so `S` includes the exact-wall-map boundary integral, would cure bath spread without `first_term`'s rim instability — note `split_4mm_two_sided` held 4 mm bath spread to `0.775 %` and clumps to `1.13 %`!), and (b) inspect why `collector_tank` guard uses grew 5.8x after `0.60 s` in `splash_2mm_sym_1s`.

## 5. Cost and Reproducibility

- **Device time (RTX A2000 #2 & #4):** **`5.771 h`** total across Track A (`4.757 h` on #2) and Track B (`0.045 h` `split_4mm_first_term` + `0.044 h` `split_4mm_two_sided` + `0.934 h` `splash_2mm_first_term` = `1.014 h` on #4), inside the `5.8 h` hard device-time cap (`~4.8 h` wall clock).
- **Reproducibility:** `validation/runs/M1-101/analyse.py` run twice against `/work/particlesimulation/.agent-runs/R26/M1-101-out` produced byte-identical `summary.json` (`2b3f9ebb`), `raw_sha256.txt` (`3487c03e`), and `results.png` (`b5a3a1c8`).

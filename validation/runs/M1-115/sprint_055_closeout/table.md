# M1-115 R26/A112 Tables — Verdict: `pass_sprint_055`

*LLM-built (R26/A112), not expert-reviewed.*

## Stage 1 — Fast Plain-Locked Candidate Screen (`tank_h40` plain + `film_roll` + `film_thin`)

| Candidate | `cfl` | `M` | Plain `tank_h40` p-err [%] | `none_lost` | `film_roll` [s] | `film_thin` [s] | Stage 1b | Stage 1 |
| --- | ---: | ---: | ---: | --- | --- | --- | --- | --- |
| `C_041_M3` | 0.41 | 3 | 2.1231% | True | 0.7764 (stopped) | 1.1061 (stopped) | PR#377 5/5 | FAIL |
| `C_041_M2` | 0.41 | 2 | 1.7120% | True | 0.7824 (stopped) | 1.1049 (stopped) | PASS | PASS |

## Stage 2 — Warm-Card Interleaved `mixed_2mm` (`13.609 ms`, RTX A2000 12 GB)

| Config | Mean GPU-h/s | Speedup vs `A` | Mean M ps/s | Noise [%] | `Δtorque` vs `A` [%] | VRAM [MiB] | `<= 0.550` & Gates |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `Base A (809ca27)` | `0.85325` | `1.000x` | `16.4294` | `1.53%` | `0.000%` | `610.0` | baseline |
| Stage 2a Plain (`C_041_M2`) | **`0.43562`** | `1.959x` | `19.6215` | `0.91%` | `-0.212%` | `610.0` | PASS |
| Stage 2b (`C_041_M3` + M1-118 cures) | **`0.41270`** | `2.067x` | `20.7112` | `0.93%` | `-0.220%` | `610.0` | PASS |

## Stage 2a (Plain-Locked) — Official `run.py full`

| Metric | Value |
| --- | --- |
| Passing checks (`passes` + `passes, was failing`) | `38` |
| `fails, new` | `0` |
| `fails, known and worse` (`scatter = 0` rounding shifts) | `3` |
| New early stops | `0` |
| `ring_2mm` passes / `cannot be told` | `3/3` / `0` |
| `tank_h40` passes | `2/3` (`{"fastest_mm_s": 42.97010260064088, "none_lost": true, "worst_pressure_error_pct": 1.712007031278077}`) |
| `film_roll` / `film_thin` stop times [s] | `0.7824` / `1.1049` |
| Full-set gate passed | `True` |

## Stage 2b (`C_041_M3` + M1-118 Foundation Cures) — Official `run.py full`

| Metric | Value |
| --- | --- |
| Passing checks (`passes` + `passes, was failing`) | `39` |
| `fails, new` | `0` |
| `fails, known and worse` (`scatter = 0` rounding shifts) | `3` |
| New early stops | `0` |
| `ring_2mm` passes / `cannot be told` | `3/3` / `0` |
| `tank_h40` passes | `3/3` (`{"fastest_mm_s": 2.760472962570048, "none_lost": true, "worst_pressure_error_pct": 0.6497592702716447}`) |
| `film_roll` / `film_thin` stop times [s] | `0.8403` / `1.2054` |
| Full-set gate passed | `True` |

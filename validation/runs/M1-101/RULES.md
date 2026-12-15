# M1-101: rules, fixed before any GPU validation run

LLM-built (R26/A31 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one. Main path (1.0 s pre-M1-035 gate: bath spread + guard stability) to M1-035. Zero changes under `crates/` or `kernels/`.

## Question

1. **Track A (1.0 s long-window gate):** Does `splash_2mm_sym` (`exact_wall_map: true`, `wall_map_guard: true`, `shift_wall_tangent_symmetric: true`, `wall_map_inward_damping: false`, `density_follows_shift: "none"`, `density_reset_two_sided: false`) keep bath spread `<= 2 %`, bath false pressure `<= 200 / 881 Pa`, all four `wall_map_guard` backstop limits, `<= 1 %` excluded runaways, and solid-wall depth `<= 0.5 dp` all the way to **`1.0 s`** (not just `0.30 s`), clearing `splash_2mm_sym` for M1-035?
2. **Track B (sump-shock split + gated 2 mm `first_term` check):** Which of the two bath-spread cures combined in M1-100 (`density_follows_shift: "first_term"` vs `density_reset_two_sided: true` at `interval 20`) caused M1-100 `splash_2mm_combined`'s `10–50 ms` sump pressure shock (`-401 / 1300 Pa`, `2.796 %` ever put back, `344` runaways)? And if `first_term` alone is shock-free on 4 mm, does `splash_2mm_first_term` (`0.30 s`) pass all guard backstop and required splash limits on 2 mm splash (testing proposed decision 0021 as a drop-in cure if Track A drifts past `2 %` between `0.30 s` and `1.0 s`)?
3. **Host M1-035 preflight:** Do `base_3mm`, `base_2mm`, `base_1.5mm`, and `housing_2mm` generated from `validation/runs/M1-035/make_cases.py` with the `splash_2mm_sym` `SCHEME.json` pass `particlesimulation run --init-only` on host?

## Known when this was written (not blind)

- **M1-100 (PR #227, merged `bca3fa2`):** `splash_2mm_sym` (`0.30 s`, `44 000` steps) cleared all four `wall_map_guard` backstop limits (`0.00283 %/step`, `745` / `0.217 %` ever put back, `0.070 %` impulse, `0.836x` growth vs `0.15–0.20 s`) and every required 2 mm splash limit (`0` excluded runaways, `0.133 dp` max solid wall, `0.1129 N m` torque, `10.38 mL` window oil, `0.98 / 0.78 %` clumps), while improving `0.30 s` bath spread to `0.649 %` and bath false pressure to `-11.7 / 38.0 Pa` (`10–50 ms`: `-1.72 / 10.8 Pa`).
- **M1-081 & M1-085:** On wall particles, `0.30 s` bath spread was also `< 2 %` (`0.819 %`), yet crossed `2 %` at `0.535 s` and reached `4.2 %` at `1.0 s` (`104` excluded runaways, `0.030 %`).
- **M1-100 `splash_2mm_combined`:** Turning on BOTH `density_follows_shift: "first_term"` AND `density_reset_two_sided: true` (`interval 20`) caused an early `10–50 ms` sump shock (`-401 / 1300 Pa`), driving `0.0163 %/step` guard uses in `0.00–0.05 s` (mostly housing), `2.796 %` (`9 620`) ever put back, `4.22 %` worst bath spread (before settling to `0.453 %` at `0.30 s`), and `344` excluded runaways.
- **M1-099 `splash_4mm_sym` (`0.15 s`, `11 000` steps):** `5 657` total guard uses (`0.001239 %/step`, all disk, `0` housing/tank), `132` (`0.318 %`) ever put back, `0.1380 N m` torque, `2.061 / 2.821 %` clumps, `0` excluded runaways.

## Premises, checked before any GPU validation run

1. **Zero solver code changes:** no edits under `crates/` or `kernels/`; release `particlesimulation` and `m1101-watch` binaries built once under `gq cpu:8` and stored in `/work/particlesimulation/.agent-runs/R26/M1-101-out/bin/`.
2. **Host case validation:** all 4 generated GPU cases (`splash_2mm_sym_1s`, `split_4mm_first_term`, `split_4mm_two_sided`, `splash_2mm_first_term`) pass `m1101-watch check` on host.
3. **Host M1-035 preflight:** `validation/runs/M1-035/make_cases.py` generates cases from `SCHEME.json` (matching `splash_2mm_sym` without `end_time_s`), and `particlesimulation run --init-only` runs on `base_3mm`, `base_2mm`, `base_1.5mm`, and `housing_2mm`.
4. **GPU parallelism & device-time cap (operator ruling `gpu-parallelism` & decision 0019):**
   - Lease RTX A2000 cards #2 and #4 only (`gq run -c gpu.a2000 ...`; GPU 3 is paused and never used).
   - Strictly 1 simulation per A2000 card: Track A on Card 1, Track B concurrently on Card 2, with follow-up `gq` runs pre-queued upfront.
   - Hard device-time cap: **5.8 h** total across both cards (~4.0 h wall clock).
   - Raw outputs live outside git in `/work/particlesimulation/.agent-runs/R26/M1-101-out`; every raw file's SHA-256 is recorded in `validation/runs/M1-101/raw_sha256.txt`.

## Tracks, state cadence, and gating

### Track A — Long-window 2 mm splash (`splash_2mm_sym_1s`, `0.0 -> 1.0 s`, Card 1, ~3.95 h)

- Exact M1-100 `splash_2mm_sym` case with `end_time_s = 1.0` (~`146 667` steps).
- **State & checkpoint cadence (declared here before the run):**
  - `full.state` saved every `0.05 s` (for crash safety, plus final `1.0 s` state).
  - Binary states saved every **`10 ms`** (`states = 100`, `state_000.bin`..`state_100.bin`, ~`0.95 GiB`; 5 ms would be `201 * 9.63 MB + frames + full.state > 2.0 GB`).
  - CSV frames saved at `0.0`, `0.25`, `0.50`, `0.75`, and `1.0 s` (`frame_0`..`frame_4`).
- **Cross-check (`0.0–0.30 s`):** compare against M1-100 `splash_2mm_sym` (`0.00283 %/step`, `745` ever put back, `0.649 %` bath spread, `0` runaways).
- **Pass/fail limits over `0.0–1.0 s`:**
  - **Bath spread** (worst state from `0.10 s` to `1.0 s`): `<= 2 %` (plus per-0.1 s trajectory).
  - **Bath false pressure** (mean / scatter, `>= 0.10 s`): `<= 200 Pa` / `<= 881 Pa`.
  - **All 4 `wall_map_guard` backstop limits over `0–1.0 s`:**
    - uses/step `<= 0.1 %` (`total_uses / (steps_done * n0)`)
    - distinct particles ever put back `<= 1 %` (`ever / n0`, over full `0–1.0 s`)
    - guard impulse over total wall impulse `<= 1 %` (`sum_g ||J_guard,g|| / sum_g ||J_wall,g||`)
    - late-window growth `<= 1.2x` (`0.80–1.00 s` vs `0.40–0.60 s`; also report `0.80–1.00 s` vs `0.25–0.30 s` and vs whole run; if `0.80–1.00 s < 0.001 %`, growth counts as none; also `0.80–1.00 s <= 0.1 %`).
    - Disk vs housing vs collector tank guard breakdown and per-0.1 s guard uses/step.
  - **Splash & wall limits:**
    - reaches `1.0 s`, ledger closes every step
    - excluded runaways `<= 1 %` (plus per-0.1 s count vs M1-085 trend)
    - solid-wall depth `<= 0.5 dp` (both window-excluded solid tank + disk + housing AND legacy `deepest()`)
    - clumps near disk (`>= 0.10 s` mean and last) `<= 5 %`
    - torque (mean `>= 0.10 s`) `>= 0.10 N m`
    - window oil `>= 1 mL`
    - dipped rim cover: report-only per proposed decision 0020
    - flow/level settling trend (0.1 s windows), elapsed time, and peak VRAM.

### Track B — Sump-shock isolation & 2 mm `first_term` check (Card 2, concurrent with Track A, ~1.35 h)

1. **4 mm sump-shock split (`0.15 s` each, `states = 30` i.e. 5 ms states, ~0.12 h total):**
   - `split_4mm_first_term`: M1-099 `splash_4mm_sym` + `density_follows_shift: "first_term"` ONLY (`density_reset_two_sided: false`).
   - `split_4mm_two_sided`: M1-099 `splash_4mm_sym` + `density_reset_two_sided: true`, `density_reset_interval_steps: 20` ONLY (`density_follows_shift: "none"`).
   - Report `10–50 ms` sump false pressure (mean/scatter), worst/last bath spread, guard uses (`0.00–0.05 s` and whole run), `ever_put_back`, torque, clumps, and excluded runaways vs M1-099 `splash_4mm_sym`.
2. **2 mm `first_term` isolated check (`0.30 s`, `states = 60` i.e. 5 ms states, saving `full.state` at `0.30 s`, ~1.2 h):**
   - **Gate:** run `splash_2mm_first_term` ONLY IF `split_4mm_first_term` shows no early sump shock:
     - `10–50 ms` bath false pressure scatter `< 150 Pa`, AND
     - `0.00–0.05 s` guard uses/step `< 0.005 %`.
     If `split_4mm_first_term` triggers the shock, skip `splash_2mm_first_term` and report why.
   - `splash_2mm_first_term`: `splash_2mm_sym` (`0.30 s`) + `density_follows_shift: "first_term"` ONLY (`density_reset_two_sided: false`).
   - Evaluate all 4 guard backstop limits (`0.25–0.30 s` vs `0.15–0.20 s`), all required splash limits, M1-084 check, bath spread, and bath false pressure vs `splash_2mm_sym`.

## Outcome table

| Track A (`splash_2mm_sym_1s`) | Track B (`4 mm split` + `splash_2mm_first_term`) | Verdict for M1-035 |
| --- | --- | --- |
| Passes bath spread `<= 2 %`, all 4 guard backstop limits, and all required splash/wall limits to `1.0 s` | Isolates shock cause; `splash_2mm_first_term` (if run) characterised | **`splash_2mm_sym` cleared for M1-035** at `1.0 s` (and M1-035 `--init-only` preflight verified) |
| Fails bath spread (`> 2 %`) between `0.30 s` and `1.0 s`, but passes guard & splash limits | `split_4mm_two_sided` causes the shock; `splash_2mm_first_term` passes all limits and improves bath spread | **`splash_2mm_sym` not cleared alone**; `first_term` alone is the clean candidate for a 1.0 s check |
| Fails a guard backstop limit or splash/wall limit by `1.0 s` | Any | **Not cleared for M1-035** — report failing metric, timing, and mechanism |

## Forecast (written before any GPU validation run)

- **Track A (`splash_2mm_sym_1s`):** `0.0–0.30 s` reproduces M1-100 `splash_2mm_sym` closely (`~0.0028 %/step`, `~0.65 %` bath spread, `0` runaways). Between `0.30 s` and `1.0 s`, guard uses/step stay well below `0.1 %` (`~0.003–0.005 %/step`), impulse stays `< 0.2 %`, and late-window growth (`0.80–1.00 s` vs `0.40–0.60 s`) stays `<= 1.2x`. Two tight checks over `1.0 s`: (1) distinct particles ever put back accumulates slowly with disk revolutions (forecast `~0.4–0.9 %`, near the `1.0 %` cap), and (2) bath spread may drift upward from `0.65 %` toward `1.5–2.5 %` as the sump develops, though `exact_wall_map` + symmetric shifting started lower than M1-081 (`0.65 %` vs `0.82 %`). Excluded runaways stay `<= 0.05 %` (`<< 1 %`), solid-wall depth `<= 0.25 dp`.
- **Track B (4 mm split):** `density_reset_two_sided` (`interval 20`) resets particles near the exact-wall-map boundary where fluid-only kernel support is incomplete (`sum_j V_j W_ij < 1` or asymmetric), creating the `10–50 ms` `-401 / 1300 Pa` sump shock and housing guard burst; `split_4mm_first_term` is shock-free (`10–50 ms` scatter `< 50 Pa`, `0.00–0.05 s` guard `< 0.001 %/step`) and passes the gate.
- **Track B (`splash_2mm_first_term`, `0.30 s`):** Passes all 4 guard backstop limits and all required splash limits, with bath spread `<= 0.5 %` (improving on `splash_2mm_sym`'s `0.649 %`) and `0` or near-zero excluded runaways.
- **Host M1-035 preflight:** All 4 cases (`base_3mm`, `base_2mm`, `base_1.5mm`, `housing_2mm`) pass `--init-only` cleanly.

## Notes added later

(none)

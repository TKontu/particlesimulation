# M1-093: does oil folded under the surface stay too thin?

LLM-built (R26/A23 executor), not expert-reviewed. Diagnosis only: nothing under `crates/` or `kernels/` was changed, no cure was built, and nothing is compared with a measurement. Rules: [RULES.md](RULES.md), committed at `e08f62d` before the two full runs and before any `noshift` state or any state past `0.252 s` was read.

## Answer

**By the rules: exists, large.** Thin oil folded under from the free surface exists without particle shifting, is as large as the thinning caused by shifting in this case, and stays locked in after the bath calms down.

- **Without shifting (`noshift`), folded surface oil stays 10.2 percentage points thinner than interior oil** in the calm bath (`1.50` to `2.00 s`): `12.11 %` (`surf`, 3 658 particles) against `1.90 %` (`never`, 3 029 particles). The smallest difference that counts is `0.81` pp.
- **Beside shifting, it is just as large:** shifting adds `9.17` pp to interior oil (`11.07 %` in `shift` against `1.90 %` in `noshift`, calm window) and `7.02` pp to all clean deep oil (`13.65 %` against `6.63 %`). The folded-surface excess without shifting (`10.21` pp) is `1.11` times the shifting effect on interior oil.
- **It drops after impact, then stops fading.** In `noshift`, the folded excess falls from `24.96` pp right after impact (`0.20` to `0.50 s`) to `10.21` pp in the calm window (fade ratio `0.41`). Once the bath is calm (`1.50` to `2.00 s`, RMS speed `0.12 m/s`), it hardly moves: `10.88` pp at `1.50 s`, `9.87` at `1.75 s`, `9.63` at `2.00 s`.
- **This is evenly thin oil, not trapped holes or clumping.** Trapped holes are counted apart and nearly vanish in the calm window (`0.046 mL` mean, `0.20 mL` max, 12 particles beside a hole). Clumping in `noshift` clean deep oil stays below `0.26 %` early and `0.02 %` late (limit `5 %`). A chance-point kernel-sum check agrees to within `0.3` pp at every tested time (`9.63` vs `9.61` pp at `2.00 s`).
- **Implication for M1-035:** curing shifting alone (M1-083) will remove the interior thinning (`~9` pp here), but wherever the splash folds surface oil into the bath, that folded oil will still carry its rest density down and stay thin.

seen: [summary.json](summary.json), [series.csv](series.csv), [reset_check.json](reset_check.json), [folded.png](folded.png).

![Left: density gap G against time for clean deep oil that was at the surface (red) and never at the surface (blue), with shifting off (solid) and on (dashed). Middle: folded-surface excess Delta_fold against time with noshift RMS oil speed. Right: mean pressure a two-sided density reset would set in noshift and the share flagged by Marrone et al. (2010)](folded.png)

## The numbers

Mean density gap `G = 100 * (ln(rho / rho0) - ln(S))` [%] in clean deep oil (at least `5` spacings from open air, `3` from walls, `4.5` from any trapped hole). Plus means particles sit further apart than the solver's carried density says.

| window | run | `surf` [%] | `never` [%] | `clean` [%] | `Delta_fold` [pp] (threshold) | trapped holes [mL] (max) | max clump [%] | RMS speed [m/s] |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **early** (`0.20–0.50 s`) | `noshift` | `25.53` | `0.57` | `4.01` | **`24.96`** (`1.25`) | `6.02` (`79.2`) | `0.26` | `0.59` |
| **early** (`0.20–0.50 s`) | `shift` | `11.24` | `7.74` | `8.48` | `3.51` (`2.46`) | `15.12` (`184.9`) | `0.00` | `0.57` |
| **late** (`1.50–2.00 s`) | `noshift` | **`12.11`** | **`1.90`** | `6.63` | **`10.21`** (`0.81`) | `0.05` (`0.20`) | `0.02` | `0.12` |
| **late** (`1.50–2.00 s`) | `shift` | `16.77` | `11.07` | `13.65` | `5.70` (`0.71`) | `0.07` (`0.24`) | `0.00` | `0.10` |

- **Shifting part (`shift` minus `noshift`):** on `never` oil, `+7.16` pp early (threshold `2.30`) and `+9.17` pp late (threshold `0.72`); on all clean deep oil, `+4.48` pp early and `+7.02` pp late.
- **Why `surf` dips early in `shift` then rises (`11.24 -> 16.77 %`):** shifting actively pulls particles into sparse pockets during the violent fold, reducing the peak early excess (`3.51` vs `24.96` pp), but then adds its own thinning everywhere as the bath sloshes and settles (`Delta_fold` rises from `3.51` to `5.70` pp).
- **Both runs finished cleanly to `2.0000 s`** (`146 667` steps, `dt = 1.3636e-5 s`, no stop, identical initial `state_0000.bin` and `walls.bin`).

## What a two-sided density reset would have to tell apart (stored states, no run)

A reset that also acts on thin oil (`rho = rho0 * S`, setting `p = rho0 * c0^2 * (S - 1)`) must tell three things apart:

1. **Open-air free surface** (outer layer and `2h` band beneath it): `S` is rightly `0.51` to `0.86` because air sits on one side. Resetting it would apply `-1.2` to `-4.4 MPa` of suction and pull the surface violently inward.
2. **Trapped holes** (air cavities closed inside the bath): `S` is `0.79` to `0.90` around the cavity (`-0.9` to `-1.9 MPa` if reset). A local detector cannot distinguish a cavity wall from open air; resetting it pulls the cavity shut, while sparing it leaves the cavity open.
3. **Evenly thin interior oil** (`deep_folded_surf` and `deep_never_surf`): no open air or cavity within `2h`, yet `S` is `0.85` to `0.89`. This is the oil the reset is meant to correct.

**Published rule:** Marrone et al. (2010), as restated in [arXiv 2611.41376](https://arxiv.org/abs/2611.41376) eqs. 19–22 and already implemented in this repository (M1-078, `surface_test` / `ps_surface_flags`): smallest eigenvalue `lambda` of the renormalisation matrix `M_i = sum_j V_j grad W_ij (x) (x_j - x_i)` (`lambda < 0.2` is surface, `lambda > 0.75` is interior, normal scan cone `H = 1.33 dp` in between), extended to the `2h` surface region.

Evaluated on our stored states ([reset_check.py](reset_check.py), [reset_check.json](reset_check.json)):

| group (`noshift`) | state | `n` | mean `S` | Marrone `2h` region [%] | mean reset `p` [kPa] | 5th pct reset `p` [kPa] | unflagged `n` (mean `p` [kPa]) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `open_surface` | `0.22 s` (peak hole) | `2 862` | `0.686` | `99.0` | `-2 780` | `-4 807` | `29` (`-2 331`) |
| `near_open_surface` | `0.22 s` | `2 322` | `0.854` | `98.5` | `-1 291` | `-3 364` | `35` (`-2 304`) |
| `hole_surface` | `0.22 s` (`0.94 mL`) | `132` | `0.876` | `62.1` | `-1 098` | `-2 855` | `50` (`-1 112`) |
| `open_surface` | `1.75 s` (calm) | `1 217` | `0.696` | `100.0` | `-2 689` | `-4 022` | `0` |
| `deep_folded_surf` | `1.75 s` | `3 480` | `0.891` | **`0.0`** | **`-966`** | `-1 890` | `3 480` (`-966`) |
| `deep_never_surf` | `1.75 s` | `2 955` | `0.981` | **`0.0`** | **`-166`** | `-557` | `2 955` (`-166`) |

- **Separation of deep thin oil vs open air works cleanly in calm flow** (`0.0 %` of deep oil flagged, `100.0 %` of open surface flagged in `noshift` at `1.75 s`). During violent splash (`0.22 s`), `1.0` to `1.5 %` of open-surface and near-surface particles slip past the `2h` region and would receive `-2.3 MPa` if reset.
- **Large cavities look like free surfaces to Marrone:** at peak hole in `shift` (`0.075 s`, `18.5 mL`), `98.7 %` of `hole_surface` is flagged in the `2h` region (`76.3 %` as surface itself); on the smaller `0.94 mL` cavity in `noshift` (`0.22 s`), `62.1 %` is flagged and `50` particles are left unflagged at `-1.11 MPa`.
- **Pressure set by a two-sided reset:** on an already-thin bath (`1.75 s`), `-966 kPa` mean on `noshift` folded deep oil (`-1.34 MPa` in `shift`) against `+339 Pa` carried hydrostatic pressure — far below the `-100 kPa` tensile floor. As in M1-090, any two-sided reset would have to run from `t = 0` so the gap never grows to `10 %`, and even then, the first interior step after a surface particle folds under sets `-88.5 kPa` per `1 %` of thinness at `c0 = 100 m/s` (hitting `-100 kPa` whenever `S < 0.989`).

## Premises, forecast, limits and cost

- **Premises:** both true ([premise.json](premise.json)), checked before `RULES.md`.
- **Forecast vs actual:** right on the verdict (`exists, large`) and on `noshift` completing without stopping; underestimated the calm-window folded excess (`10.2` pp vs forecast `2–6` pp) and overestimated `noshift` clumping (`0.02–0.26 %` vs forecast `1–5 %`).
- **Limits:** one run per setting, 4 mm spacing only, one violent falling-cube geometry (chosen to fold a large surface sample, so the ratio of folded-to-shifted oil here is specific to this geometry and not directly the splash ratio). No cure was run; the reset pressures are single-state evaluations on states that evolved without a reset.
- **Cost:** `0.73` device hours for the two full 2.0 s runs on shared RTX A2000 cards (`shift` `0.435 h`, `noshift` `0.295 h`), plus `0.22 h` for the earlier short premise runs (`0.95 h` total, limit `3.0 h`).

## Raw data, not in git

Case files, run records, wall positions and all 401 saved states per run: names and SHA-256 in [raw_sha256.txt](raw_sha256.txt) (808 files, kept in the round's raw output folder; [RAW_OUTPUTS.md](../../RAW_OUTPUTS.md)). Base case read: `both_2mm.json` of M1-073, SHA-256 `cccc72b1567045286a7244b2bcd18d88fd870d106a48c1c87ddac957badfcd6d`.

## Reproduce

```sh
# CASE_SRC: both_2mm.json of M1-073; RAW: raw output folder outside git
(cd validation/runs/M1-093/fall && cargo build --release)
python3 validation/runs/M1-093/make_cases.py CASE_SRC 0.004 RAW/cases
# each under a gq lease on an RTX A2000:
./validation/runs/M1-093/run.sh BIN RAW/cases/shift.json RAW/shift e08f62d
./validation/runs/M1-093/run.sh BIN RAW/cases/noshift.json RAW/noshift e08f62d
# host analysis (under gq cpu:4):
./validation/runs/M1-093/read.sh RAW/shift RAW/noshift validation/runs/M1-093
```

The full host analysis (`analyse.py`, `reset_check.py`, `plot.py`) was run twice from the raw data, with byte-for-byte identical `summary.json`, `series.csv`, `reset_check.json` and `folded.png`.

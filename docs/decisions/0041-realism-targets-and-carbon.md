# Decision 0041: Measurable realism/precision scorecard & two bounded `gemini-4-carbon-high` checkpoints (`realism-targets-carbon`)

- **Date:** 2026-12-26
- **Status:** Accepted by operator ruling `realism-targets-carbon` (`2026-12-26T10:38Z`, supervised round 87; `.agent-runs/loop-manager/ruling-realism-targets-and-carbon.md`)
- **Written down by:** R26 planner (LLM-built, not expert-reviewed)
- **Builds on:** [Decision 0036](0036-burn-down-mode.md) (`burn-down-mode`), [Decision 0037](0037-downstream-plan-post-fzg.md) (Bounded post-FZG downstream plan), and proposed [Decision 0040](https://github.com/TKontu/particlesimulation/pull/463) (`mn12-helical-gear`)

## Context

Following `M1-127` Wave 2A (`PR #461`, where `C1_shift + C3a` lifted `diag_wheel_only OP-11` wheel drag `+129.5%` to `71.62 W` = `80.7%` of Liu CFD at `+1.3%` speed cost, while `OP-12` high-speed trough evacuation and pinion share `f_1 = 0.45–0.46` remained open) and queueing `M1-128` (`Mn12` helical protuberance gears), the operator established an explicit 3-tier realism/precision scorecard and authorized two bounded advisory `gemini-4-carbon-high` checkpoints.

## Ruling

Operator instruction via `loop-manager-particlesimulation` (ref `realism-targets-carbon`, `2026-12-26T10:38Z`):

### 1. Ambitious, Measurable Realism & Precision Targets (`M1-127` & Validation Scorecard)

Do not settle for `-40% / -57%` high-speed errors or lucky total-power cancellation if a clean, fast physics closure can do better. Score realism across three measurable tiers **without losing `~0.24 GPU-h/s` class performance**:

- **Tier 1 — Quantitative Churning Power & Component Split (FZG C-PT `1.0 mm`, Liu et al. 2018 Fig. 7):**
  - All three speeds (`OP-10` `10.5 m/s`, `OP-11` `15.7 m/s`, `OP-12` `20.0 m/s`) within **`±1 SD`** of experiment (or **`|err| <= 20%`** on `OP-11` & `OP-12`), preserving strict monotonic scaling.
  - **Pinion power share ($f_1$):** bring down from `39–44%` toward **`<= 25–30%`** (Liu CFD `13–23%`) so total power is right for the right physical reason.
- **Tier 2 — Oil Transport & Thin-Sheet / Splash Flow (`M1-035` Leprince + FZG `OP-03`):**
  - Stop the unphysical linear flow collapse with `dp` (`108 -> 70 -> 35 mL/s`); push `1.0 mm` collector flow toward measured `177.5 ± 14.2 mL/s` (stretch: within `±30%` and converging rather than dropping with finer `dp`).
- **Tier 3 — Conservation, Convergence & Speed Floor (hard gates on every candidate):**
  - `0` housing leaks, `0` unphysical particle loss, axial guard torque share **`<= 1.0%`** of physical torque.
  - Resolution convergence: `1.5 mm -> 1.0 mm` drift trending toward **`<= 15%`**.
  - Performance floor: `mixed_2mm` throughput **`<= 0.26 GPU-h/s`** (~45–50× over default) and all **39** `small_set` checks pass with `0` regressions.

### 2. Two Authorized Bounded Advisory `gemini-4-carbon-high` Checkpoints

Both checkpoints remain **advisory-only** (1-line keystone justification recorded; default Neon agents implement and run):

1. **Checkpoint 1 — Post-`M1-127` Wave 3 (`A149`/`A150`) physics evaluation & plan:** once Wave 3 reports `1.5 mm` `OP-10/11/12` + `C5` results, run one bounded `gemini-4-carbon-high` evaluation against Tier 1–3 targets to decide whether `C1_shift + C3a (+ C5)` is ready for `1.0 mm` FZG validation OR whether one cheap, fast physics closure (e.g., ambient-pressure/entrainment/air-drag surrogate) can close the remaining high-speed `OP-12` & pinion-share gap without breaking `<= 0.26 GPU-h/s`.
2. **Checkpoint 2 — Pre-`M1-128` (`Mn12` helical protuberance + VG 320) design review:** before launching `M1-128` GPU runs, run one bounded `gemini-4-carbon-high` design review of the 3D helical protuberance SDF, exact meshing phase clearance, axial thrust under `wall_map_pinch_relief`, and `dp`/VRAM sizing (`845 mm` wheel × `280 mm` width).

### 3. Guardrails

- **Do NOT interrupt** in-flight Wave 3 lanes (`R26/A149`, `R26/A150`).
- Keep `burn-down-mode` ([Decision 0036](0036-burn-down-mode.md)) and `no-halt-for-operator-rulings` in force: if a Tier 1/2 stretch target proves unreachable within single-phase WCSPH without a multi-week two-phase rewrite, document the exact measured ceiling honestly and close `M1-127` cleanly rather than looping endlessly.

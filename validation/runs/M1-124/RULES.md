# M1-124 — Pre-Committed Validation Rules

> [!IMPORTANT]
> **STATUS: DRAFT — READY TO FREEZE (before `M1-124` GPU execution, after `M1-123` closes).**
> Do not start `M1-124` GPU execution until `M1-123` is merged on `main`, `geometry_basis` is confirmed (`standing_defaults_m1_113` vs operator-supplied `target-casing-srb-dims`), this status banner is updated to `FROZEN`, and the frozen file is committed before the first GPU lease.

**Authorship & basis:** LLM-built (R26/A135), not expert-reviewed.
**Backlog item:** [M1-124](../../../backlog/items/M1-124.md) (Phase B item #2 of 4; proposed Decision 0037 Engineering Quality Bar & Decision 0036 burn-down mode).
**Architecture & budget companions:** [DESIGN_PLAN.md](DESIGN_PLAN.md), [RUNPLAN.md](RUNPLAN.md), [preflight_budget.json](preflight_budget.json).
**Verification harness:** [verify_m1_124.py](verify_m1_124.py) (unit-tested offline in [test_m1_124.py](test_m1_124.py)).

---

## 1. Standing-Default vs Operator-Supplied Geometry Disclosure

`docs/reference/CASING.png` is un-dimensioned. Unless the operator supplies CAD or explicit dimensions (`target-casing-srb-dims`) before freeze, `M1-124` runs with `geometry_basis = "standing_defaults_m1_113"` from [validation/data/target_casing_srb/baseline_params.csv](../../data/target_casing_srb/baseline_params.csv):

- **SRB:** ISO 15 `22220` (`d = 100 mm`, `D = 180 mm`, `B = 46 mm`, `alpha = 10°`, `Z_r = 18/row`, `72` rollers across both bearings, `D_w = 19 mm`, `L_w = 16 mm`).
- **Casing interior:** `420 × 440 × 260 mm`, central gear `d_a = 330 mm` / `b = 65 mm`.
- **Operating point & fluid:** `1000 rpm`, fixed supply `IN_L = 2.0 L/min` + `IN_R = 2.0 L/min` (`4.0 L/min` total), DN25 gravity drain `OUT` (`d_out = 25 mm`, `y_out_inv = 10 mm`), `h_oil_init = 90 mm`, flooding limit `h_oil_max = 180 mm`, ISO VG 100 oil (`864 kg/m³`, `95 mm²/s`).

If the operator supplies dimensions before freeze, update `baseline_params.csv` (or the case manifest) and set `geometry_basis = "operator_supplied"`. Every `result.json` and `SUMMARY.md` MUST explicitly report `geometry_basis`.

---

## 2. Mandatory Acceptance Gates (All 8 Required for `pass_m1_124`)

A candidate `M1-124` revision achieves **`verdict = pass_m1_124`** if and only if **all 8 gates** below pass. Any missing field, `NaN`/`Inf`, or skipped gate evaluates as `FAIL` (zero silent fallbacks).

| Gate | Name | Exact Pre-Committed Limit / Requirement | Verification Command / Source |
| --- | --- | --- | --- |
| **Gate 1** | Host, Licence & Lint Hygiene | `cargo test --workspace` PASS (`0` failures); `cargo deny --locked check licenses` PASS; `0` compiler/clippy warnings. | CPU-only `gq run -c cpu:4` |
| **Gate 2** | CUDA `sm_86` Register & Spill | `0 B` spill stores and `0 B` spill loads across **all** active/modified `.ptx` kernels under `ptxas -v --gpu-name=sm_86`. | CPU-only `ptxas -v --gpu-name=sm_86` |
| **Gate 3** | Targeted GPU Unit/Integration Tests | `cargo test --workspace --features gpu` PASS (`0` failures, `0` skipped regressions), explicitly covering: `>64` instanced bodies, compound roller pure-rolling kinematics (`< 1e-12 m/s` slip residual), multi-inlet/outlet `MassLedger` conservation, checkpoint/resume bit-identity, and sparse casing wall-map containment. | `gq run -c gpu.a2000` |
| **Gate 4** | Tier A — Isolated Single ISO `22220` SRB (`1.0 mm`) | Runs on one RTX A2000 12 GB (`gq run -c gpu.a2000`): `acceptance.pass == true`, `ledger_closes_every_step == true`, `housing_inside == 0`, `runaways_pct <= 1.0%`, `peak_vram_mib <= 12,288 MiB`, positive W33 inflow (`w33_inflow_l_min > 0`) splitting into measured inboard + drain return flows (`inboard_return_l_min + drain_return_l_min > 0`). | `gq run -c gpu.a2000` (Tier A case) |
| **Gate 5** | Tier B — Full Target 3D Casing (`CASING.png`, `1.5–2.0 mm`) | Runs on one RTX A2000 12 GB (`gq run -c gpu.a2000`): `acceptance.pass == true`, `ledger_closes_every_step == true`, `housing_inside == 0`, `runaways_pct <= 1.0%`, `peak_vram_mib <= 12,288 MiB`, explicit hold-up vs time and inflow/outflow balance curve recorded. | `gq run -c gpu.a2000` (Tier B case) |
| **Gate 6** | Steady-State Hold-Up & Non-Flooding (Decision 0006) | Over the declared steady evaluation window: `|Q_out - Q_in_total| / Q_in_total <= 0.10` (`<= 10%`), `h_oil_max_observed <= h_oil_max`, `flooding_flagged == false`, and monotonic/bounded hold-up drift (`holdup_drift_bounded == true`). | `verify_m1_124.py --evaluate` |
| **Gate 7** | Provenance Conservation (`source_id`) | Exact `0`-particle accounting closure across `initial_sump`, `in_l`, `in_r`: `sum(drained_by_source) + sum(active_by_source) == initial_sump + emitted_IN_L + emitted_IN_R - excluded`, with per-source non-negativity and `active[s] + drained[s] <= supplied[s]`. | `verify_m1_124.py --evaluate` |
| **Gate 8** | Auditability, Standing-Default Disclosure & Visuals | Deterministic `validation/runs/M1-124/result.json` + `SUMMARY.md`, explicit `geometry_basis` flag (`standing_defaults_m1_113` or `operator_supplied`), SHA-256 manifest of every raw output `> 100 kB` under `/work/particlesimulation-data/validation/runs/M1-124/`, and inline axial `r–z` + radial `x–y` 2D particle slices via `scripts/render_2d_slices.py` (zero worktree path leaks). | `verify_m1_124.py --evaluate` + `scripts/render_2d_slices.py` |

---

## 3. Verdict & Raw-Output Hygiene

- **`pass_m1_124`:** All 8 gates evaluate to `passed == true`.
- **`fail_m1_124`:** Any gate fails or has missing/non-finite inputs; `result.json` itemizes every failing gate and reason.
- **Raw outputs (`validation/RAW_OUTPUTS.md`):** No file `> 100 kB` may be committed into git. All raw checkpoints, state dumps, and probe logs `> 100 kB` live under `/work/particlesimulation-data/validation/runs/M1-124/` and are hashed (SHA-256) into `validation/runs/M1-124/result.json`.

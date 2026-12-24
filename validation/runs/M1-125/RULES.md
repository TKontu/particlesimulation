# M1-125 — Pre-Committed Validation Rules

> [!IMPORTANT]
> **STATUS: DRAFT — READY TO FREEZE (before `M1-125` GPU execution, after `M1-124` closes).**
> Do not start `M1-125` GPU execution until `M1-124` is merged and reconciled on `main`, this status banner is updated to `FROZEN`, and the frozen file is committed before the first GPU lease.

**Authorship & basis:** LLM-built (R26/A136), not expert-reviewed.
**Backlog item:** [M1-125](../../../backlog/items/M1-125.md) (Phase B item #3 of 4; proposed Decision 0037 Engineering Quality Bar & Decision 0036 burn-down mode; [M1-075](../../../backlog/items/M1-075.md) non-proprietary data hygiene).
**Architecture & preflight companions:** [DESIGN_PLAN.md](DESIGN_PLAN.md), [RUNPLAN.md](RUNPLAN.md), [oil_presets_preflight.json](oil_presets_preflight.json).
**Verification harness:** [verify_m1_125.py](verify_m1_125.py) (unit-tested offline in [test_m1_125.py](test_m1_125.py)).

---

## 1. M1-075 Non-Proprietary Reference Basis

All built-in oil presets (`ISO_VG_32`, `ISO_VG_46`, `ISO_VG_68`, `ISO_VG_100`, `FVA3`) use strictly non-proprietary ISO 3448 midpoint kinematic viscosities and standard FVA3 reference midpoint parameters (`0` copyrighted vendor datasheet tables). Every `result.json` and `SUMMARY.md` MUST declare `m1_075_non_proprietary_verified == true`.

---

## 2. Mandatory Acceptance Gates (All 8 Required for `pass_m1_125`)

A candidate `M1-125` revision achieves **`verdict = pass_m1_125`** if and only if **all 8 gates** below pass. Any missing field, `NaN`/`Inf`, or skipped gate evaluates as `FAIL` (zero silent fallbacks).

| Gate | Name | Exact Pre-Committed Limit / Requirement | Verification Command / Source |
| --- | --- | --- | --- |
| **Gate 1** | Host, Licence & Lint Hygiene | `cargo test --workspace` PASS (`0` failures); `cargo deny --locked check licenses` PASS; `0` compiler/clippy warnings. | CPU-only `gq run -c cpu:4` |
| **Gate 2** | CUDA `sm_86` Register & Spill | `0 B` spill stores and `0 B` spill loads across **all** active/modified `.ptx` kernels under `ptxas -v --gpu-name=sm_86`. | CPU-only `ptxas -v --gpu-name=sm_86` |
| **Gate 3** | Oil Viscosity–Temperature Library Verification | Walther (ASTM D341) & VFT reproduce reference `40 °C` / `100 °C` anchor viscosities within `<= 1.0%` across `ISO_VG_32`, `ISO_VG_46`, `ISO_VG_68`, `ISO_VG_100`, and `FVA3`; strictly monotone `nu(T_lo) > nu(T_hi)` across `[20, 40, 60, 80, 100] °C`; out-of-range / `T <= T0` / `NaN` / `Inf` inputs rejected loudly; realized `(temperature_k, rho_kg_m3, nu_m2_s, mu_pa_s, model)` recorded in `run_record.json`. | Host unit tests + `verify_m1_125.py --evaluate` |
| **Gate 4** | Bearing Hold-Up ODE, Mass Conservation & Checkpoint Parity | Per-step bearing + global `MassLedger` closure `<= 1e-12 kg` and `0`-particle integer discrepancy; analytic constant-feed ODE steady-state hold-up match `<= 2.0%`; saturation bound `0 <= V_h <= V_max + m_p/rho`; bit-identical checkpoint/resume parity (`0 ULP` float diff, `0` counter diff) across mid-run restart. | Host + GPU unit tests + `verify_m1_125.py --evaluate` |
| **Gate 5** | Targeted GPU Unit/Integration Tests | `cargo test --workspace --features gpu` PASS (`0` failures, `0` skipped regressions), explicitly covering bearing absorption/emission conservation, checkpoint restart parity, and `oil` material initialization on GPU. | `gq run -c gpu.a2000` |
| **Gate 6** | Wired Target-Casing Bearing Hold-Up GPU Run | Runs on one RTX A2000 12 GB (`gq run -c gpu.a2000`): `acceptance.pass == true`, `ledger_closes_every_step == true`, `housing_inside == 0`, `runaways_pct <= 1.0%`, `peak_vram_mib <= 12,288 MiB`, non-zero steady bearing hold-up (`steady_holdup_m3 > 0`), and steady bearing inflow/outflow balance `|Q_in_b - Q_out_b| / Q_in_b <= 0.10` (`<= 10%`). | `gq run -c gpu.a2000` (wired casing) |
| **Gate 7** | Oil Temperature–Viscosity Sensitivity Pair (`40 °C` vs `80 °C`) | Both `40 °C` and `80 °C` runs complete cleanly on RTX A2000 (`acceptance.pass == true`, `ledger_closes_every_step == true`, `housing_inside == 0`, `runaways_pct <= 1.0%`, `peak_vram_mib <= 12,288 MiB`); realized `nu(40 °C) > nu(80 °C)` matches Walther D341 curve within `<= 0.1%`; exhibits physically consistent, measurable sensitivity (lower viscous drag / faster drainage or lower bearing hold-up at `80 °C` vs `40 °C`, with exact deltas reported). | `gq run -c gpu.a2000` (`40 °C` + `80 °C` pair) |
| **Gate 8** | Auditability, M1-075 Cleanliness & Visuals | Deterministic `validation/runs/M1-125/result.json` + `SUMMARY.md`, `m1_075_non_proprietary_verified == true`, SHA-256 manifest of every raw output `> 100 kB` under `/work/particlesimulation-data/validation/runs/M1-125/`, and inline 2D particle figures for `40 °C` vs `80 °C` via `scripts/render_2d_slices.py` (zero worktree path leaks). | `verify_m1_125.py --evaluate` + `scripts/render_2d_slices.py` |

---

## 3. Verdict & Raw-Output Hygiene

- **`pass_m1_125`:** All 8 gates evaluate to `passed == true`.
- **`fail_m1_125`:** Any gate fails or has missing/non-finite inputs; `result.json` itemizes every failing gate and reason.
- **Raw outputs (`validation/RAW_OUTPUTS.md`):** No file `> 100 kB` may be committed into git. All raw checkpoints, state dumps, and probe logs `> 100 kB` live under `/work/particlesimulation-data/validation/runs/M1-125/` and are hashed (SHA-256) into `validation/runs/M1-125/result.json`.

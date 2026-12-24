# M1-123 — Pre-Committed Validation Rules

> [!IMPORTANT]
> **STATUS: DRAFT — READY TO FREEZE (before `M1-123` GPU execution, once `M1-035` R26/A133 baseline slot is filled).**
> Do not start `M1-123` GPU verification until Gate 7 (`M1-035` splash-collector parity slot) is populated from `R26/A133` `summary.json`, this header is updated to `FROZEN`, and the frozen file is committed prior to the first GPU lease.

**Authorship & basis:** LLM-built (R26/A134), not expert-reviewed.
**Backlog item:** [M1-123](../../../backlog/items/M1-123.md) (Phase B item #1 of 4; proposed Decision 0037 Engineering Quality Bar & Decision 0036 burn-down mode).
**Baselines:**
- Speed & small-set baseline: [validation/runs/M1-115/cuda_floor_closeout/SUMMARY.md](../M1-115/cuda_floor_closeout/SUMMARY.md) (`0.22601 GPU-h/s`, `39` passing checks, `0` `fails, new`, `0` new early stops).
- FZG C-PT baseline: [validation/runs/M1-122/SUMMARY.md](../M1-122/SUMMARY.md) (`op11_2mm = 52.22 W`, `op11_15mm = 68.89 W`, `9/9` frozen [M1-036/RULES.md](../M1-036/RULES.md) health gates).
- Block-sparse exact-wall-map baseline: [validation/runs/M1-116/phase1/SUMMARY.md](../M1-116/phase1/SUMMARY.md) (`0 ULP` dense-vs-sparse parity, `2.42–4.60x` compression).
- Verification harness: [verify_m1_123.py](verify_m1_123.py) (unit-tested in [test_m1_123.py](test_m1_123.py)).

---

## 1. Mandatory Acceptance Gates (All 8 Required for `pass_m1_123`)

A candidate `M1-123` revision achieves **`verdict = pass_m1_123`** if and only if **all 8 gates** below pass on the exact promoted default solver stack (with **zero** `--with` flag soup). Any gate failure produces **`verdict = fail_m1_123`** with itemized failing gates.

| Gate | Name | Exact Pre-Committed Limit / Requirement | Verification Command / Source |
| --- | --- | --- | --- |
| **Gate 1** | Host, Licence & Lint Hygiene | `cargo test --workspace` PASS (`0` failures); `cargo clippy --workspace --all-targets -- -D warnings` `0` warnings; `cargo deny --locked check licenses` PASS; `audit_flags.py --check` PASS (updated for promoted/retired `WcsphParams`). | CPU-only `gq run -c cpu:4` |
| **Gate 2** | CUDA `sm_86` Register & Spill | `0 B` stack frame, `0 B` spill stores, `0 B` spill loads across **every** active compiled `.ptx` kernel under `ptxas -v --gpu-name=sm_86`. | `verify_m1_123.py --check-ptx-spill <target_out> --run-ptxas` |
| **Gate 3** | Full GPU Test Suite | `cargo test --workspace --features gpu` PASS with `0` failures and `0` skipped regressions. | `gq run -c gpu.a2000` |
| **Gate 4** | Warm-Card Speed (`mixed_2mm`) | Default stack (zero `--with` overrides) on RTX A2000 12 GB: `gpu_h_per_s <= 0.2500`, repeat noise `<= 2.0%`, `|Δtorque| <= 0.10%` vs `M1-115` `cuda-floor-030` baseline, peak `VRAM <= 1,200 MiB`, `ledger_closes == true`. | `gq run -c gpu.a2000` (`mixed_2mm` warm-card) |
| **Gate 5** | Small-Case Set (`run.py full`) | Default stack on RTX A2000 12 GB: `passing_checks >= 39` (`passes + passes, was failing >= 39`), `fails_new == 0`, `new_early_stops == 0`, `ring_2mm == "3/3"`, `tank_h40 == "3/3"`, `rest_edges_4mm == true`. | `validation/metrics/small_set/run.py full` |
| **Gate 6** | `M1-036` FZG C-PT Parity | Default stack on `op11_2mm` and `op11_15mm`: both pass `9/9` frozen [M1-036/RULES.md](../M1-036/RULES.md) health gates (`guard_impulse_ratio <= 5.0%`, `deep_inside == 0`, `housing_inside == 0`, `runaways == 0`) AND match `M1-122` steady churning power within `|ΔP_total| <= 2.0%` (`op11_2mm`: `52.22 W ± 2.0%` -> `[51.18, 53.26] W`; `op11_15mm`: `68.89 W ± 2.0%` -> `[67.51, 70.27] W`). | `gq run -c gpu.a2000` + `validation/runs/M1-036/analyse.py` |
| **Gate 7** | `M1-035` Splash-Collector Parity | **`TBD — lock from R26/A133 M1-035 base_1mm summary.json before freezing RULES.md`** for `base_2mm` (`3.0 s` or `0.30 s` paired parity check: drained/collected oil volume parity, `ledger_closes == true`, `deep_inside == 0`, `acceptance.pass == true`). | `gq run -c gpu.a2000` |
| **Gate 8** | Auditability & Visuals | Deterministic `validation/runs/M1-123/result.json`, `SUMMARY.md`, Decision 0038 record opened/linked, SHA-256 manifest covering every raw output file `> 100 kB` under `/work/particlesimulation-data/validation/runs/M1-123/`, and inline 2D spatial particle slices via `scripts/render_2d_slices.py`. | `verify_m1_123.py --evaluate` + `scripts/render_2d_slices.py` |

---

## 2. Decision Record & Flag-Audit Coupling

1. **Decision 0038:** During `M1-123` execution, open an operator-owned Decision 0038 PR enumerating the exact promoted defaults (`PROMOTE_DEFAULT`), collapsed switches (`MERGE_DUPLICATE`), and retired flags (`RETIRE_DEAD`) derived from [AUDIT.md](AUDIT.md).
2. **No silent fallbacks:** Any missing metric, non-finite number, or skipped required gate evaluates as `FAIL`, never `PASS`.
3. **Raw output hygiene:** No file `> 100 kB` may be committed into git. All raw simulation records, `.bin` state dumps, and `ptxas` logs `> 100 kB` live under `/work/particlesimulation-data/validation/runs/M1-123/` and are hashed (SHA-256) into `validation/runs/M1-123/result.json`.

---

## 3. Verdict Rules (Implemented in `verify_m1_123.py`)

- **`pass_m1_123`:** Gates 1–8 all evaluate to `passed == true` (and Gate 7 is locked, not `TBD`).
- **`fail_m1_123`:** One or more of Gates 1–8 fail or are missing/unlocked; `result.json` lists every failing gate ID and exact observed vs required threshold.

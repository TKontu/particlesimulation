# M1-126 — Pre-Committed Validation Rules

> [!IMPORTANT]
> **STATUS: DRAFT — READY TO FREEZE (before `M1-126` GPU execution, after `M1-125` closes).**
> Do not start `M1-126` GPU execution until `M1-125` is merged and reconciled on `main`, this status banner is updated to `FROZEN`, and the frozen file is committed before the first GPU lease.

**Authorship & basis:** LLM-built (R26/A138), not expert-reviewed.
**Backlog item:** [M1-126](../../../backlog/items/M1-126.md) (Phase B item #4 of 4 — final item of the bounded Phase B delivery milestone; proposed Decision 0037 Engineering Quality Bar & Decision 0036 burn-down mode; [M1-075](../../../backlog/items/M1-075.md) non-proprietary CAD/data hygiene).
**Architecture & preflight companions:** [DESIGN_PLAN.md](DESIGN_PLAN.md), [RUNPLAN.md](RUNPLAN.md), [workflow_preflight.json](workflow_preflight.json).
**Verification harness:** [verify_m1_126.py](verify_m1_126.py) (unit-tested offline in [test_m1_126.py](test_m1_126.py)).

---

## 1. M1-075 Non-Proprietary CAD & Data Basis

The end-to-end STL smoke fixture (simplified enclosed rectangular housing + rotating cylindrical rotor) is synthetically generated from first-principles geometry (`0` copyrighted or proprietary CAD models, papers, or vendor files). Every `result.json` and `SUMMARY.md` MUST declare `m1_075_non_proprietary_verified == true`.

---

## 2. Mandatory Acceptance Gates (All 8 Required for `pass_m1_126`)

A candidate `M1-126` revision achieves **`verdict = pass_m1_126`** if and only if **all 8 gates** below pass. Any missing field, `NaN`/`Inf`, worktree path leak, or skipped gate evaluates as `FAIL` (zero silent fallbacks).

| Gate | Name | Exact Pre-Committed Limit / Requirement | Verification Command / Source |
| --- | --- | --- | --- |
| **Gate 1** | Host, Licence & Lint Hygiene | `cargo test --workspace` PASS (`0` failures); `cargo deny --locked check licenses` PASS; `0` compiler/clippy warnings. | CPU-only `gq run -c cpu:4` |
| **Gate 2** | STL/CAD Intake & Validation | Binary & ASCII watertight STL intake normalizes `m`/`mm`/`cm`/`in` → SI metres cleanly, computes exact volume/area/bounds (`rel_volume_err <= 1e-9`), and loudly rejects open-edge, non-manifold, degenerate (`area_m2 <= 1e-18`), inverted-normal, `NaN`/`Inf`, and missing/unknown-unit inputs. | Host unit tests + `verify_m1_126.py --evaluate` |
| **Gate 3** | Cryptographic Provenance Chain & Audit | `run_record.json` / `provenance_manifest.json` (`schema_version = "1.0"`) records exact `git_sha` (`git_dirty == false` for release), canonical `case_sha256`, input STL SHA-256s, explicit `precision_boundaries` manifest, hardware telemetry, seeds/determinism metadata, and output SHA-256s; automated `audit` passes with `0` mismatches, `0` worktree path leaks, and fails loudly on 1-byte tamper. | `particlesimulation audit` + `verify_m1_126.py --evaluate` |
| **Gate 4** | ParaView VTU/VTP/PVD Export Round-Trip | Exported `.vtu`, `.vtp`, and `.pvd` files parse cleanly as valid VTK XML with exact particle count (`n_vtu == n_state`), exact bounding-box / velocity / density / pressure field bounds (`<= 1e-6` relative tolerance for FP32 or `0` diff for FP64), SI unit metadata (`units == "SI"`), and valid repo-relative `.pvd` timestep references. | Host/Python round-trip tests + `verify_m1_126.py --evaluate` |
| **Gate 5** | Summary Report & End-to-End Documentation | Deterministic summary report (`report.md`) renders key engineering metrics, ledger/health verification table, 2D particle slices, and complete provenance block; `docs/cad-to-case-workflow.md` exists and is linked from top-level `README.md`. | `verify_m1_126.py --evaluate` |
| **Gate 6** | End-to-End GPU Smoke Run on RTX A2000 | Generated/bundled watertight STL fixture runs full pipeline (`intake -> hashed case -> RTX A2000 GPU run via gq run -c gpu.a2000 -> VTU/VTP/PVD export -> report -> audit`) with `acceptance.pass == true`, `ledger_closes_every_step == true`, `housing_inside == 0`, `peak_vram_mib <= 12,288 MiB`. | `gq run -c gpu.a2000` (STL smoke fixture) |
| **Gate 7** | Fresh-Checkout Repeatability | Repeating the exact `intake -> case -> export -> audit` pipeline reproduces the canonical `case_sha256`, input STL SHA-256, and provenance chain structure identically (`case_hash_identical == true`, `input_stl_hash_identical == true`, `vtk_particle_counts_identical == true`). | CPU + GPU repeat check + `verify_m1_126.py --evaluate` |
| **Gate 8** | Auditability, M1-075 Cleanliness & Visuals | Deterministic `validation/runs/M1-126/result.json` + `SUMMARY.md`, `m1_075_non_proprietary_verified == true`, SHA-256 manifest of every raw output `> 100 kB` under `/work/particlesimulation-data/validation/runs/M1-126/`, and inline 2D particle figures via `scripts/render_2d_slices.py` (zero worktree path leaks). | `verify_m1_126.py --evaluate` + `scripts/render_2d_slices.py` |

---

## 3. Verdict & Raw-Output Hygiene

- **`pass_m1_126`:** All 8 gates evaluate to `passed == true`.
- **`fail_m1_126`:** Any gate fails or has missing/non-finite inputs or path leaks; `result.json` itemizes every failing gate and reason.
- **Raw outputs (`validation/RAW_OUTPUTS.md`):** No file `> 100 kB` may be committed into git. All raw `state_*.bin` snapshots, checkpoints, `.vtu`/`.vtp` frames, and full logs `> 100 kB` live under `/work/particlesimulation-data/validation/runs/M1-126/` and are hashed (SHA-256) into `validation/runs/M1-126/result.json`.

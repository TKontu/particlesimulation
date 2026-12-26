# M1-128 — Pre-Committed Validation Rules

> [!IMPORTANT]
> **STATUS: DRAFT — READY TO FREEZE (after `M1-126` and Carbon High Checkpoint 2).**
> Do not start `M1-128` GPU execution until `M1-126` is merged and reconciled on `main`, the advisory `gemini-4-carbon-high` Checkpoint 2 review (per proposed Decision 0041) is recorded, this status banner is updated to `FROZEN`, and the frozen file is committed prior to the first GPU lease.

**Authorship & basis:** LLM-built (R26/A153), not expert-reviewed.
**Backlog item:** [M1-128](../../../backlog/items/M1-128.md) (Phase B item #6 directly after [M1-126](../../../backlog/items/M1-126.md); operator rulings `mn12-helical-gear`, `mn12-rack-envelope`, `mn12-true-protuberance` [proposed Decision 0040 PR #463] and `realism-targets-carbon` [proposed Decision 0041 PR #465]; [Decision 0036](../../../docs/decisions/0036-burn-down-mode.md) burn-down mode; [M1-075](../../../backlog/items/M1-075.md) non-proprietary CAD/data hygiene).
**Companions:** [DESIGN_PLAN.md](DESIGN_PLAN.md), [RUNPLAN.md](RUNPLAN.md), [preflight.json](preflight.json), [mn12_geometry_check.png](mn12_geometry_check.png).

---

## 1. M1-075 Non-Proprietary CAD & Data Basis

All Mn12 helical protuberance gear STLs (`pinion_mn12.stl`, `wheel_mn12.stl`, `housing_mn12.stl`) and `ISO_VG_320` oil properties are generated from original first-principles DIN 3960 / ISO 21771 and ISO 3448 / ASTM D341 formulas (`0` copyrighted or proprietary CAD models, papers, or vendor datasheets). Every `result.json` and `SUMMARY.md` MUST declare `m1_075_non_proprietary_verified == true`.

---

## 2. Mandatory Acceptance Gates (All 7 Required for `pass_m1_128`)

A candidate `M1-128` revision achieves **`verdict = pass_m1_128`** if and only if **all 7 gates** below pass. Any missing field, `NaN`/`Inf`, worktree path leak, or skipped gate evaluates as `FAIL` (zero silent fallbacks).

| Gate | Name | Exact Pre-Committed Limit / Requirement | Verification Command / Source |
| --- | --- | --- | --- |
| **Gate 1** | Parametric Rack-Envelope Geometry & Watertight STL Validation | `scripts/test_helical_gear_stl.py` passes `100%` (`0` failures); exact DIN 3960 / ISO 21771 kinematic rack-cutter rolling envelope satisfies `|n · v_rel| < 1e-12` on every flank and trochoid vertex, varying-curvature trochoid (`ρ_max / ρ_min > 1.05`), true trochoidal protuberance default (`protuberance_mm = 0.30`, `α_pr = 10°`, `ρ_a0 = 6.28 mm`, `max_undercut_mm ∈ [0.25, 0.35] mm`, zero self-intersection) AND round-root option (`protuberance_mm = 0.0`, `ρ_a0 = 5.82 mm`, `0.0 mm` undercut, `C¹` tangency `< 1e-9`); pinion, wheel, and housing STLs pass `M1-126` watertight 2-manifold validation (`open_edges == 0`, `non_manifold_edges == 0`, `orientation_mismatches == 0`, `degenerate_triangles == 0`, `signed_volume_m3 > 0`, volume rel error `< 5e-4`); opposite helix hands (`+16.816°` / `-4.451°`), `overlap_detected == false`, positive 3D normal clearance (`> 0.13 mm`), `3.000 mm` root gap, positive housing clearances, and byte-identical SHA-256 repeatability. | `python3 -m unittest scripts/test_helical_gear_stl.py -v` + `preflight.json` |
| **Gate 2** | `M1-126` STL Intake, Provenance & Host/Licence Hygiene | `cargo test --workspace` PASS (`0` failures); `cargo deny --locked check licenses` PASS; `particlesimulation intake` ingests `pinion_mn12.stl`, `wheel_mn12.stl`, `housing_mn12.stl` (`--units mm`) into a canonical `schema_version = "1.0"` case config with exact STL SHA-256s; `particlesimulation audit` passes with `0` mismatches and `0` worktree path leaks. | CPU `gq run -c cpu:4` + `particlesimulation audit` |
| **Gate 3** | GPU Health, Conservation & VRAM Compliance | Overlubricated `ISO_VG_320` GPU run passes `acceptance.pass == true`, `housing_inside == 0` (`0` housing leaks), `runaways_pct <= 0.1%`, `ledger_closes_every_step == true`, `guard_impulse_ratio <= 0.03`, and `peak_vram_mib <= 12,288 MiB` on RTX A2000 (or `<= 24,576 MiB` on RTX 3090 only if `> 12 GB` is required per GPU policy and explicitly noted in the `gq` lease). | `gq run -c gpu.a2000` (or `gpu.3090` if `> 12 GB`) |
| **Gate 4** | Overlubricated VG 320 Churning & Helical Sideways Ejection Telemetry | `material_realized` records `ISO_VG_320` at target temperature (`40 °C` or `60 °C`, matching Walther D341 within `<= 1%`); steady-window pinion/wheel torque & churning power are finite and positive (`P_total > 0`); non-zero axial oil transport / sideways helical ejection across `z = ±b/2` planes through the `3.0 mm` root gap is quantified and reported alongside axial force `F_z` (consistent in sign with `β = 6.5°` helix hand). | `record.json` telemetry & post-processing summary |
| **Gate 5** | Interactive 3D Viewer (`viewer3d.html`) Integration | `scripts/export_3d_viewer.py` exports rotated helical gear STLs + particle frames (`<= 150,000` pts/frame, `0` `NaN`/`Inf`, deterministic SHA-256) to `/work/particlesimulation-data/review/viewer3d/mn12_helical/`; `review/viewer3d.js` renders the 3D helical meshes at exact solver rotation angles `angles_rad[label]`; JS syntax check (`node --check`) and live `HTTP 200` on `viewer3d.html`, `manifest.json`, STLs, and all `.f32` frames pass. | `scripts/export_3d_viewer.py` + `node --check` + `HTTP 200` check |
| **Gate 6** | Inline 2D Spatial Particle Slices & Review Log Entry | Concise `review/index.html` entry (operator ruling `review-log-concise`) includes inline 2D spatial particle slices (`XY` mid-plane + `XZ` axial ejection view via `scripts/render_2d_slices.py`, operator ruling `review-2d-particle-figures`) and link to `viewer3d.html`; `#progress-summary` updated in place. | `scripts/render_2d_slices.py` + live `HTTP 200` |
| **Gate 7** | Raw Output Hygiene & SHA-256 Manifest (`validation/RAW_OUTPUTS.md`) | Zero files `> 100 kB` (except approved plots/figures) committed to git; every raw STL (`pinion_mn12.stl`, `wheel_mn12.stl`), `state_*.bin`, checkpoint, `.f32` frame, and log `> 100 kB` resides under `/work/particlesimulation-data/validation/runs/M1-128/` or `/work/particlesimulation-data/review/viewer3d/` with exact byte size and SHA-256 recorded in `validation/runs/M1-128/result.json` and `SUMMARY.md`; `m1_075_non_proprietary_verified == true`. | `validation/runs/M1-128/{result.json,SUMMARY.md}` |

---

## 3. Verdict

- **`pass_m1_128`:** All 7 gates evaluate to `passed == true`.
- **`fail_m1_128`:** Any gate fails or has missing/non-finite inputs or path leaks; `result.json` itemizes every failing gate and reason.

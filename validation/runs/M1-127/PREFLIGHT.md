# M1-127 Step 2 CPU `--init-only` Preflight & `C4` Validation Audit

**Authorship & environment:** LLM-built (`R26/A143`), not expert-reviewed. Executed 100% on **CPU only** (`particlesimulation run <case.json> --init-only`, zero GPU lease, zero Rust compilation) using the already-compiled Stage 2 default-promotion release binary (git SHA `2ddbcb0ad8fa`, merged into `main` at `2d2470b`). Machine-readable record: [preflight.json](preflight.json).

---

## 1. Wave 1–3 Diagnostic Matrix CPU `--init-only` Results (`11/11` PASS)

All 11 buildable diagnostic cases on the Decision 0038 default stack (`exact_wall_map: true`, `wall_map_sparse: true`, `cfl: 0.41`, `h_ratio: 1.5`, `f32`) passed `--init-only` with **`0` fluid particles inside solids**, `0` wall particles, and estimated peak VRAM (`448–3,118 MiB`) well inside the RTX A2000 `12,288 MiB` (`12 GiB`) budget.

Wall-time projections scale conservatively from the locked RTX A2000 `cuda-floor-030` reference throughput (`37.82 M particle-steps/s`, `0.22601 GPU-h/s` on `mixed_2mm`).

| Case | `dp` (mm) | Housing (mm) | Fluid `N` | Inside | `dt` (µs, lim) | Steps (`T_sim`) | Sparse map f32 / f16 (MiB) | Est. peak VRAM (MiB) | Est. A2000 wall (min) |
| --- | ---: | --- | ---: | ---: | --- | ---: | --- | ---: | ---: |
| `diag_shear_bl_2mm` | 2.0 | `166×166×26` | 14,378 | 0 | `11.40` (ac) | 35,075 (`0.40 s`) | `96.1 / 48.1` | 448 | **0.22** |
| `diag_shear_bl_1p5mm` | 1.5 | `166×166×26` | 36,441 | 0 | `8.55` (ac) | 46,766 (`0.40 s`) | `200.4 / 100.3` | 556 | **0.75** |
| `diag_shear_bl_1mm` | 1.0 | `166×166×26` | 121,452 | 0 | `5.70` (ac) | 70,149 (`0.40 s`) | `514.2 / 257.3` | 883 | **3.75** |
| `diag_wheel_only_op11_1p5mm` | 1.5 | `150×171×56` | 122,426 | 0 | `2.09` (ac) | 119,426 (`0.25 s`) | `234.4 / 117.4` | 603 | **6.44** |
| `diag_wheel_only_op12_1p5mm` | 1.5 | `150×171×56` | 122,426 | 0 | `1.64` (ac) | 152,159 (`0.25 s`) | `234.4 / 117.4` | 603 | **8.21** |
| `diag_wheel_only_op11_narrow_0p5mm` | 0.5 | `150×171×24` | 1,364,684 | 0 | `0.70` (ac) | 358,276 (`0.25 s`) | `1,908.7 / 957.9` | 2,467 | **215.5** *(see note)* |
| `diag_fzg_2mm_pair_op11_2mm_baseline` | 2.0 | `260×171×56` | 91,440 | 0 | `2.67` (ac) | 131,064 (`0.35 s`) | `201.4 / 100.8` | 565 | **5.28** |
| `diag_fzg_2mm_pair_op11_2mm_compact` | 2.0 | `210×175×56` | 76,180 | 0 | `2.67` (ac) | 131,064 (`0.35 s`) | `176.2 / 88.2` | 538 | **4.40** |
| `diag_fzg_2mm_pair_op11_1p5mm_baseline` | 1.5 | `260×171×56` | 216,300 | 0 | `2.00` (ac) | 174,752 (`0.35 s`) | `366.1 / 183.3` | 749 | **16.66** |
| `diag_fzg_2mm_pair_op11_1p5mm_compact` | 1.5 | `210×175×56` | 178,961 | 0 | `2.00` (ac) | 174,752 (`0.35 s`) | `322.1 / 161.3` | 699 | **13.78** |
| `diag_disk_film_short_1mm` | 1.0 | `394×266×104` | 2,757,248 | 0 | `5.67` (ac) | 141,048 (`0.80 s`) | `2,347.5 / 1,179.9` | 3,118 | **171.4** *(see note)* |

**Actionable Wave 1 scheduling notes:**
- **`diag_disk_film_short_1mm`:** Preserving the exact `M1-035` `394×266×104 mm` collector box at `1.0 mm` yields `2.76 M` fluid particles (`~171 min` at `0.80 s`, `~3.1 GiB` VRAM with `wall_map_sparse: true`). Screen `C1a` vs `C1b` first on `diag_shear_bl` (`0.22–3.75 min`) and run `diag_disk_film_short` at `1.5 mm` (`~32 min`) or only on the `C1` winner at `1.0 mm`.
- **`diag_wheel_only_op11_narrow_0p5mm`:** With `c0_mult = 2.5` (`c0 = 423.8 m/s`) and `t_end = 0.25 s`, `1.36 M` particles project to `~3.6 h`. For a fast Wave 1 resolution probe (`~17–43 min`), pass `--end-time-s 0.05` (which already captures post-ramp tooth-trough evacuation and `Layer-0` fill) and/or `--c0-mult 1.0` (`~1.4 h` for full `0.25 s`).
- **`wall_map_pinch_relief` on `diag_disk_film_short`:** Remains at the Decision 0038 default (`true`, omitted from JSON); because the disk is `> 20 mm` from `collector_tank`, `w_pinch == 0` everywhere on the disk. Pass `--with wall_map_pinch_relief=false` for an explicit A/B against legacy `M1-035`.

---

## 2. `C4` Hubs / Shafts `SceneCase::validate()` Audit

Audited `crates/particlesimulation/src/scene.rs:125-171` and `550-576` (read-only; zero Rust edits):

| `C4` Geometry Cell | Status Today (Zero Rust Edits) | Exact Reason in `scene.rs` |
| --- | --- | --- |
| `baseline` (`260×171×56 mm`, shaftless) | **PASS** | Verified via `--init-only` (`91,440` at `2.0 mm`; `216,300` at `1.5 mm`; `0` inside). |
| `compact` (`210×175×56 mm`, shaftless) | **PASS** | Verified via `--init-only` (`76,180` at `2.0 mm`; `178,961` at `1.5 mm`; `0` inside). Equal `9.025 mm` left/right clearance `> 6.0 mm` support at `2.0 mm`, preserving exact `a = 91.5 mm` and `z_oil_rel = 32.2 mm`. |
| Coaxial hubs (`Cylinder` alongside `InvoluteGear`) | **BLOCKED** | `scene.rs:141-146` checks only 2D `xy` distance (`hypot(cx1-cx2, cy1-cy2) < r1 + r2 + support`) without checking axial `z`-gap, then calls `validate_meshing_pair()` (`scene.rs:551`), which rejects any pair where either body is not a gear (`Cylinder + InvoluteGear`). |
| Wall-touching shafts (`Cylinder` touching `z = 0` or `z = 56 mm`) | **BLOCKED** | `scene.rs:134-138` requires `c[2] - hz >= support` and `c[2] + hz <= h[2] - support` for all non-`Box` bodies (unlike `validate_box`, which permits flush wall contact when `gap.abs() <= 1e-9`). |

**Minimal future `scene.rs` patch (only if Wave 1 GPU B wants coaxial hubs/shafts beyond `baseline` vs `compact`):**
1. **Axially separated stub shafts:** In `scene.rs:141-146`, skip `validate_meshing_pair` when `|c[2] - co[2]| - (hz + hzo) >= support`, and in `scene.rs:134-138`, permit `Cylinder` `z`-faces to sit flush on `z = 0` or `z = h[2]` (`gap.abs() <= 1e-9 || gap >= support`), matching `validate_box`.
2. **Flush coaxial hubs touching gear web faces:** Extend `InvoluteGear` / `WallShape` with an optional coaxial hub (`hub_radius_m`, `hub_length_m`) rather than two touching bodies, so `wall_map_pinch_relief` treats gear + hub as a single solid with no artificial seam pinch.

---

## 3. Ready-to-Run Wave 1 `gq run -c gpu.a2000` Launch Commands (Round 75)

```bash
# 1. Generate all Wave 1-3 baseline diagnostic cases into a run directory
OUT=/work/particlesimulation-data/validation/runs/M1-127/wave1_cases
python3 -I validation/runs/M1-127/build_cases.py --all-wave1 --out-dir "$OUT" --manifest

# 2. Wave 1 GPU A — diag_shear_bl baseline sweep (2.0 / 1.5 / 1.0 mm, ~5 min total)
gq run -c gpu.a2000 -e 10m -n "M1-127 W1 diag_shear_bl baseline" -- bash -c '
  BIN=./target/release/particlesimulation
  OUT=/work/particlesimulation-data/validation/runs/M1-127/wave1_cases
  for tag in 2mm 1p5mm 1mm; do
    "$BIN" run "$OUT/diag_shear_bl_${tag}.json" --out "$OUT/diag_shear_bl_${tag}.record.json" --save-every 0.20
  done
'

# 3. Wave 1 GPU B — C4 housing sensitivity baseline vs compact (OP-11 2.0 mm, ~10 min total)
gq run -c gpu.a2000 -e 15m -n "M1-127 W1 C4 housing baseline vs compact" -- bash -c '
  BIN=./target/release/particlesimulation
  OUT=/work/particlesimulation-data/validation/runs/M1-127/wave1_cases
  for h in baseline compact; do
    "$BIN" run "$OUT/diag_fzg_2mm_pair_op11_2mm_${h}.json" --out "$OUT/diag_fzg_2mm_pair_op11_2mm_${h}.record.json" --save-every 0.175
  done
'

# 4. Wave 1 GPU A — diag_wheel_only OP-11 & OP-12 1.5 mm baseline (~15 min total)
gq run -c gpu.a2000 -e 20m -n "M1-127 W1 diag_wheel_only OP-11/12 1.5mm" -- bash -c '
  BIN=./target/release/particlesimulation
  OUT=/work/particlesimulation-data/validation/runs/M1-127/wave1_cases
  for op in op11 op12; do
    "$BIN" run "$OUT/diag_wheel_only_${op}_1p5mm.json" --out "$OUT/diag_wheel_only_${op}_1p5mm.record.json" --save-every 0.125
  done
'
```

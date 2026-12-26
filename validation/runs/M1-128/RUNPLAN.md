# M1-128 — Staged Execution & Verification Runplan

**Authorship & basis:** LLM-built (R26/A153), not expert-reviewed.
**Pre-committed rules (DRAFT — READY TO FREEZE):** [RULES.md](RULES.md).
**Architecture blueprint & Checkpoint-2 Dossier:** [DESIGN_PLAN.md](DESIGN_PLAN.md).
**Preflight artifacts:** [preflight.json](preflight.json), [mn12_geometry_check.png](mn12_geometry_check.png).
**Raw data root (outside git):** `/work/particlesimulation-data/validation/runs/M1-128/` (and `/work/particlesimulation-data/review/viewer3d/` for viewer payloads).

---

## 1. Pre-Execution Freeze Checklist (Before First GPU Lease)

1. Confirm `M1-126` (CAD/STL intake, SHA-256 provenance, ParaView/report export) and upstream `M1-127` / `M1-125` are merged and reconciled on `main`.
2. Complete the advisory **`gemini-4-carbon-high` Checkpoint 2** review on the technical dossier in [DESIGN_PLAN.md §3](DESIGN_PLAN.md#3-pre-m1-128-gemini-4-carbon-high-checkpoint-2-technical-dossier-realism-targets-carbon-22) (confirming STL BVH `WallMap` path, target `dp` = `2.0 mm` vs `2.5 mm` vs `1.5 mm` compact housing, operating speed `v_t`, and sump fill `50%`).
3. Re-run `python3 scripts/generate_helical_gear_stl.py --preset mn12_default --out-dir /work/particlesimulation-data/validation/runs/M1-128/stl --units mm --preflight-json validation/runs/M1-128/preflight.json` and confirm byte-identical SHA-256 parity on `pinion_mn12.stl`, `wheel_mn12.stl`, `housing_mn12.stl`, and `preflight.json`.
4. Change [RULES.md](RULES.md) status banner from `DRAFT — READY TO FREEZE` to `FROZEN` and commit prior to the first GPU lease.
5. Check `gq status` and `gq advice` before leasing; default to **RTX A2000 12 GB** (`gq run -c gpu.a2000`). Use RTX 3090 (`gpu.3090:1`) **only** if a `1.5 mm` standard-housing run exceeds `12 GB` VRAM, with explicit justification in the lease note.

---

## 2. Staged Execution Plan & `gq` Lease Estimates

| Stage | Scope | Compute Claim (`gq`) | Est. Wall Time / Cost | Outputs |
| --- | --- | --- | --- | --- |
| **Stage 0 (Done — `R26/A153`)** | Exact DIN 3960 / ISO 21771 kinematic rack-cutter rolling envelope STL generator (true trochoidal protuberance default + `--round-root` option), `9/9` unit tests, preflight STLs (`2.34 MB` + `8.84 MB` + `684 B`), `preflight.json`, `mn12_geometry_check.png`, Checkpoint-2 dossier. | `cpu:4` (`0 GPU`) | `< 10 min` | `scripts/generate_helical_gear_stl.py`, `scripts/test_helical_gear_stl.py`, `validation/runs/M1-128/*` |
| **Stage 1 (CPU + A2000 Smoke)** | Add `ISO_VG_320` preset to `materials.rs`; wire STL BVH `WallShape` intake (`M1-126`) and `stl_mesh` support in `export_3d_viewer.py` + `review/viewer3d.js`; run fast `dp = 3.0 mm` (`3.77 M` pts, `~2.6 GiB` VRAM) `0.20 s` smoke check on RTX A2000 to verify `0` leaks, `guard_impulse <= 3%`, and axial ejection telemetry. | `cpu:4` (`20m`), then `gpu.a2000` (`45m`) | `~0.4–0.6 GPU-h` | `smoke_3mm/{case.json,record.json,state_*.bin}` |
| **Stage 2 (Primary A2000 Showcase)** | Run primary overlubricated (`50%` fill) `ISO_VG_320` (`40 °C` or `60 °C` per Checkpoint 2) Mn12 helical pair at **`dp = 2.0 mm`** (`12.74 M` pts, `~6.2 GiB` VRAM, resolving `3.0 mm` root gap at `1.5 dp` / `3` map nodes) for `t_end = 0.50 s` (at `v_t = 5.0 m/s`, `c_0 = 50 m/s`, `~5.65 GPU-h/s`) in resumable `--save-every 0.10` legs on RTX A2000 12 GB. | `gpu.a2000` (`3h30m`, resumable legs) | `~2.8 GPU-h` | `primary_2mm/{case.json,record.json,provenance_manifest.json,state_*.bin}` |
| **Stage 3 (Optional High-Res `1.5 mm` Check)** | *Only if requested by Checkpoint 2:* `dp = 1.5 mm` (`21.4 M` pts compact housing on A2000 `~10.3 GiB`, or `30.2 M` pts standard housing on RTX 3090 `~12.2 GiB` with explicit `> 12 GB` lease note). | `gpu.a2000` or `gpu.3090:1` | `~6–10 GPU-h` | `highres_1p5mm/*` |
| **Stage 4 (Export, Audit & Review Page)** | Export rotated helical gear STLs + `.f32` particle frames via `scripts/export_3d_viewer.py`; render inline `XY` + `XZ` 2D particle slices via `scripts/render_2d_slices.py`; run `particlesimulation audit`; verify `HTTP 200` on `review/viewer3d.html` & `review/index.html`; write `SUMMARY.md` & `result.json`. | `cpu:4` (`15m`, `0 GPU`) | `< 15 min` | `validation/runs/M1-128/{SUMMARY.md,result.json,slices_*.png}`, `review/viewer3d.js`, `review/index.html` |

---

## 3. Raw Output Layout (Outside Git)

All raw outputs `> 100 kB` live outside git with exact sizes and SHA-256 digests recorded in `validation/runs/M1-128/{preflight.json,result.json}`:

```text
/work/particlesimulation-data/validation/runs/M1-128/
  stl/
    pinion_mn12.stl        (2,340,084 B, 46,800 tris, watertight 2-manifold, sha256: 7237e6e906238963cb5a5454c387f7613b56d1b2934566367b1a56a9b45c6910)
    wheel_mn12.stl         (8,840,084 B, 176,800 tris, watertight 2-manifold, sha256: 5620dd33ac6c2a4feb096bebacc51292ace472f14d2e008886400c50ea7bcd44)
    housing_mn12.stl       (684 B, 12 tris, watertight interior-cavity box, sha256: 2de898308db109b418971f133533470816c341d1f7f0368c0bc545d56cb6cbb2)
  logs/
    gate_cpu.log
    gpu_smoke_3mm.log
    gpu_primary_2mm.log
  smoke_3mm/
    case.json, record.json, provenance_manifest.json, state_*.bin
  primary_2mm/
    case.json, record.json, provenance_manifest.json, state_*.bin

/work/particlesimulation-data/review/viewer3d/
  mn12_helical/
    meshes/{pinion_mn12.stl,wheel_mn12.stl}
    frame_NNN.f32
  manifest.json
```

---

## 4. Ordered Verification Commands (Post-Freeze)

```bash
export PATH="/usr/local/cuda/bin:$PATH"
export RAW_DIR="/work/particlesimulation-data/validation/runs/M1-128"
mkdir -p "$RAW_DIR"/{stl,logs,smoke_3mm,primary_2mm}

# Gate 1: Parametric helical gear STL preflight & unit tests (0 GPU)
python3 -m unittest scripts/test_helical_gear_stl.py -v
python3 scripts/generate_helical_gear_stl.py \
  --preset mn12_default \
  --out-dir "$RAW_DIR/stl" \
  --units mm \
  --preflight-json validation/runs/M1-128/preflight.json \
  --check-plot validation/runs/M1-128/mn12_geometry_check.png

# Gate 2: Host tests, licence check, release GPU build (CPU-only)
gq run -c cpu:4 -e 20m -n "M1-128 Gate 2 host/deny/build" -- bash -lc '
  set -euo pipefail
  export PATH="/usr/local/cuda/bin:$PATH"
  export CARGO_BUILD_JOBS=4
  cargo test --workspace
  cargo deny --locked check licenses
  cargo build --release --features gpu
'

# Gate 3-4: Overlubricated ISO VG 320 primary 2.0 mm run on RTX A2000 12 GB
gq run -c gpu.a2000 -e 3h30m -n "M1-128 primary 2.0mm Mn12 helical VG320" -- bash -lc '
  set -euo pipefail
  ./target/release/particlesimulation intake \
    --housing "$RAW_DIR/stl/housing_mn12.stl" \
    --body "pinion:$RAW_DIR/stl/pinion_mn12.stl:46.000" \
    --body "wheel:$RAW_DIR/stl/wheel_mn12.stl:-12.176471" \
    --units mm \
    --spacing 0.002 \
    --out-case "$RAW_DIR/primary_2mm/case.json"

  ./target/release/particlesimulation run "$RAW_DIR/primary_2mm/case.json" \
    --end-time 0.50 \
    --save-every 0.10 \
    --out "$RAW_DIR/primary_2mm/record.json"

  ./target/release/particlesimulation audit \
    "$RAW_DIR/primary_2mm/provenance_manifest.json"
'

# Gate 5-6: Export to interactive 3D viewer + render inline 2D slices (0 GPU)
python3 scripts/export_3d_viewer.py \
  --out-dir /work/particlesimulation-data/review/viewer3d \
  --link-dir review/viewer3d_data \
  --max-points 150000

python3 scripts/render_2d_slices.py slice \
  --run "$RAW_DIR/primary_2mm" \
  --times 0.10,0.30,0.50 \
  --plane xy --color speed \
  --out validation/runs/M1-128/slices_mn12_xy.png

python3 scripts/render_2d_slices.py slice \
  --run "$RAW_DIR/primary_2mm" \
  --times 0.10,0.30,0.50 \
  --plane xz --color speed \
  --out validation/runs/M1-128/slices_mn12_xz.png
```

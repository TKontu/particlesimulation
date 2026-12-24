# M1-124 — Execution & Verification Runplan (Post-`M1-115`/`M1-116` RTX A2000 Budget)

**Authorship & basis:** LLM-built (R26/A135), not expert-reviewed.
**Pre-committed rules (DRAFT — READY TO FREEZE):** [RULES.md](RULES.md).
**Architecture blueprint & budget JSON:** [DESIGN_PLAN.md](DESIGN_PLAN.md), [preflight_budget.json](preflight_budget.json).
**Verification harness:** [verify_m1_124.py](verify_m1_124.py) (unit-tested offline in [test_m1_124.py](test_m1_124.py)).
**Raw data root (outside git):** `/work/particlesimulation-data/validation/runs/M1-124/`.

---

## 1. Pre-Execution Freeze Checklist (Before First GPU Lease)

1. Confirm `M1-123` (promoted default stack + `wcsph/` & `wall_map/` decomposition) is merged on `main`.
2. Confirm `geometry_basis`: apply operator-supplied dimensions if `target-casing-srb-dims` has arrived, otherwise freeze with `geometry_basis = "standing_defaults_m1_113"` (`ISO 15 22220`, `420 × 440 × 260 mm`, `1000 rpm`, `2 + 2 L/min`, DN25 `OUT`).
3. Re-run `python3 -I validation/runs/M1-124/verify_m1_124.py --budget --out validation/runs/M1-124/preflight_budget.json` if any geometry parameter changed.
4. Change [RULES.md](RULES.md) header from `DRAFT — READY TO FREEZE` to `FROZEN` and commit prior to the first GPU lease.
5. Check `gq status` and lease RTX A2000 12 GB (`gq run -c gpu.a2000`); never use a `PAUSED` card or a 3090 (all Tier A and Tier B cases fit comfortably inside `12,288 MiB`).

---

## 2. Updated Post-`M1-115`/`M1-116` RTX A2000 12 GB Compute Budget

Generated directly by `python3 -I validation/runs/M1-124/verify_m1_124.py --budget --out validation/runs/M1-124/preflight_budget.json` (**LLM-built estimate anchored to measured repo baselines, not a direct `M1-124` GPU measurement**).

### 2.1 Measured Anchors Contrasted Against Pre-Speedup `M1-113`

| Basis | Throughput (`M ps/s`) | Promoted `cfl` | `WallMap` Layout | Casing `1.5 mm` Peak VRAM |
| --- | ---: | ---: | --- | ---: |
| **Pre-speedup `M1-113` (Dec 16)** | `2.75–3.59` (`M1-109`/`M1-035`) | `0.25` | Dense `f32` (`7.10 GB` map) | `~10.26 GB` (exceeded `4 GiB` cap) |
| **Post-`M1-115`/`M1-116` (Dec 24)** | `37.82` (`M1-115` `B`, `0.22601 GPU-h/s`); `30.64` (`2.0 mm` casing) / `25.93` (`1.5 mm` casing, `1,014` steps) | `0.41` | `4×4×4` sparse `f16` (`3.91–4.58×` vs dense `f16`, `~8–9×` vs dense `f32`) | **`1,412 MiB` measured** (`M1-116` Phase 1) |

### 2.2 Scenario Sizing & RTX A2000 12 GB Budget (`0.75×` Multi-Body Derating, `+35%` Pool Headroom)

| Scenario | `dp` (mm) | Fluid Init / Pool Cap | Bodies (1× Roller Proto `f16`) | Est. Peak VRAM (MiB) | A2000 Headroom (MiB) | Pre-`M1-115` `1.0 s` (GPU-h) | **Post-`M1-115`/`M1-116` `1.0 s` (GPU-h)** | **Post-`M1-115`/`M1-116` `5.0 s` (GPU-h)** | Speedup vs `M1-113` |
| --- | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Tier A: Single SRB Rig** | `1.0` | `0.45 M` / `0.61 M` | `38` (`2.35 MiB`) | **`876.8`** | `11,411.2` | `10.90` | **`1.07`** | — | **`10.2×`** |
| **Tier B1: Full Casing** | `2.0` | `0.92 M` / `1.24 M` | `78` (`0.64 MiB`) | **`975.5`** | `11,312.5` | `20.48` | **`1.72`** | **`8.61`** | **`11.9×`** |
| **Tier B2: Full Casing** | `1.5` | `2.19 M` / `2.95 M` | `78` (`1.28 MiB`) | **`2,109.0`** | `10,179.0` | `64.72` | **`6.43`** | **`32.16`** | **`10.1×`** |
| *Ref: Full Casing (not required)* | `1.0` | `7.38 M` / `9.96 M` | `78` (`2.35 MiB`) | `8,584.3` | `3,703.7` | `327.64` | `32.03` | `160.16` | `10.2×` |

> **Key takeaway:** Post-`M1-115`/`M1-116`, **both Tier A (`1.0 mm`, `~1.07 GPU-h/s`) and Tier B (`2.0 mm`, `~8.6 GPU-h` for `5.0 s`; `1.5 mm`, `~6.4 GPU-h/s`) fit easily inside a single RTX A2000 12 GB** with `> 10 GiB` VRAM headroom and a **`10–12×` wall-time reduction** over the Dec-16 `M1-113` estimate.

---

## 3. Resumable Leg Plan & Raw Output Layout

All raw outputs `> 100 kB` live outside git under `/work/particlesimulation-data/validation/runs/M1-124/`:

- `logs/` — `cargo test`, `cargo deny`, and `ptxas -v --gpu-name=sm_86` logs
- `tier_a_srb_1p0mm/` — Tier A case JSON, checkpoints (`--save-every 0.1`), records, and flow-split CSV
- `tier_b_casing_2p0mm/` — Tier B `2.0 mm` case JSON, resumable `1.0 s` legs (`leg01`..`leg05` with `--save-every 0.1` -> `5.0 s` steady hold-up), records, hold-up & provenance CSVs
- `tier_b_casing_1p5mm/` — Optional/follow-up Tier B `1.5 mm` refinement legs (`--save-every 0.1`)

### Ordered Execution Commands (Stages 1–3)

```bash
export PATH="/usr/local/cuda/bin:$PATH"
export RAW_DIR="/work/particlesimulation-data/validation/runs/M1-124"
mkdir -p "$RAW_DIR"/{logs,tier_a_srb_1p0mm,tier_b_casing_2p0mm,tier_b_casing_1p5mm}

# Gates 1 & 2 (CPU-only): host tests, licence gate, release build, sm_86 0 B spill check
gq run -c cpu:4 -e 20m -n "M1-124 Gates 1-2 host/deny/ptxas" -- bash -lc '
  set -euo pipefail
  export PATH="/usr/local/cuda/bin:$PATH"
  export CARGO_BUILD_JOBS=4
  cargo test --workspace
  cargo deny --locked check licenses
  cargo build --release --features gpu
  python3 -I validation/runs/M1-123/verify_m1_123.py \
    --check-ptx-spill target/release/build --run-ptxas \
    --out "$RAW_DIR/logs/ptxas_sm86.json"
'

# Gate 3 (RTX A2000): targeted GPU unit & integration tests
gq run -c gpu.a2000 -e 30m -n "M1-124 Gate 3 GPU unit tests" -- bash -lc '
  set -euo pipefail
  export PATH="/usr/local/cuda/bin:$PATH"
  export CARGO_BUILD_JOBS=4
  cargo test --workspace --features gpu
'

# Gate 4 (RTX A2000): Tier A isolated single ISO 22220 SRB at 1.0 mm (1.0 s, --save-every 0.1)
gq run -c gpu.a2000 -e 90m -n "M1-124 Gate 4 Tier A single SRB 1.0mm" -- bash -lc '
  set -euo pipefail
  ./target/release/particlesimulation run "$RAW_DIR/tier_a_srb_1p0mm/case.json" \
    --save-every 0.1 \
    --out "$RAW_DIR/tier_a_srb_1p0mm/record.json"
'

# Gate 5 (RTX A2000): Tier B full target casing at 2.0 mm in resumable 1.0 s legs (--save-every 0.1)
gq run -c gpu.a2000 -e 2h -n "M1-124 Gate 5 Tier B casing 2.0mm leg01" -- bash -lc '
  set -euo pipefail
  ./target/release/particlesimulation run "$RAW_DIR/tier_b_casing_2p0mm/case_leg01.json" \
    --save-every 0.1 \
    --out "$RAW_DIR/tier_b_casing_2p0mm/leg01_record.json"
'

# Gates 6-8 (CPU-only): axial r-z + radial x-y 2D slices, SHA-256 manifest, deterministic verdict
python3 -I scripts/render_2d_slices.py \
  --record "$RAW_DIR/tier_b_casing_2p0mm/leg05_record.json" \
  --plane yz \
  --out validation/runs/M1-124/slices_tier_b_axial_rz.png

python3 -I scripts/render_2d_slices.py \
  --record "$RAW_DIR/tier_b_casing_2p0mm/leg05_record.json" \
  --plane xy \
  --out validation/runs/M1-124/slices_tier_b_radial_xy.png

python3 -I validation/runs/M1-124/verify_m1_124.py \
  --evaluate \
  --input "$RAW_DIR/gate_inputs.json" \
  --raw-dir "$RAW_DIR" \
  --out-dir validation/runs/M1-124
```

# M1-125 — Execution & Verification Runplan (`40 °C` vs `80 °C` RTX A2000 Budget)

**Authorship & basis:** LLM-built (R26/A136), not expert-reviewed.
**Pre-committed rules (DRAFT — READY TO FREEZE):** [RULES.md](RULES.md).
**Architecture blueprint & preflight JSON:** [DESIGN_PLAN.md](DESIGN_PLAN.md), [oil_presets_preflight.json](oil_presets_preflight.json).
**Verification harness:** [verify_m1_125.py](verify_m1_125.py) (unit-tested offline in [test_m1_125.py](test_m1_125.py)).
**Raw data root (outside git):** `/work/particlesimulation-data/validation/runs/M1-125/`.

---

## 1. Pre-Execution Freeze Checklist (Before First GPU Lease)

1. Confirm `M1-124` (target 3D casing + SRB case, multi-emitter/multi-outlet `DevicePool`, `source_id` provenance, `saved_state.rs` checkpoints) is merged and reconciled on `main`.
2. Re-run `PYTHONDONTWRITEBYTECODE=1 python3 -I validation/runs/M1-125/verify_m1_125.py --preflight --out validation/runs/M1-125/oil_presets_preflight.json` if `validation/runs/M1-124/preflight_budget.json` changed.
3. Change [RULES.md](RULES.md) header from `DRAFT — READY TO FREEZE` to `FROZEN` and commit prior to the first GPU lease.
4. Check `gq status` and lease RTX A2000 12 GB (`gq run -c gpu.a2000`); never use a `PAUSED` card or a 3090 (all `M1-125` runs fit comfortably inside `12,288 MiB`).

---

## 2. Acoustic vs Viscous `dt` & RTX A2000 12 GB Compute Budget (`40 °C` vs `80 °C`)

Anchored directly to `validation/runs/M1-124/preflight_budget.json` (post-`M1-115`/`M1-116` promoted `cfl = 0.41`, `viscous_cfl = 0.125`, `h_ratio = 1.5`, `4×4×4` sparse `f16` `WallMap`s, `c0 = 172.79 m/s`, `0.75×` multi-body throughput derating). Computed deterministically in [oil_presets_preflight.json](oil_presets_preflight.json).

### 2.1 `ISO_VG_100` Target-Casing `dt` Regime Across Temperature & Spacing

| Scenario | `dp` (mm) | `T` (`°C`) | `nu(T)` (`mm²/s`) | `rho(T)` (`kg/m³`) | `dt_acoustic` (`µs`) | `dt_viscous` (`µs`) | Active `dt` Limiter | Est. Peak VRAM (MiB) | `1.0 s` Budget (GPU-h) | `5.0 s` Budget (GPU-h) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| **Target Casing (`2.0 mm`, primary)** | `2.0` | `40` | `100.00` | `870.62` | `6.471` | `11,250.0` | **acoustic** | **`975.5`** | **`1.72`** | **`8.61`** |
| **Target Casing (`2.0 mm`, primary)** | `2.0` | `80` | `19.61` | `847.61` | `6.471` | `57,375.3` | **acoustic** | **`975.5`** | **`1.72`** | **`8.61`** |
| *Cold check (`2.0 mm`, `20 °C`)* | `2.0` | `20` | `339.24` | `882.12` | `6.471` | `3,316.2` | **acoustic** | `975.5` | `1.72` | `8.61` |
| **Target Casing (`1.5 mm`, refinement)** | `1.5` | `40` | `100.00` | `870.62` | `4.854` | `6,328.1` | **acoustic** | **`2,109.0`** | **`6.43`** | **`32.16`** |
| **Target Casing (`1.5 mm`, refinement)** | `1.5` | `80` | `19.61` | `847.61` | `4.854` | `32,273.6` | **acoustic** | **`2,109.0`** | **`6.43`** | **`32.16`** |
| *Ref (`1.0 mm`, not required)* | `1.0` | `40` | `100.00` | `870.62` | `3.236` | `2,812.5` | **acoustic** | `8,584.3` | `32.03` | `160.16` |

> **Key takeaway:** At `c0 = 172.79 m/s`, `dt_viscous` exceeds `dt_acoustic` by `> 1,300×` at `40 °C` and `> 8,800×` at `80 °C` (`2.0 mm`), and remains acoustic-limited even at `20 °C`. Both runs of the primary `2.0 mm` `40 °C` vs `80 °C` sensitivity pair run at identical step counts (`154,526 steps/s`, `~975.5 MiB` VRAM, `~1.72 GPU-h/s` each on RTX A2000 12 GB — `~3.44 GPU-h` for a `1.0 s` pair or `~6.88 GPU-h` for a `2.0 s` pair).

---

## 3. Resumable Leg Plan & Raw Output Layout

All raw outputs `> 100 kB` live outside git under `/work/particlesimulation-data/validation/runs/M1-125/`:

- `logs/` — `cargo test`, `cargo deny`, and `ptxas -v --gpu-name=sm_86` logs
- `casing_2p0mm_40c/` — Wired target casing (`ISO_VG_100` at `40 °C`, `2.0 mm`) case JSON, resumable legs (`--save-every 0.1`), `record.json`, bearing hold-up & `MassLedger` CSV
- `casing_2p0mm_80c/` — Wired target casing (`ISO_VG_100` at `80 °C`, `2.0 mm`) case JSON, resumable legs (`--save-every 0.1`), `record.json`, bearing hold-up & `MassLedger` CSV

### Ordered Execution Commands (Stages 1–3)

```bash
export PATH="/usr/local/cuda/bin:$PATH"
export RAW_DIR="/work/particlesimulation-data/validation/runs/M1-125"
mkdir -p "$RAW_DIR"/{logs,casing_2p0mm_40c,casing_2p0mm_80c}

# Gates 1 & 2 (CPU-only): host tests, licence gate, release build, sm_86 0 B spill check
gq run -c cpu:4 -e 20m -n "M1-125 Gates 1-2 host/deny/ptxas" -- bash -lc '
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

# Gate 5 (RTX A2000): targeted GPU unit & integration tests (materials + bearings + checkpoint parity)
gq run -c gpu.a2000 -e 30m -n "M1-125 Gate 5 GPU unit tests" -- bash -lc '
  set -euo pipefail
  export PATH="/usr/local/cuda/bin:$PATH"
  export CARGO_BUILD_JOBS=4
  cargo test --workspace --features gpu
'

# Gates 6 & 7a (RTX A2000): wired target casing with BearingElement, ISO_VG_100 at 40 C (2.0 mm, --save-every 0.1)
gq run -c gpu.a2000 -e 4h -n "M1-125 Gate 6-7a casing 2.0mm ISO_VG_100 40C" -- bash -lc '
  set -euo pipefail
  ./target/release/particlesimulation run "$RAW_DIR/casing_2p0mm_40c/case.json" \
    --save-every 0.1 \
    --out "$RAW_DIR/casing_2p0mm_40c/record.json"
'

# Gate 7b (RTX A2000): wired target casing with BearingElement, ISO_VG_100 at 80 C (2.0 mm, --save-every 0.1)
gq run -c gpu.a2000 -e 4h -n "M1-125 Gate 7b casing 2.0mm ISO_VG_100 80C" -- bash -lc '
  set -euo pipefail
  ./target/release/particlesimulation run "$RAW_DIR/casing_2p0mm_80c/case.json" \
    --save-every 0.1 \
    --out "$RAW_DIR/casing_2p0mm_80c/record.json"
'

# Gate 8 (CPU-only): inline 2D particle slices (40 C vs 80 C), SHA-256 manifest, deterministic verdict
python3 -I scripts/render_2d_slices.py \
  --record "$RAW_DIR/casing_2p0mm_40c/record.json" \
  --plane yz \
  --out validation/runs/M1-125/slices_casing_40c_yz.png

python3 -I scripts/render_2d_slices.py \
  --record "$RAW_DIR/casing_2p0mm_80c/record.json" \
  --plane yz \
  --out validation/runs/M1-125/slices_casing_80c_yz.png

python3 -I validation/runs/M1-125/verify_m1_125.py \
  --evaluate \
  --input "$RAW_DIR/gate_inputs.json" \
  --raw-dir "$RAW_DIR" \
  --out-dir validation/runs/M1-125
```

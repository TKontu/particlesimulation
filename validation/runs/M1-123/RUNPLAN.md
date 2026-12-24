# M1-123 — Execution & Verification Runplan

**Authorship & basis:** LLM-built (R26/A134), not expert-reviewed.
**Pre-committed rules (DRAFT — READY TO FREEZE):** [RULES.md](RULES.md).
**Flag audit & decomposition blueprint:** [AUDIT.md](AUDIT.md), [ARCHITECTURE_PLAN.md](ARCHITECTURE_PLAN.md).
**Verification harness:** [verify_m1_123.py](verify_m1_123.py).
**Raw data root (outside git):** `/work/particlesimulation-data/validation/runs/M1-123/`.

---

## 1. Pre-Execution Freeze Checklist (Before First GPU Lease)

1. Confirm Phase A (`M1-036`, `M1-116` Phase 1, and `R26/A133` `M1-035 base_1mm`) is closed and merged on `main`.
2. Populate **Gate 7** in [RULES.md](RULES.md) from `R26/A133` `M1-035` `summary.json`, change status from `DRAFT — READY TO FREEZE` to `FROZEN`, and commit before launching any `M1-123` GPU lease.
3. Open the operator-owned **Decision 0038** PR enumerating promoted defaults, collapsed switches, and retired flags from [AUDIT.md](AUDIT.md).
4. Verify `gq status` shows usable RTX A2000 12 GB cards (never use a `PAUSED` card; never use a 3090 unless `> 12 GB` VRAM is needed).

---

## 2. Ordered Verification Commands

### Stage A — Host Build, Lint, Licence & PTXAS Spill Gate (CPU-Only)

```bash
export PATH="/usr/local/cuda/bin:$PATH"
export RAW_DIR="/work/particlesimulation-data/validation/runs/M1-123"
mkdir -p "$RAW_DIR/logs"

gq run -c cpu:4 -e 20m -n "M1-123 Gate 1 & 2 host/clippy/deny/ptxas" -- bash -lc '
  set -euo pipefail
  export PATH="/usr/local/cuda/bin:$PATH"
  export CARGO_BUILD_JOBS=4
  cargo test --workspace
  cargo clippy --workspace --all-targets -- -D warnings
  cargo deny --locked check licenses
  cargo build --release --features gpu
  python3 -I validation/runs/M1-123/verify_m1_123.py \
    --check-ptx-spill target/release/build \
    --run-ptxas \
    --out "$RAW_DIR/logs/ptxas_sm86.json"
'
```

### Stage B — Full GPU Test Suite (Gate 3)

```bash
gq run -c gpu.a2000 -e 30m -n "M1-123 Gate 3 cargo test --features gpu" -- bash -lc '
  set -euo pipefail
  export PATH="/usr/local/cuda/bin:$PATH"
  export CARGO_BUILD_JOBS=4
  cargo test --workspace --features gpu
'
```

### Stage C — Warm-Card `mixed_2mm` Speed Gate (Gate 4)

Run the default binary with **zero** `--with` flag overrides on an RTX A2000 12 GB (interleaved repeats to verify repeat noise `<= 2.0%` and `<= 0.2500 GPU-h/s`):

```bash
gq run -c gpu.a2000 -e 30m -n "M1-123 Gate 4 mixed_2mm default speed" -- bash -lc '
  set -euo pipefail
  BIN="./target/release/particlesimulation"
  OUT="/work/particlesimulation-data/validation/runs/M1-123/mixed_2mm_default"
  python3 -I validation/metrics/small_set/run.py quick \
    --binary "$BIN" \
    --out "$OUT" \
    --state /work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin
'
```

### Stage D — Official Small-Case Set `run.py full` (Gate 5)

```bash
gq run -c gpu.a2000 -e 2h -n "M1-123 Gate 5 small_set run.py full default" -- bash -lc '
  set -euo pipefail
  BIN="./target/release/particlesimulation"
  OUT="/work/particlesimulation-data/validation/runs/M1-123/small_set_full_default"
  python3 -I validation/metrics/small_set/run.py full \
    --binary "$BIN" \
    --out "$OUT" \
    --state /work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin
'
```

### Stage E — `M1-036` FZG C-PT Parity (`op11_2mm` & `op11_15mm`, Gate 6)

```bash
gq run -c gpu.a2000 -e 2h -n "M1-123 Gate 6 M1-036 op11_2mm + op11_15mm default" -- bash -lc '
  set -euo pipefail
  BIN="./target/release/particlesimulation"
  OUT="/work/particlesimulation-data/validation/runs/M1-123/m1_036_parity"
  mkdir -p "$OUT"
  # Default stack requires zero profile/pinch-relief flag soup once promoted:
  python3 -I validation/data/fzg_cpt/build_case.py --op OP-11 --dp-mm 2.0 --c0-mult 2.5 --out "$OUT/op11_2mm.json"
  python3 -I validation/data/fzg_cpt/build_case.py --op OP-11 --dp-mm 1.5 --c0-mult 2.5 --out "$OUT/op11_15mm.json"
  "$BIN" run "$OUT/op11_2mm.json" --out "$OUT/op11_2mm_rec.json"
  "$BIN" run "$OUT/op11_15mm.json" --out "$OUT/op11_15mm_rec.json"
'
```

### Stage F — `M1-035` Splash-Collector Parity (Gate 7)

```bash
# Exact command locked when Gate 7 is populated from R26/A133 M1-035 summary.json:
gq run -c gpu.a2000 -e 2h -n "M1-123 Gate 7 M1-035 base_2mm default parity" -- bash -lc '
  set -euo pipefail
  BIN="./target/release/particlesimulation"
  OUT="/work/particlesimulation-data/validation/runs/M1-123/m1_035_parity"
  mkdir -p "$OUT"
  python3 -I validation/runs/M1-035/make_cases.py . validation/runs/M1-035/SCHEME.json "$OUT/cases"
  "$BIN" run "$OUT/cases/base_2mm.json" --out "$OUT/base_2mm_rec.json"
'
```

### Stage G — 2D Spatial Particle Slices, SHA-256 Manifest & Verdict (Gate 8)

```bash
python3 -I scripts/render_2d_slices.py \
  --record /work/particlesimulation-data/validation/runs/M1-123/m1_036_parity/op11_15mm_rec.json \
  --out validation/runs/M1-123/slices_op11_15mm_default.png

python3 -I validation/runs/M1-123/verify_m1_123.py \
  --evaluate \
  --input /work/particlesimulation-data/validation/runs/M1-123/gate_inputs.json \
  --raw-dir /work/particlesimulation-data/validation/runs/M1-123 \
  --out-dir validation/runs/M1-123
```

---

## 3. Estimated Compute Budget (LLM-Built Estimate, RTX A2000 12 GB)

| Stage | Resource | Estimated Wall / GPU-h | Basis |
| --- | --- | ---: | --- |
| Stage A (Gates 1 & 2) | `cpu:4` | `0.25 CPU-h` (`~15 min`) | Local `cargo test` + `clippy` + release build + `ptxas` |
| Stage B (Gate 3) | `gpu.a2000` | `0.25 GPU-h` (`~15 min`) | Full GPU test suite (`50+` GPU tests, M1-122/M1-116 timing) |
| Stage C (Gate 4) | `gpu.a2000` | `0.25 GPU-h` (`~15 min`) | `mixed_2mm` warm-card repeats (`0.226 GPU-h/s`, 400 steps) |
| Stage D (Gate 5) | `gpu.a2000` | `1.30 GPU-h` (`~78 min`) | Official `small_set/run.py full` (M1-115 Stage 2a timing) |
| Stage E (Gate 6) | `gpu.a2000` | `0.75 GPU-h` (`~45 min`) | `op11_2mm` (`0.17 GPU-h`) + `op11_15mm` (`0.53 GPU-h`, M1-122 Table §5) |
| Stage F (Gate 7) | `gpu.a2000` | `0.10–0.70 GPU-h` | `base_2mm` `0.30 s` (`~0.08 GPU-h`) or `3.0 s` (`~0.68 GPU-h`) |
| **Total GPU Budget** | **`gpu.a2000`** | **`~2.65–3.25 GPU-h`** | **Well within single-card A2000 budget; Gates B–F can be queued sequentially or split across the two usable A2000s.** |

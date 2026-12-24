# M1-126 — Execution & Verification Runplan (RTX A2000 Smoke Budget)

**Authorship & basis:** LLM-built (R26/A138), not expert-reviewed.
**Pre-committed rules (DRAFT — READY TO FREEZE):** [RULES.md](RULES.md).
**Architecture blueprint & preflight JSON:** [DESIGN_PLAN.md](DESIGN_PLAN.md), [workflow_preflight.json](workflow_preflight.json).
**Verification harness:** [verify_m1_126.py](verify_m1_126.py) (unit-tested offline in [test_m1_126.py](test_m1_126.py)).
**Raw data root (outside git):** `/work/particlesimulation-data/validation/runs/M1-126/`.

---

## 1. Pre-Execution Freeze Checklist (Before First GPU Lease)

1. Confirm `M1-125` (oil viscosity–temperature library & bearing sink/hold-up/pumping element) is merged and reconciled on `main`.
2. Re-run `PYTHONDONTWRITEBYTECODE=1 python3 -I validation/runs/M1-126/verify_m1_126.py --preflight --out validation/runs/M1-126/workflow_preflight.json` and confirm byte-identical parity with the committed preflight artifact.
3. Change [RULES.md](RULES.md) status banner from `DRAFT — READY TO FREEZE` to `FROZEN` and commit prior to the first GPU lease.
4. Check `gq status` and lease RTX A2000 12 GB (`gq run -c gpu.a2000`); never use a `PAUSED` card or a 3090 (the `M1-126` smoke fixture uses `< 400 MiB` VRAM, `< 3.3%` of one A2000).

---

## 2. RTX A2000 12 GB Compute Budget (End-to-End STL Smoke Fixture)

The smoke fixture is a `M1-075`-clean synthetically generated watertight STL pair (enclosed rectangular housing `120 × 100 × 60 mm` + rotating cylindrical rotor `r = 25 mm`, `L = 40 mm` at `omega = 62.83 rad/s` / `600 rpm`, `ISO_VG_46` or constant oil filled to `45 mm` height):

| Parameter | Value | Basis / Budget |
| --- | --- | --- |
| Particle spacing `dp` | `2.0 mm` (`0.002 m`) | Small-case smoke spacing |
| Simulated duration `t_end` | `0.30 s` | Full startup + splash + steady rotation |
| Fluid + wall particles (est.) | `~35k–55k` total | Enclosed `120 × 100 × 60 mm` volume at `2.0 mm` |
| Est. peak VRAM | `< 400 MiB` (`<= 12,288 MiB` cap) | `> 11,800 MiB` RTX A2000 headroom |
| Est. GPU wall time | `< 10 min` (`< 0.17 GPU-h`) | Single RTX A2000 12 GB lease (`gq run -c gpu.a2000 -e 30m`) |
| Export cadence | `6–10` snapshots (`state_*.bin` → `.vtu`/`.vtp`/`.pvd`) | Fast VTK XML round-trip & ParaView verification |

---

## 3. Raw Output Layout (Outside Git)

All raw outputs `> 100 kB` live under `/work/particlesimulation-data/validation/runs/M1-126/`:

- `logs/` — `cargo test`, `cargo deny`, `audit`, and repeat-run logs
- `smoke_run_1/` — Generated `housing.stl`, `rotor.stl`, intake `case.json`, `record.json`, `provenance_manifest.json`, `state_*.bin`, `paraview/{particles_*.vtu,rotor_*.vtp,series.pvd}`, `report.md`
- `smoke_run_2_repeat/` — Independent fresh repeat of `intake -> case -> export -> audit` verifying identical `case_sha256`, input STL SHA-256, and VTK particle counts

---

## 4. Ordered Verification Commands (Stages 1–3)

```bash
export PATH="/usr/local/cuda/bin:$PATH"
export RAW_DIR="/work/particlesimulation-data/validation/runs/M1-126"
mkdir -p "$RAW_DIR"/{logs,smoke_run_1/paraview,smoke_run_2_repeat/paraview}

# Gate 1 (CPU-only): host tests, licence check, release build
gq run -c cpu:4 -e 20m -n "M1-126 Gate 1 host/deny/build" -- bash -lc '
  set -euo pipefail
  export PATH="/usr/local/cuda/bin:$PATH"
  export CARGO_BUILD_JOBS=4
  cargo test --workspace
  cargo deny --locked check licenses
  cargo build --release --features gpu
'

# Gates 2-6 (RTX A2000): end-to-end STL intake -> hashed case -> GPU run -> VTK/report -> audit
gq run -c gpu.a2000 -e 30m -n "M1-126 Gate 6 STL smoke end-to-end" -- bash -lc '
  set -euo pipefail
  ./target/release/particlesimulation intake \
    --housing "$RAW_DIR/smoke_run_1/housing.stl" \
    --body "rotor:$RAW_DIR/smoke_run_1/rotor.stl:62.831853" \
    --units mm \
    --spacing 0.002 \
    --out-case "$RAW_DIR/smoke_run_1/case.json"

  ./target/release/particlesimulation run "$RAW_DIR/smoke_run_1/case.json" \
    --end-time 0.30 \
    --out "$RAW_DIR/smoke_run_1/record.json"

  ./target/release/particlesimulation export \
    --record "$RAW_DIR/smoke_run_1/record.json" \
    --out-dir "$RAW_DIR/smoke_run_1/paraview" \
    --report "$RAW_DIR/smoke_run_1/report.md"

  ./target/release/particlesimulation audit \
    "$RAW_DIR/smoke_run_1/provenance_manifest.json"
'

# Gate 7 (CPU-only): fresh repeat-run intake + export + audit hash reproduction check
./target/release/particlesimulation intake \
  --housing "$RAW_DIR/smoke_run_1/housing.stl" \
  --body "rotor:$RAW_DIR/smoke_run_1/rotor.stl:62.831853" \
  --units mm \
  --spacing 0.002 \
  --out-case "$RAW_DIR/smoke_run_2_repeat/case.json"

# Gate 8 (CPU-only): inline 2D particle slices, SHA-256 manifest, deterministic verdict
python3 -I scripts/render_2d_slices.py slice \
  --run "$RAW_DIR/smoke_run_1" \
  --times 0.05,0.15,0.30 \
  --plane xy \
  --color speed \
  --out validation/runs/M1-126/slices_smoke_xy.png

python3 -I validation/runs/M1-126/verify_m1_126.py \
  --evaluate \
  --input "$RAW_DIR/gate_inputs.json" \
  --raw-dir "$RAW_DIR" \
  --out-dir validation/runs/M1-126
```

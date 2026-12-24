# M1-035 `base_1.0mm` Run Plan (`cuda-floor-030` + `wall_map_sparse`)

**Authorship:** LLM-built (`R26/A132`), not expert-reviewed.
**Pre-committed rules:** [RULES.md](RULES.md).
**CPU-only `--init-only` preflight:** [PREFLIGHT.md](PREFLIGHT.md) and [preflight.json](preflight.json).
**Prerequisite before GPU launch:** `R26/A131` (`M1-116` Phase 1 `wall_map_sparse`) merged into `main`. Dense `WallMap` refuses `base_1mm` housing at `97,950,743` nodes (`> MAX_MAP_NODES = 76,695,844`).

---

## 1. Resource, VRAM & Wall-Time Budget (LLM-Built Estimates)

Throughput basis: `validation/runs/M1-115/cuda_floor_closeout/result.json` (`0.22601 GPU-h/s` / `37.82 M particle-steps/s` on RTX A2000 12 GB at `cfl = 0.41`) and `validation/runs/M1-036/PREFLIGHT.md` (`A116` audit). All GPU runs use **`gq run -c gpu.a2000`** (RTX A2000 12 GB default per operator ruling 2026-12-12).

| Stage | Case | `dp` (mm) | Fluid particles | `dt` (µs) | Steps (`3.0 s`) | Dense housing nodes (M) | Sparse map + fluid VRAM est. | Wall-time est. (1× A2000) | `gq` estimate |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| Stage A | `base_2mm` | 2.0 | 344,068 | 11.182 | 268,293 | 13.68 (OK) | `~0.6–0.9 GiB` | `~0.68–0.81 h` | `90m` |
| Stage A | `base_1.5mm` | 1.5 | 807,514 | 8.386 | 357,724 | 31.51 (OK) | `~1.2–1.8 GiB` | `~2.12–2.55 h` | `3h` |
| Stage B Leg 1 | `base_1mm` (`0.00 -> 0.30 s`) | 1.0 | 2,757,248 | 5.591 | 53,659 | 97.95 (**needs sparse**) | `~2.5–4.5 GiB` (`<= 12 GiB`) | `~1.1–1.4 h` | `2h` |
| Stage B Leg 2 | `base_1mm` (`0.30 -> 1.00 s`) | 1.0 | 2,757,248 | 5.591 | 125,204 | 97.95 (**needs sparse**) | `~2.5–4.5 GiB` | `~2.5–3.1 h` | `4h` |
| Stage B Leg 3 | `base_1mm` (`1.00 -> 2.00 s`) | 1.0 | 2,757,248 | 5.591 | 178,862 | 97.95 (**needs sparse**) | `~2.5–4.5 GiB` | `~3.6–4.4 h` | `5h` |
| Stage B Leg 4 | `base_1mm` (`2.00 -> 3.00 s`) | 1.0 | 2,757,248 | 5.591 | 178,861 | 97.95 (**needs sparse**) | `~2.5–4.5 GiB` | `~3.6–4.4 h` | `5h` |
| **Total** | **Stage A + Stage B** | — | — | — | — | — | **`<= 4.5 GiB`** | **`~13.5–16.5 GPU-h`** | — |

Raw outputs (`record.json`, `.state_*.bin`, frame CSVs) are stored **outside git** under:

```
/work/particlesimulation-data/validation/runs/M1-035/base_1mm/
```

Only bounded summaries (`summary.json`, `SUMMARY.md`, `table.md`, charts, and 2D particle slice PNGs) are committed to git, with SHA-256 hashes of every raw output `> 100 kB` recorded in `summary.json`.

---

## 2. Exact Commands

### Build (CPU-only lease, post-`A131` merge)

```bash
gq run -c cpu:4 -e 15m -n "M1-035 base1mm release build" -- \
  bash -lc 'export PATH="/usr/local/cuda/bin:$PATH" CARGO_BUILD_JOBS=4 && cargo build --release --bin particlesimulation'
```

### Generate Case Files (with `wall_map_sparse = true`)

```bash
python3 -I validation/runs/M1-035/base_1mm/build_cases.py \
  --out-dir /work/particlesimulation-data/validation/runs/M1-035/base_1mm/cases \
  --spacings 2,1.5,1 \
  --sparse
```

### Dry-Run Plan Verification (no GPU)

```bash
python3 -I validation/runs/M1-035/base_1mm/run_base_1mm.py --dry-run
```

### Stage A — Paired Controls (`2.0 mm` and `1.5 mm` in parallel on the two usable RTX A2000s)

```bash
# Control 1: base_2mm (3.0 s, --save-every 0.05, --frames)
gq run -c gpu.a2000 -e 90m -n "M1-035 base_2mm cuda-floor-030 sparse 3.0s" -- \
  python3 -I validation/runs/M1-035/base_1mm/run_base_1mm.py --stage stage-a --cases base_2mm

# Control 2: base_1.5mm (3.0 s, --save-every 0.05, --frames)
gq run -c gpu.a2000 -e 3h -n "M1-035 base_1.5mm cuda-floor-030 sparse 3.0s" -- \
  python3 -I validation/runs/M1-035/base_1mm/run_base_1mm.py --stage stage-a --cases base_1.5mm
```

### Stage B — `base_1mm` Resumable Legs (`0.30 -> 1.00 -> 2.00 -> 3.00 s`)

```bash
# Leg 1 (0.00 -> 0.30 s, --save-every 0.05, --frames, automatic Leg-1 safety gate)
gq run -c gpu.a2000 -e 2h -n "M1-035 base_1mm leg1 0.30s look" -- \
  python3 -I validation/runs/M1-035/base_1mm/run_base_1mm.py --stage stage-b --leg leg1

# Verify Leg-1 safety gate explicitly (also runs automatically at end of leg1)
python3 -I validation/runs/M1-035/base_1mm/run_base_1mm.py \
  --check-leg1-health /work/particlesimulation-data/validation/runs/M1-035/base_1mm/base_1mm/leg1_0.30s.json

# Leg 2 (0.30 -> 1.00 s, resumes latest leg1 .state_*.bin)
gq run -c gpu.a2000 -e 4h -n "M1-035 base_1mm leg2 1.00s" -- \
  python3 -I validation/runs/M1-035/base_1mm/run_base_1mm.py --stage stage-b --leg leg2

# Leg 3 (1.00 -> 2.00 s, resumes latest leg2 .state_*.bin)
gq run -c gpu.a2000 -e 5h -n "M1-035 base_1mm leg3 2.00s" -- \
  python3 -I validation/runs/M1-035/base_1mm/run_base_1mm.py --stage stage-b --leg leg3

# Leg 4 (2.00 -> 3.00 s, resumes latest leg3 .state_*.bin, --frames enabled)
gq run -c gpu.a2000 -e 5h -n "M1-035 base_1mm leg4 3.00s final" -- \
  python3 -I validation/runs/M1-035/base_1mm/run_base_1mm.py --stage stage-b --leg leg4
```

### Analysis, SHA-256 Manifest, Charts & 2D Particle Slices (CPU-only)

```bash
python3 -I validation/runs/M1-035/base_1mm/analyse.py \
  --raw-dir /work/particlesimulation-data/validation/runs/M1-035/base_1mm \
  --out-dir validation/runs/M1-035/base_1mm \
  --render-slices
```

---

## 3. Checkpoint Cadence, Frame Capture & Crash/Resume Recovery

- **Checkpoints:** `--save-every 0.05` on every leg (`particlesimulation` keeps the last two `.state_*.bin` files beside the `--out` record). At `0.05 s` cadence, at most `~11–13 min` of RTX A2000 compute is lost if a `base_1mm` leg is interrupted.
- **Frame capture:** `--frames` is enabled on Stage A runs (`base_2mm`, `base_1.5mm`) and on Stage B **Leg 1 (`0.30 s`)** and **Leg 4 (`3.00 s`)** so `scripts/render_2d_slices.py` can render inline 2D spatial particle slices at both `0.30 s` and `3.00 s`.
- **Crash/resume recovery protocol:**
  1. If a leg is killed (OOM, lease timeout, or host reset), its `--out` JSON is not written, but the newest `<record_stem>.state_<step>.bin` file remains in the raw run directory.
  2. Re-running `run_base_1mm.py --stage stage-b --leg <legN>` automatically discovers the highest-step `.state_*.bin` in `/work/particlesimulation-data/validation/runs/M1-035/base_1mm/base_1mm/` and passes `--resume <state_file>` to `particlesimulation run`.
  3. Never edit the case JSON between legs (the solver checks `case_hash` on `--resume`). If a code revision changed only for non-physics reasons, `--allow-other-revision` must be explicitly authorized by the planner and recorded in the run notes.
  4. If a leg fails the Leg-1 safety gate (`exit != 0`), do **not** bypass the gate; inspect `leg1_0.30s.json` and escalate to the planner.

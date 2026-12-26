# Decision 0037: Bounded post-FZG downstream plan and engineering quality bar

- **Date:** 2026-12-24
- **Status:** Accepted by operator rulings `downstream-plan-post-fzg` and `downstream-quality-bar` (`2026-12-24T07:04Z`, supervised round 49; `.agent-runs/loop-manager/ruling-downstream-plan.md`); amended by operator rulings `fzg-physics-precision` (`2026-12-25T11:51Z`) and `fzg-physics-refs` (`2026-12-25T12:09Z`, supervised round 70; `.agent-runs/loop-manager/ruling-fzg-physics-precision.md`), and by `mn12-helical-gear` (`2026-12-26T10:21Z`, supervised round 87) + `mn12-round-root` / `mn12-rack-envelope` / `mn12-true-protuberance` (`2026-12-26T13:18Z`–`13:42Z`, supervised round 89; [Decision 0040](0040-mn12-helical-gear.md))
- **Written down by:** R26 planner (LLM-built, not expert-reviewed)
- **Builds on:** [Decision 0026](0026-target-casing-srb.md), [Decision 0033](0033-cost-of-a-trusted-second.md), and proposed [Decision 0036](https://github.com/TKontu/particlesimulation/pull/417) (`burn-down-mode`)

## Context

Following `burn-down-mode` (Decision 0036, supervised round 48) and the primary `M1-036` `OP-11 1.0 mm` pass (`PR #415`, `pass_primary_within_2sd`, `58.99 W`, `9/9` frozen health gates), only three core backlog items remained open (`M1-036`, `M1-116`, `M1-035`). The operator approved a bounded, ordered post-FZG delivery plan (`downstream-plan-post-fzg`) paired with an explicit engineering quality bar (`downstream-quality-bar`) so the project finishes the core validation items and delivers a clean, auditable target-casing product path without widening into speculative `M4`–`M7` work.

## Rulings

Operator instruction via `loop-manager-particlesimulation` (`2026-12-24T07:04Z`, refs `downstream-plan-post-fzg` and `downstream-quality-bar`):

- Keep `burn-down-mode` (Decision 0036) in force — do **not** widen into speculative `M4`–`M7` work (DFSPH/IISPH, multi-resolution zones, wall film, air coupling, learning) unless a hard blocker stops the active path.
- Promote **only** the bounded, ordered Phase A + Phase B delivery plan below into numbered `backlog/items/`.
- Enforce the engineering quality bar (architecture, reliability, precision, auditability, good code) across all Phase A and Phase B items.

## Ordered Delivery Plan

### Phase A — Finish active core 3 items
1. **[M1-036](../../backlog/items/M1-036.md)** — FZG C-PT `op11_1mm_monaghan` (`R26/A129`), Stage 3 `OP-12` (`R26/A130`), and close-out (in progress; do **not** interrupt in-flight GPU runs).
2. **[M1-116](../../backlog/items/M1-116.md) Phase 1 ONLY** — sparse/tiled exact wall maps to remove the `76.7 M` `MAX_MAP_NODES` cap for `1.0 mm` housings (`M1-035 base_1.0mm` and `M1-124` target casing). Keep Phases 0, 2, 3, and 4 (ISPH/DFSPH, multi-resolution zones) **deferred** per Decision 0033 unless a real `1.0 mm` case fails and requires them.
3. **[M1-035](../../backlog/items/M1-035.md)** — `base_1.0mm` splash-collector comparison unblocked by `M1-116` Phase 1 to close or explain the 36% flow gap (`64.3` vs `177.5 mL/s`).

### Phase B — Bounded post-M1 delivery milestone (6 ordered numbered items; amended 2026-12-25 & 2026-12-26)
4. **[M1-123](../../backlog/items/M1-123.md) — Default-stack promotion, architecture cleanup & code quality:** promote the validated `0.226 GPU-h/s` (`cuda-floor-030` + `pinch_relief`) opt-in stack to default (verified against small-set + FZG regressions), retire dead/superseded opt-in flags and legacy code paths, tighten module boundaries (`wcsph.rs`, `wall_map.rs`, `listless.cu`, `wall_map.cu` / `wall_map_fast.cu`), and enforce clean lint/test/precision hygiene (no silent precision drift, clean deterministic/reproducible behavior).
5. **[M1-127](../../backlog/items/M1-127.md) — FZG C-PT & splash physics precision without performance loss (operator rulings `fzg-physics-precision` & `fzg-physics-refs`, 2026-12-25):** inserted directly after `M1-123` (ahead of `M1-124`–`M1-126`, keeping `burn-down-mode` intact). Close the physical discrepancy against Liu et al. (2018) Fig. 7 (`OP-11` wheel `34.1` vs `88.7 W`, pinion `24.9` vs `13.6 W`, `OP-12` `86.4` vs `201.1 ± 31.4 W`, pinion share `39–44%` vs `13–23%`) and `M1-035` smooth-disk `dp`-scaling **without compromising performance** (`<= 0.250 GPU-h/s` / `~0.226 GPU-h/s` class throughput, `0 B` `sm_86` spill, `>= 39` `small_set` checks preserved). Methodology: Step 1 offline checkpoint forensics + bounded advisory `gemini-4-carbon-high` diagnosis against Liu (2019), Ji (2018), Yu (2025), Murthy (2025), and Changenet & Velex (2008); Step 2 fast parallel iteration on compact small cases across both usable RTX A2000s (GPU 2 & GPU 4) under pre-committed pass/fail and dead-end rules; Step 3 full `1.0 mm` FZG C-PT validation (`OP-10/11/12` + `OP-03`, `9/9` health gates).
6. **[M1-124](../../backlog/items/M1-124.md) — Target 3D casing + SRB hold-up & flow simulation (Decision 0026 / `M1-113` follow-on):** build and run the target 3D casing + spherical roller bearing case using standing defaults (`ISO 15 22220 SRB`, `420×440×260 mm`, `1000 rpm`, `2+2 L/min` unless operator supplies CAD/dims) with fixed-flow supply, head-driven drains, steady hold-up verification, and full SHA-256/config auditability.
7. **[M1-125](../../backlog/items/M1-125.md) — Bearing sink/pumping element & oil viscosity–temperature library (`M2`/`M3` essentials):** implement cleanly decoupled bearing sink/hold-up/pumping module and oil viscosity–temperature library (clear trait/schema boundaries, physical units, conservation/ledger checks), wired into the target casing case with host + GPU tests.
8. **[M1-126](../../backlog/items/M1-126.md) — End-to-end CAD-to-case workflow, auditability & ParaView/report export (`C3`/`C4`):** documented, tested pipeline from CAD/STL geometry → versioned/hashed case config → reproducible GPU simulation (full provenance: git SHA, config hash, input/output SHA-256s, solver precision/options manifest) → ParaView VTK/VTU + summary report.
9. **[M1-128](../../backlog/items/M1-128.md) — Parametric Mn12 helical protuberance gear STL generator (DIN 3960 rack-cutter envelope) & overlubricated VG 320 3D visualization (operator rulings `mn12-helical-gear`, `mn12-rack-envelope` & `mn12-true-protuberance`, 2026-12-26; [Decision 0040](0040-mn12-helical-gear.md)):** queued directly after `M1-126` without interrupting `M1-127` Wave 3 or reordering `M1-124`–`M1-126`. Reusable parametric watertight 2-manifold 3D helical gear + housing STL generator using exact DIN 3960 / ISO 21771 kinematic rack-cutter rolling envelope (`n · v_rel = 0`) with true varying-curvature trochoidal protuberance default (`0.30 mm` relief, `alpha_pr = 10°`, `rho_a0 = 6.277 mm`) + full-radius round-root trochoid option (`protuberance_mm = 0.0`, `m_n = 12 mm`, `beta = 6.5°`, `d_a1 ≈ 240 mm`, `b = 280 mm`, `i ≈ 3.8`), overlubricated ISO VG 320 GPU showcase building on `M1-127`/`M1-125`/`M1-126`, and 3D export to `review/viewer3d.html` plus concise review entry with inline 2D slices.

## Engineering Quality Bar (Mandatory Across Phase A & Phase B)

- **Architecture:** clean module boundaries, single responsibility, no flag-soup accumulation — retire superseded paths rather than stacking conditionals.
- **Reliability:** checkpoint/restart resilience, zero silent fallbacks, strict bounds/conservation/ledger checks, full local host + GPU test gates.
- **Precision:** explicit precision boundaries (FP64 state/ledgers vs validated FP32/FP16 hot loops), verified parity tolerances, deterministic/repeatable checks where feasible.
- **Auditability:** every run records code revision, full config/options, units, pre-committed acceptance rules, and SHA-256 manifests of inputs/outputs.
- **Good code:** readable, idiomatic Rust/CUDA/Python, dead-code removal, clear error messages, and focused unit + integration tests.

## Guardrails

- **Do not interrupt** in-flight `M1-127` Wave 3 work or reorder `M1-124`–`M1-126`.
- **Stay in `burn-down-mode`:** no additional speculative items beyond `M1-123`, `M1-127`, `M1-124`–`M1-126`, and `M1-128` (`M4`–`M7`, DFSPH, wall film, air coupling, learning remain deferred) unless a hard blocker stops the active path.
- **Keep `no-halt-for-operator-rulings` and `review-log-concise` in force:** proceed as recommended through the queue, record decisions in small non-blocking operator-owned PRs, and keep `review/index.html` concise.

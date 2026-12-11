# M1-011 filling and draining tank: partial result (R14/A1)

LLM-built (R14/A1 executor). No expert has reviewed it. TOLERANCES.md was committed (25cc134) before any tank record.

## Outcome

| part | status | evidence |
| --- | --- | --- |
| particle pool with slot reuse (device free stack, LIFO) | done, seen | `tests/gpu_pool.rs`: 3000-slot pool, 1.5 s run, activations > capacity, a slot seen active under two ids; records below |
| explicit u64 particle id array, ids unique across reuse | done, seen | GPU test, plus `ids.duplicate_ids_among_active = 0` in every record |
| per-step ledger supply − outflow − captured = Δ inventory | done, seen | closes on every step in every record: `tank_q55.json` 48 400/48 400 steps, `tank_flood.json` 10 400/10 400, residual 0 particles / 0 kg (tolerance 0 / 1e-12 kg) |
| fixed-flow emitter (general case data) | done, seen | supply in the window 55.008 mL/s for 55 mL/s declared (`tank_q55.json`, one-layer granularity) |
| head-driven outflow (hole in the wall, nothing prescribed) | done, seen, but the outflow is far too low (below) | `tank_q55.json` samples |
| flooding flag (declared max hold-up) | done, seen | `tank_flood.json` (160 mL/s): flagged at 0.47 s. `tank_q55.json` was also flagged (2.2 s), because the drain capacity at this resolution is below 55 mL/s |
| **Torricelli at ≥ 2 Q** | **not met** | 55 mL/s did not reach steady state (it flooded). 70 and 85 mL/s stopped on neighbour-list overflow (logs/). No steady head exists to compare |
| earlier collector record reproduces | met | `collector_fill19_f64_n1.json` at 25cc134: 242 captured = M1-007, mass balance passes. Base 27 mm rerun at ba1db3b: 4486 = M1-007 |

`comparison.json` (from `compare.py`): all_pass = false. The Torricelli and steady checks fail. The ledger, id,
flooding and collector checks pass.

![inventory and outflow against head](outflow_vs_head.png)

## Diagnosis: the drain is viscous-dominated at this resolution

- At 55 mL/s the outflow rises with the head but stays at 16.5 mL/s at a head of about 61 mm. Torricelli with
  Cd = 0.61 gives about 96 mL/s, so the implied Cd is about 0.10. A frame at 0.77 s of the 85 mL/s run
  (`logs/q85_frame_at_overflow.csv`) shows the liquid in and just above the 12 mm hole moving at 0.05–0.13 m/s
  under a 40 mm head. Free discharge would give about 0.9 m/s.
- Likely cause (LLM-built inference, consistent with decision 0007's basis): the scheme runs at full Riemann
  dissipation (β = 1, `riemann_dissipation_limiter = false`). Its numerical viscosity scales as c0·h,
  about 15 m/s × 3 mm ≈ 10⁻² m²/s, against 10⁻⁶ for water. Through a 6-particle-wide hole, the flow is then a
  creeping viscous flow (Re < 1), not an inviscid jet.
- The low-dissipation limiter is the only existing alternative. A 2 s trial at 85 mL/s blew up at step 800
  (|u| = 2.7 m/s > 0.1 c0; `logs/trial_q85_limiter.log`), the same instability as in M1-001.
- I also tried an opt-in pressure floor (no tension), in case liquid clinging to the dummy walls chokes the hole.
  It left the 85 mL/s counts unchanged and was reverted (not in this PR).
- Neighbour overflow at 70/85 mL/s: particles pair up where the jet meets the rising pool (1100 pairs closer than
  0.5 mm in the overflow frame; max count ≥ cap + 1 at caps of 192 and 256). This is a symptom of the same
  regime, with fast inflow into near-stagnant liquid. Raising `max_neighbours` only moves the failure.

The question belongs to M1-012 (dam break), which re-decides the limiter, the density treatment and particle
shifting. A Torricelli rerun is cheap with these cases (about 13 min GPU each at FP64, 2 mm). It shows whether a
new scheme gets the discharge coefficient.

## Run facts

- Device: RTX A2000 12 GB, GPU 3 (PCI 00000000:06:1c.0), CUDA_DEVICE_ORDER=PCI_BUS_ID, under gq leases.
- `tank_q55.json` and the collector record: binary 25cc134 (the 55 case at b0cafb6: max_neighbours 256). `tank_flood.json`: 0d7d413 (max_neighbours 512).
- Memory: 18 000 slots + 15 720 walls; measured 69.2 MB after allocation = 2052 B per slot or wall particle,
  including the CUDA module and context. Model: 820 B per particle (768 of it the stored neighbour list at
  192 entries), plus 176 B per fluid slot (the pool's own share is 12 B: id 8 and free-stack entry 4). At
  10⁷ slots the neighbour list dominates (7.7 GB at 192); this is M1-014's target.
- Scale residuals: the ledger and gauges read back every 200 steps (a fixed few dozen bytes), and the
  reductions are block-level atomics. Inactive slots still pass through the sort and the rates kernel. The
  end-of-run id check reads all ids to the host. Untested above 34 k particles.

# Bounded splash diagnostic with exact-wall map and guard

Proposed by the planner on 2026-12-15 (LLM-built, supervised round 6 after `agy` switch). Not yet confirmed by the operator. Amends [decision 0017](0017-exact-wall-map.md) item 3 for a diagnostic splash check.

## Context

[Decision 0017](0017-exact-wall-map.md) item 3 requires `exact_wall_map` to pass still water, the 2 mm ring, and the 0.96 s jet before any splash run. With the weight added in [M1-087](../../backlog/items/M1-087.md) (PR #201), `exact_wall_map` passes still water (0.44 % pressure error, 0 behind walls) and the 2 mm ring (`D = 0.883`, no oil in walls). On the 0.96 s unbounded jet, all three shifting regimes have now been tested:

- **Full shifting (M1-087):** with `wall_map_guard`, 0 behind plate, 0.0 % clumps, force `1.029` (kept), pressure layer `0.023` (kept), guard uses/step `0.095 %` (<= 0.1 % met), ever put back `0.59 %` (<= 1 % met), impulse `0.005 %` (<= 1 % met). Only the 0.15–0.30 s wall-gap transient (`0.029 +- 0.005`, cannot be told vs `0.0265`) and guard growth (`2.06x`, limit `1.2x`) did not pass.
- **No shifting at walls (M1-092, PR #208):** failed (18.0 % clumps, 1606 behind plate, 2.53 % ever put back, `2.13x` growth).
- **Normal-projected shifting (M1-094, PR #216):** cured clumps (`0.001 %`) and wall gap (`0.0229`), cut guard uses 18.7x (`0.0051 %/step`), but one-sided normal clipping raised wall force to `1.069` (missed `1 +- 0.05`) and velocity-driven drift in the zero-pressure expanding film still leaked 745 particles (`1.005 %` ever put back, `2.26x` growth).

Across all three shifting regimes, guard growth stays `2.06x–2.26x` because the unbounded 4 m jet plate has a zero-pressure film whose wetted area expands linearly throughout the 0.96 s run.

## Decision

1. Allow a **bounded splash diagnostic check** ([M1-097](../../backlog/items/M1-097.md), 4 mm sanity check + 2 mm to 0.30 s; not M1-035) with M1-087's `exact_wall_map: true` and `wall_map_guard: true` (full shifting; `no_shift_at_walls` and `shift_tangent_at_walls` remain off).
2. Keep `exact_wall_map` and `wall_map_guard` off by default. Do not adopt `shift_tangent_at_walls`.
3. Enforce [decision 0016](0016-order-of-wall-and-suction-work.md) item 5 on the splash run itself: the guard must behave as a metered backstop (uses/step <= 0.1 %, ever put back <= 1 %, impulse <= 1 %, and growth last 0.05 s / whole <= 1.2x) alongside the splash checks (oil in walls <= 0.5 dp, clumps < 5 %, runaway <= 1 %, torque >= 0.10 N m, window >= 1 mL).
4. If the guard fails its backstop limits in the bounded splash domain, stop pursuing `exact_wall_map` with shifting alone and evaluate either wall-normal velocity damping or semi-analytic walls (decision 0017 item 4).

## Not known

Whether the guard stays a non-growing backstop in a bounded rotating-disk housing, and whether `exact_wall_map` + `wall_map_guard` changes rim cover, torque, window oil, or runaway rate compared with M1-081's wall particles.

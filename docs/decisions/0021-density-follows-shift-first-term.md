# Density following shifting: carry `first_term` alone into the 2 mm splash check

Proposed by the planner on 2026-12-15 (LLM-built, supervised round 5 after `agy` switch). Not yet confirmed by the operator. Records a departure from Sun et al. 2019 under [decision 0013](0013-reference-guided-scheme.md).

## Context

In [M1-090](../../backlog/items/M1-090.md) (PR #202), particle shifting was identified as one of two sources of the bath thinning / spread that blocks [M1-035](../../backlog/items/M1-035.md). Sun et al. 2019 (delta-plus SPH) updates carried density with two terms when particles shift: `-rho div(s)` (`first_term`) and `-s · grad(rho)` (`both_terms`).

- In [M1-083](../../backlog/items/M1-083.md) (PR #211), `both_terms` stopped at `0.024 s` at disk walls in this wall-excluded formulation and was dropped. `first_term` alone removed closed-box bulk thinning drift (3.4 % of `none`'s drift) and removed `+32.1 kPa` false overpressure, passed still water identically, but stopped at `0.198 s` at a top-wall leak (`-1.01 MPa`) and dipped to `D = 0.7453` on the wall-particle 2 mm ring.
- In [M1-095](../../backlog/items/M1-095.md) (PR #213), host diagnosis proved no bug in `ps_density_follows_shift`: removing `none`'s `+32 kPa` false overpressure restored near-zero pressure at the top wall, allowing unprotected inward wall-normal shifting to push particles >1 spacing into the wall layers. With wall-shift protection (`no_shift_at_walls = true`), `first_term` finished the closed 4 mm box cleanly to `0.50 s` (`inner` gap drift `-0.225 pp`, `6.95 %` of `none`, limit `< 0.324 pp`; mean pressure `+0.84 +- 1.71 kPa`; deepest oil in wall `0.194` spacings; max clumps `3.83 %`), and passed the 2 mm ring with `exact_wall_map = true` (`D = 0.8676` vs `none`'s `0.8827`, band `0.75-1.25`; deepest oil in wall `0.0064` spacings) and with wall particles + `no_shift_at_walls = true` (`D = 0.7624`).

## Decision

1. Carry `density_follows_shift = first_term` (`-rho div(s)` alone, omitting `-s · grad(rho)`) forward as an opt-in into the next 2 mm splash check once wall shifting is settled ([M1-094](../../backlog/items/M1-094.md)).
2. Keep `density_follows_shift = none` as the default until the 2 mm splash check passes and scheme defaults are settled in [M1-032](../../backlog/items/M1-032.md).
3. Keep `both_terms` dropped in this wall-excluded form. Pair `first_term` with wall-normal-projected shifting (M1-094) rather than full `no_shift_at_walls` in the splash run to avoid wall clumping.

## Not known

Whether `first_term` holds up in the 2 mm splash case with moving walls and free surfaces, and how much of the splash bath spread remains from folded surface oil ([M1-093](../../backlog/items/M1-093.md), addressed separately in [M1-096](../../backlog/items/M1-096.md)). Nothing in M1-083 or M1-095 was compared with an experimental measurement.

# two_body (M1-013)

`two_gears.json`: the first data-driven N-body case (`"scene"` block, `crate::scene`). The M1-003 gear
(left, +25 rad/s) and a smooth cylinder (right, −25 rad/s, counter-rotating), each driven by its own
wall group, in one closed housing filled to 27 mm, gravity along −y. It checks the case schema and the
N-body motion path (per-body wall poses, no fluid inside either body, finite state), not physics.

Run: `particlesimulation run cases/two_body/two_gears.json --out <record.json>` (`--init-only` without a device).

Body shapes: `{"gear": {...}}` (the gear_sump gear fields) or `{"cylinder": {"centre_m", "radius_m", "length_m"}}`,
both extruded along z; `omega_rad_s` (optional) rotates a body about its own z axis after a linear `ramp_s`.

Loads (M1-018): `history` keeps the total over all moving bodies; `body_loads.bodies[k].series` holds each body's own
force, the torque about its rotation axis (`torque_axis`) and the moment about the global origin.

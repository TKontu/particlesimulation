# scene — TODO

Acceptance criteria: see [scene_architecture.md](scene_architecture.md#verification-and-acceptance).

## Cluster A — Case schema and API
- [ ] Case schema v0 (bodies, inputs, fill, regions, outputs)
- [ ] TOML/YAML parser and validator with clear error messages
- [ ] Python `Case` API mirroring the schema
- [ ] Case normalisation and hashing
- [ ] Round-trip tests

## Cluster B — CAD import
- [ ] STL/OBJ import per body
- [ ] STEP import via OpenCascade with tessellation tolerance from spacing
- [ ] Mesh checks: watertight, orientation, self-intersection
- [ ] Automatic repair for small defects; report for the rest
- [ ] Body tagging by name patterns and explicit mapping

## Cluster C — Kinematic tree
- [ ] Fixed and revolute joints, parent/child transforms
- [ ] Point velocity evaluation per body
- [ ] Nested motion (carrier → planet)
- [ ] Unit tests for transform composition

## Cluster D — Gearbox application adapter for gear-train kinematics
- [ ] Gear data model (z, module, helix, pressure angle, face width, backlash)
- [ ] Mesh-pair and fixed-member constraints
- [ ] Speed solver for multi-stage and planetary trains
- [ ] Pitch-line velocity consistency check
- [ ] Analytical ratio tests

## Cluster E — Motion profiles
- [ ] Constant, ramp, stop, table profiles
- [ ] Python script profile evaluated into tables
- [ ] Profile per phase; continuity checks

## Cluster F — Regions and fill
- [ ] Region primitives (box, cylinder, plane, surface patch, SDF volume)
- [ ] Fill by level, by volume (bisection), by region
- [ ] Region-inside-domain validation

## Cluster G — Examples and documentation
- [ ] Example cases: tank, rotating disc, single gear in sump, gear pair, planetary stage
- [ ] CAD-to-case walkthrough

## Done when
- Example cases load, validate and produce correct kinematics; all acceptance checks pass.

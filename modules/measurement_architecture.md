# measurement — Architecture

| | |
|---|---|
| Layer | Measurement & coupling |
| Origin | Borrowed (DualSPHysics gauges and flow tools; SPHinXsys contact factor) + new (provenance tags, source→sink matrix, run reports) |
| Depends on | core_runtime, scene (regions), geometry (surface meshes), fluid_solver |
| Used by | sector_phases, network_coupling, learning, validation |

## Purpose

Turn particle motion into engineering answers — computed in-kernel every step, statistically summarised, and stored compactly — including flux attributed to the last qualifying interaction.

## Scope

**In scope:** gauge types, online statistics, provenance tags and matrices, wetted-surface maps, output storage, snapshots and surface reconstruction, run reports, Python analysis API.

**Non-goals:** steady-state decision logic (sector_phases), learning datasets (learning).

## Prior art

- DualSPHysics gauges (velocity, swl, force) and flow measurement tools.
- SPHinXsys contact factor as a wetting metric on gear surfaces.
- splashsurf for particle surface reconstruction.

## Design

### Gauge types
| Gauge | Output |
|---|---|
| Region mass / volume | Oil mass, mean temperature, particle count in a region (collectors, troughs, sump) |
| Flux surface | Signed mass flux through a plane or surface patch (drains, channel sections) |
| Body load | Force and torque per body, split into pressure and viscous parts; churning torque |
| Wetted map | Per surface face: wetted time fraction, mean film/particle-layer thickness, contact factor |
| Point probe | Pressure, velocity, temperature at a point |
| Level probe | Free-surface height along a line (sump level) |
| Sub-model outputs | Mesh-zone jets and torque; bearing in/out/hold-up; film fluxes; network exchanges |

- All accumulation on device in f64; flushed at output cadence.
- Online statistics per gauge: Welford mean/variance, batch means, rotation-locked bins.

### Provenance
- Per-particle `tag_src`: updated when a body or emitter imparts momentum above a threshold (e.g. relative velocity change ≥ fraction of local tip speed), or when emitted by mesh_zone, bearings, network inlets or film emission.
- Per-particle `age`: time since leaving a case-selected region or since emission.
- **Source→sink matrix:** each flux and region gauge accumulates mass by source tag → table of shares (e.g. "collector A: 41% wheel, 22% pinion, 5% flinger").
- Report untagged mass and threshold sensitivity. Last qualifying contact measures transport history. A causal claim about removing or changing a component requires a separate controlled comparison.
- Residence-time distributions per region.

### Storage
- Zarr (or HDF5): one group per gauge with time series and statistics; provenance matrices; wetted maps on body meshes.
- Snapshots: subsampled particles (by fraction or region), compressed; VTK/VTU export on demand.
- Surface meshes via splashsurf for visualisation and wetted-area visuals.

### Run reports
- Auto-generated Markdown/HTML: case summary, key quantities with confidence intervals, provenance matrix, ledger and energy closure, plots, warnings (out-of-calibration, symmetry, steady state not reached).

### Python analysis API
- xarray datasets for gauges; helpers for comparisons across runs; ParaView state templates.

## Interfaces

- `Gauge` trait (accumulate, flush).
- `ProvenanceStage` (implements `Stage`).
- `OutputSink` (Zarr/HDF5/VTK).
- `ReportBuilder`.

## Configuration (case keys)

```toml
[[gauge]]
type = "region_mass"
name = "collector_A"
region = "collector_A_volume"

[[gauge]]
type = "flux"
name = "drain_1"
surface = "drain_1_section"

[[gauge]]
type = "body_load"
bodies = ["pinion", "wheel"]

[provenance]
enabled = true
momentum_threshold = 0.2

[output]
cadence = 1.0e-3
snapshot_fraction = 0.05
format = "zarr"
```

## Verification and acceptance

- Flux surfaces: integrated flux equals change in enclosed region mass within 0.5%.
- Body torque: rotating cylinder Couette torque within 3% of analytic.
- Provenance matrix: rows sum to 100% within round-off; synthetic labelled-source test reproduces known shares.
- GPU gauges vs CPU post-processing of full snapshots: equal within round-off.
- Report generation succeeds for all reference cases.

## Risks and open questions

- Provenance threshold choice affects attribution; needs sensitivity study and sensible defaults.
- Wetted-map definition near film faces must be consistent with wall_film.
- Output volume for long runs; cadence defaults per gauge type.

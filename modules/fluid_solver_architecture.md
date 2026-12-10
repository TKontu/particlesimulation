# fluid_solver — Architecture

| | |
|---|---|
| Layer | Physics core |
| Origin | Borrowed (SPHinXsys Riemann WCSPH and dual-criteria stepping; SPlisHSPlasH DFSPH, implicit viscosity, surface tension/adhesion; DualSPHysics shifting and density diffusion) |
| Depends on | core_runtime, geometry, materials |
| Used by | all physics and gearbox modules |

## Purpose

Advance the oil particles: density, pressure, viscosity, surface tension, adhesion, wall interaction and integration — with two interchangeable pressure schemes suited to fast splash and slow drainage respectively.

## Scope

**In scope:** SPH kernels and operators, Riemann-based weakly compressible scheme, DFSPH scheme, explicit and implicit viscosity, surface tension and adhesion, particle shifting/transport velocity, free-surface detection, wall boundary conditions using geometry contacts, time-step control, scheme handoff, multi-rate stepping.

**Non-goals:** variable resolution mechanics (adaptive_resolution), thermal equation (thermal), film (wall_film).

## Prior art

- Zhang, Hu & Adams: low-dissipation Riemann solver for weakly compressible SPH; dual-criteria time stepping.
- Bender & Koschier: divergence-free SPH (DFSPH).
- Weiler et al.: implicit viscosity for highly viscous SPH fluids.
- Akinci et al.: cohesion, curvature and adhesion forces.
- Delta-SPH density diffusion and particle shifting (DualSPHysics lineage); transport-velocity formulation (SPHinXsys).

## Design

### Common layer
- Kernel: Wendland C2 (3D) default; cubic spline optional.
- Operators: density summation (with boundary volume contributions), continuity form for WCSPH, gradient/divergence/Laplacian with kernel-gradient correction near walls and free surfaces.
- Free-surface detection: kernel completeness / divergence of position threshold; flags used by shifting, surface tension, film.
- Particle shifting: limited shifting in the bulk, disabled normal to free surfaces.

### Scheme A — Riemann WCSPH (splash phases)
- Linear equation of state with artificial sound speed c₀ ≥ 10 × max expected velocity.
- Pressure and momentum fluxes from a low-dissipation Riemann solver between particle pairs.
- Wall interaction via mirrored ghost states (geometry) with imposed wall velocity.
- Dual-criteria stepping: advective step (neighbour rebuild, boundary query) with acoustic sub-steps.

### Scheme B — DFSPH (drainage, high viscosity)
- Divergence-free solver and constant-density solver, Jacobi iterations to tolerance.
- Boundary via volume maps.
- Implicit viscosity solve (Weiler-type) for ISO VG 220–460 at low temperature.
- Larger steps limited by advective CFL.

### Viscosity
- Explicit laminar (Morris form) for Scheme A at moderate viscosity.
- Implicit for Scheme B and whenever the explicit viscous limit dominates.
- Turbulence: implicit LES by default; optional sub-particle-scale (Smagorinsky) term as an experiment.

### Surface tension and adhesion
- Cohesion + curvature (Akinci) for surface tension.
- Adhesion to walls using calibrated strength from materials, evaluated with geometry contacts.

### Time-step control
- Per-scheme limits: acoustic CFL, advective CFL, viscous (explicit only), body-force, surface-tension (capillary) limit.
- Reported to the scheduler through `max_stable_dt`.

### Scheme handoff
- Switch at phase boundaries: velocity and position carried over; density/pressure re-initialised by the target scheme's projection; short blending window to suppress transients.

### Multi-rate stepping (advanced)
- Region-based step levels (e.g. near fast-moving teeth vs bulk sump) with flux-consistent synchronisation; enabled after single-rate validation.

## Interfaces

- `PressureScheme` trait: `RiemannWcsph`, `Dfsph`.
- `ViscosityModel`, `SurfaceForceModel` traits.
- Consumes `BoundaryContacts` from geometry; exposes free-surface flags and wall shear estimates to wall_film and measurement.
- Accepts momentum/mass source terms from mesh_zone, bearings, air_coupling.

## Configuration (case keys)

```toml
[solver]
scheme = "riemann_wcsph"        # per phase override allowed
kernel = "wendland_c2"
h_ratio = 1.3
sound_speed_factor = 10.0
viscosity = "auto"              # explicit | implicit | auto
surface_tension = "akinci"
shifting = true
dfsph = { density_tol = 1e-3, divergence_tol = 1e-3, max_iter = 100 }
```

## Verification and acceptance

- Hydrostatic tank: pressure within 2% of ρgh, spurious velocity below threshold.
- Dam break (SPHERIC benchmark): front position and pressure probe histories within experimental band.
- Poiseuille and Couette flows: velocity profile error below 2%.
- Taylor–Green vortex: kinetic-energy decay rate within 5% at reference resolution.
- Rotating cylinder Couette (rotating SDF body): velocity profile and wall torque within 3% of analytic.
- Oscillating droplet: frequency within 5% of Rayleigh value.
- Scheme agreement: both schemes give the same drain-down curve within CI on a slow drainage test.
- Handoff: no pressure spike above threshold at switch (spike S4).

## Risks and open questions

- Riemann WCSPH acoustic step cost at 40–100 m/s tip speeds.
- DFSPH convergence near fast-moving boundaries.
- Whether implicit LES is adequate for churning torque at higher speeds; SPS option is an experiment.
- Scheme handoff transients (spike S4).

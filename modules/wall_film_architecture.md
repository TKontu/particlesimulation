# wall_film — Architecture

| | |
|---|---|
| Layer | Physics core |
| Origin | **New (research).** Film equations borrowed from mesh-based CFD wall-film models (e.g. OpenFOAM finite-area liquid film); particle ↔ film coupling is new |
| Depends on | core_runtime, geometry, fluid_solver, materials, thermal (optional), adaptive_resolution (optional) |
| Used by | measurement, bearings (feed from films), network_coupling (trough inflow) |

## Purpose

Represent oil layers thinner than the particle resolution as a continuous film on wall surfaces, so drainage down housing walls, along ribs and into troughs is captured correctly — the main weakness of all particle methods.

## Scope

**In scope:** thin-film equations on static body surface meshes, particle → film absorption, film → particle emission (thickening, edge separation, dripping, shear stripping), coupling with adhesion and thermal, mass ledger, film outputs.

**Later scope:** films on rotating bodies (flinger rings, gear flanks) in body frame with centrifugal and Coriolis terms.

**Non-goals:** splash-on-impact crown/droplet physics beyond simple regime rules; foam.

## Prior art

- Thin-film (lubrication-approximation) models in mesh-based CFD: depth-averaged mass and momentum on surface meshes, finite-area discretisation.
- Film separation at sharp edges: force-balance criteria (e.g. Friedrich et al.).
- Drop impingement regimes (Bai & Gosman; Stanton & Rutland) as optional splash rules.
- Analytical references: Nusselt falling film; Jeffreys drainage of a vertical plate.

## Design

### Film domain
- Surface meshes from geometry (body frame, face groups preserved).
- Film state per face: thickness h, depth-averaged velocity ū (or flux q), temperature T_f.
- Mesh quality requirements (aspect ratio, minimum angle) with remeshing of CAD surfaces into film-suitable meshes.

### Film equations
- Mass: ∂h/∂t + ∇ₛ·(h ū) = S_m (exchange with particles, sources/sinks).
- Momentum (lubrication approximation, parabolic profile):
  q = h ū = −(h³ / 3μ) (∇ₛ p_f − ρ gₜ) + (h² / 2μ) τ_gas
  with film pressure p_f = −σ ∇ₛ²h − ρ (g·n) h + p_impact.
- Energy (optional): depth-averaged temperature with wall and interface heat exchange.
- Discretisation: finite-area (finite-volume on the surface mesh), positivity-preserving thickness, explicit with sub-cycling or semi-implicit for capillary terms.

### Particle → film (absorption)
- Candidate: particle within distance d_abs of a film-enabled wall, normal velocity below threshold or impact Weber number below splash threshold.
- Transfer mass, tangential momentum and heat to the face; particle removed; ledger entry recorded.
- Splash rule (optional): above threshold, part of the mass is re-emitted as particles with regime-dependent velocities.

### Film → particle (emission)
1. **Thickening / pooling:** h > h_max (≈ 2 × local spacing) → emit particles from the film surface, mass from the face.
2. **Edge separation:** at faces adjacent to sharp edges (dihedral angle above threshold), force-balance criterion on inertia vs surface tension and gravity → emit.
3. **Dripping:** on overhanging faces (g·n > 0 into fluid side) when h exceeds a Rayleigh–Taylor-based critical thickness.
4. **Shear stripping (optional):** interfacial shear from air_coupling above threshold.

### Stability measures
- Hysteresis: separate absorption and emission thresholds.
- Emission accumulators: a face emits only when accumulated mass equals one particle mass at local resolution.
- No double counting: faces with film exclude the same volume from particle density near walls (film volume treated as part of boundary volume), or particles near film faces see the film as boundary.

### Coupling with adhesion
- Particle adhesion remains active for particles not absorbed; absorption replaces adhesion as the dominant wetting mechanism for thin layers.

## Interfaces

- `FilmStage` (implements `Stage` and `MassExchange`).
- Outputs per face: h, q, T_f, wetted flag; per region: film mass, flux across boundary edges (e.g. into troughs).
- Reads wall shear and free-surface flags from fluid_solver; gas shear from air_coupling.

## Configuration (case keys)

```toml
[film]
enabled = true
bodies = ["housing", "trough_*", "rib_*"]
h_max_factor = 2.0
absorb_distance_factor = 1.0
edge_angle_deg = 60.0
drip = true
splash_rules = false
substeps = 4
```

## Verification and acceptance

- **Nusselt falling film:** steady thickness on an inclined plane within 3% of analytic for a range of flow rates.
- **Jeffreys drainage:** thickness profile h(x, t) on a vertical plate within 5% of analytic at late times.
- **Mass ledger:** total (particles + film + held-up) conserved to round-off over long runs.
- **Edge separation:** separation onset vs published experimental data within stated band.
- **Ribbed wall into trough:** collected mass vs time matches fine-resolution particle reference within 10% and tilted-plate experiment (validation E2/E7) within 15%.
- **Transition stability:** no oscillatory absorb/emit cycling (event-rate threshold).

## Risks and open questions

- **Primary project risk:** transition stability and conservation on complex cast housings.
- Film mesh quality on CAD-derived castings; remeshing robustness.
- Choice of thresholds and their resolution dependence.
- Films on rotating bodies require body-frame formulation and may be deferred.
- Research spike S2 develops the film solver standalone before particle coupling.

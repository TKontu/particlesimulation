# materials — Architecture

| | |
|---|---|
| Layer | Scene & geometry |
| Origin | New (library and calibration workflow); adhesion models borrowed (Akinci et al.) |
| Depends on | core_runtime |
| Used by | fluid_solver, thermal, wall_film, bearings, mesh_zone, validation |

## Purpose

Provide liquid and wall properties with units and provenance. A constant-property liquid supports analytic cases. The gearbox application supplies oil presets. Reuse an adhesion calibration within its tested material, surface, temperature and resolution range.

## Scope

**In scope:** oil property models (density, viscosity, surface tension, thermal properties as functions of temperature), wall material properties (roughness, thermal, contact angle per oil), adhesion calibration workflow, versioned property database with provenance.

**Non-goals:** the force models themselves (fluid_solver), film physics (wall_film).

## Prior art

- ASTM D341 (Walther equation) for viscosity–temperature.
- ISO 3448 viscosity grades; viscosity index (ASTM D2270).
- Akinci et al. surface tension and adhesion model for SPH.
- Bosch/Stuttgart benchmark: adhesion calibrated to a 45° sessile-drop contact angle.

## Design

### Oil model
- **Viscosity:** Walther form `log10(log10(ν + 0.7)) = A − B·log10(T)`, fitted from two datasheet points (40 °C and 100 °C) or more.
- **Density:** linear in temperature from the 15 °C value and expansion coefficient.
- **Surface tension:** constant or linear in T.
- **Thermal:** specific heat and conductivity (linear in T).
- **Optional non-Newtonian:** Cross or Carreau shear-thinning for VI-improved oils; extension point for grease (Herschel–Bulkley).

### Wall model
- Material class (cast iron, steel ground, steel machined, painted, aluminium, polymer), roughness Ra, thermal conductivity and heat transfer settings.
- Contact angle per (oil, wall) pair, with measurement temperature.

### Adhesion calibration
- Adhesion strength depends on the SPH model, kernel and resolution ratio, so calibrations are keyed by `(adhesion_model, kernel, wall_spacing_ratio, oil, wall)`.
- Workflow: run a sessile-drop case, bisect adhesion strength until the simulated static contact angle matches the measured one, store the result with provenance.
- Independent check: inclined-plate drainage case not used in tuning.

### Database
- Versioned TOML/JSON files in the repository: `oils/*.toml`, `walls/*.toml`, `calibrations/*.toml`.
- Every entry carries provenance: source (datasheet, lab report, literature), date of measurement, method, uncertainty.
- Python API: `particlesimulation.materials.oil("ISO VG 320 PAO").nu(T)`.

## Interfaces

- `Liquid::properties(T) -> {rho, nu, mu, sigma, cp, k}` (device-evaluable table or polynomial).
- `Wall::properties()`.
- `Calibration::adhesion(model, kernel, ratio, oil, wall) -> f32` with fallback and warning.

## Configuration (case keys)

```toml
[oil]
name = "ISO VG 320 PAO"
temperature_mode = "field"   # or "fixed"
T_fixed = 333.15

[[wall_assignment]]
label = "housing"
wall = "cast_iron_painted"
```

## Verification and acceptance

- Walther fit reproduces datasheet viscosities within ±2% over the datasheet range.
- Sessile-drop calibration reproduces measured contact angle within ±5°.
- Calibration transfer: inclined-plate drainage film thickness within ±15% of measurement or analytic estimate.
- Missing calibration produces an explicit warning and a recorded fallback.

## Risks and open questions

- Dynamic vs static contact angle: splash involves moving contact lines; static calibration may be insufficient.
- Contact angle on cast, painted and oily surfaces varies with history; measurements need a defined surface condition.
- Grease behaviour is outside the validated scope.

# Post-M1-036 Target Casing & Real Spherical Roller Bearing (SRB) Readiness Spec (M1-113)

> **Notice (M1-075 / provenance):** All geometry decompositions, parametric defaults, calculations, codebase audits, and engineering judgements in this package are **LLM-built** (R26/A45 executor) and **not expert-reviewed**. No proprietary CAD or vendor catalogue figures were copied; only standard ISO 15 / ISO 281 / ISO 5753 conventions and public textbook SRB equations are used. No simulations were run and no GPU was used.

Reference schematic: [docs/reference/CASING.png](../../../docs/reference/CASING.png) (`1920 × 1080` px, `81,163` bytes, SHA-256 `3900b410e3228bd844ff892e47e191d77d9d64d37857af24274ea24b04465b1c`, operator-supplied under ruling `target-casing-srb`).

---

## 1. Geometry, Flow Topology & Boundary Conditions (`CASING.png`)

`docs/reference/CASING.png` shows an axial vertical cross-section (`r–z` plane, horizontal shaft axis along `z`, gravity along `-y`) of a single-stage gear/wheel housing supported on two rolling bearings with forced bearing oil supply and gravity sump drainage.

### 1.1 Mechanical & Fluid Sub-Regions

| Sub-region | Features observed in `CASING.png` | Role in SPH / boundary type |
| --- | --- | --- |
| **Hollow quill shaft & inner shaft** | Cross-hatched stepped hollow sleeve (quill) riding on an inner solid shaft extending to the right (left end has a recessed plug/key/oilway hidden-line detail). Stepped shoulder to the right of the central gear locates the gear axially. | Rotating solid wall (`omega_i` about `z`). Inner shaft bore is sealed from the oil cavity unless the left-end hidden detail is an internal feed (flagged in §6). |
| **Central gear / wheel** | Spur/helical wheel mounted on the quill slightly left of axial centre, with pitch-line dash-dot mark near top. Large radial clearance to upper casing roof and moderate clearance to sump floor. | Rotating solid wall (`omega_i` about `z`); drives splash, churning, and circumferential oil transport in the main cavity. |
| **Left & right bearing housings** | Symmetrical stepped bores supporting two double-row bearings (drawn with standard crossed-box symbols). Outboard end-covers include rectangular lip-seal / labyrinth pockets. | Stationary housing walls; outboard seal gaps (`~0.3 mm`) are sub-particle and treated as closed no-leakage walls (or zero-leakage ports) in SPH. |
| **Top-left `IN_L` & top-right `IN_R` passages** | L-shaped drilled oilways entering horizontally from the outboard upper housing walls, turning 90° downward directly above each bearing outer-ring mid-plane (consistent with an SRB W33 circumferential lubrication groove and radial oil holes). | **Fixed-flow supply inlets** (decision 0006): prescribed `Q_in_L`, `Q_in_R` with linear spin-up ramp, independent particle provenance tags (`IN_L`, `IN_R`). |
| **Bearing drain passages** | Collector recesses directly beneath the left and right bearings with downward chamfered slots/chutes opening into the lower sump, plus inboard axial clearances opening into the main gear cavity. | Gravity-driven internal return channels; oil exits each bearing both inboard (to the gear cavity) and downward through the bearing drain chutes into the sump. |
| **Main lower sump** | Deep rectangular-section lower cavity beneath the gear and between the two bearing drain walls. | Holds initial oil bath (`h_oil_init`) and dynamic hold-up; monitored by level gauges and a maximum realistic hold-up limit (`h_oil_max`) for flooding detection (decision 0006). |
| **Bottom-left `OUT` drain pipe** | Horizontal flanged drain pipe penetrating the lower-left casing wall near the sump floor invert and extending leftward to a vertical bolted flange. | **Outflow-driven gravity drain** (decision 0006): never forced to match `Q_in_L + Q_in_R`; outflow rises with sump liquid head (`Outlet` plane or decision 0015 orifice sub-model). |

### 1.2 Primary Flow Topology & Mass Ledger

```text
  IN_L (fixed Q_in_L) ──► Left SRB (W33 top feed)  ──┬──► Left bearing drain chute  ──┐
                                                     └──► Inboard splash to gear    ──┼──► Lower Sump ──► OUT (head-driven gravity drain)
  IN_R (fixed Q_in_R) ──► Right SRB (W33 top feed) ──┬──► Right bearing drain chute ──┤        ▲
                                                     └──► Inboard splash to gear    ──┘        │ (churning & wall rundown)
                                                                                          Central Gear
```

Per [decision 0006](../../../docs/decisions/0006-target-system-design-constraints.md), the per-step mass ledger is:

$$\Delta M_{\text{housing}} = M_{\text{in,L}} + M_{\text{in,R}} - M_{\text{out}} - M_{\text{excluded}}$$

Steady state is reached when `Q_out` matches `Q_in_L + Q_in_R` within tolerance without the sump level exceeding `h_oil_max` (flooding). For the reference baseline (`Q_in_L + Q_in_R = 4.0 L/min`, DN25 `OUT` pipe with `d_out = 25 mm`, `C_d = 0.62`), Torricelli capacity at `h_oil_init = 90 mm` is `21.0 L/min` (`h_head_eq = 2.45 mm` above pipe centreline), confirming a non-flooding baseline.

---

## 2. Real Spherical Roller Bearing (SRB) 3D Geometry & Kinematic Model

Because `CASING.png` is un-dimensioned, the reference baseline adopts an **ISO 15 series 22220** double-row spherical roller bearing (`d = 100 mm`, `D = 180 mm`, `B = 46 mm`, aspect ratio `B / ((D - d)/2) = 1.15`, matching the bearing box proportions in `CASING.png`). All equations in [estimate.py](estimate.py) are fully parametric for any ISO 222xx / 223xx size.

### 2.1 Parametric 3D Geometry (Symmetrical Double-Row SRB)

Given `(d, D, B, alpha, Z_r, D_w, L_w, f_osc, t_cage)`:

- **Pitch diameter:** $D_p = \frac{d + D}{2} = 140.00\text{ mm}$ ($r_p = 70.00\text{ mm}$)
- **Inner & outer raceway mid-plane contact radii:**
  $$r_i = \frac{D_p - D_w \cos\alpha}{2} = 60.64\text{ mm}, \qquad r_o = \frac{D_p + D_w \cos\alpha}{2} = 79.36\text{ mm}$$
- **Spherical outer-ring raceway radius** (sphere centred on bearing mid-plane `(0, 0, z_b)`):
  $$R_s = \frac{r_o}{\cos\alpha} = 80.58\text{ mm} \quad (\text{outer ring min wall } \tfrac{D}{2} - R_s = 9.42\text{ mm})$$
- **Roller row axial offset** from bearing mid-plane:
  $$z_c = \pm\left(R_s - \frac{D_w}{2}\right)\sin\alpha = \pm 12.34\text{ mm}$$
  With $L_w = 16.0\text{ mm}$, the two rows leave a **`8.93 mm` central axial gap** (for the floating guide ring and W33 oil entry) and **`2.78 mm` outboard margin** on each side inside $B = 46\text{ mm}$.
- **Crowned barrel-roller profile** (osculation ratio $f_{\text{osc}} = 0.97 \implies R_{\text{roller}} = f_{\text{osc}} R_s = 78.16\text{ mm}$):
  $$r_{\text{roller}}(s) = \frac{D_w}{2} - \left(R_{\text{roller}} - \sqrt{R_{\text{roller}}^2 - s^2}\right), \quad s \in \left[-\tfrac{L_w}{2}, +\tfrac{L_w}{2}\right]$$
  giving a `0.41 mm` radial crown drop at each roller end (`D_w_end = 18.18 mm`).
- **Circumferential spacing** ($Z_r = 18$ rollers/row, `36` rollers/bearing, **`72` rollers across both bearings**):
  - Pitch chord: $p_{\text{chord}} = D_p \sin(\pi / Z_r) = 24.31\text{ mm}$
  - Inter-roller chord gap (without cage): $g_{rr} = p_{\text{chord}} - D_w = 5.31\text{ mm}$
  - Roller-to-cage pocket clearance (with `t_cage = 3.0 mm` bridge): $g_{\text{cage}} = (g_{rr} - t_{\text{cage}}) / 2 = 1.16\text{ mm}$

### 2.2 Pure-Rolling Compound Kinematics

With outer ring stationary and inner ring rotating at $\omega_i$ about $+\hat{z}$, define $\gamma = \frac{D_w \cos\alpha}{D_p} = 0.13365$:

- **Cage / orbital angular speed** (about shaft axis $+\hat{z}$):
  $$\omega_c = \frac{\omega_i}{2}(1 - \gamma) = 0.4332\,\omega_i \quad (= 45.36\text{ rad/s at } 1000\text{ rpm})$$
- **Roller spin angular speed relative to the cage** (about the roller's own tilted axis $\hat{a}_r(t)$, tilted by $\pm\alpha$ from $+\hat{z}$ in the meridian plane):
  $$\omega_{r,\text{rel}} = -\frac{\omega_i D_p}{2 D_w}\left(1 - \gamma^2\right) = -3.618\,\omega_i \quad (= -378.92\text{ rad/s at } 1000\text{ rpm})$$
- **3D rigid point velocity on roller $j$** at time $t$ (roller centre $\vec{x}_{c,j}(t)$ orbiting at $\omega_c \hat{z}$):
  $$\vec{v}(\vec{x}, t) = (\omega_c \hat{z}) \times \vec{x} + \bigl(\omega_{r,\text{rel}} \hat{a}_{r,j}(t)\bigr) \times \bigl(\vec{x} - \vec{x}_{c,j}(t)\bigr)$$
  At the outer raceway mid-plane contact, $v_{\text{outer}} = \omega_c r_o + \omega_{r,\text{rel}} (D_w/2) = 0$ (verified to `4.4e-16 m/s` in `test_spec.py`); at the inner raceway mid-plane contact, $v_{\text{inner}} = \omega_c r_i - \omega_{r,\text{rel}} (D_w/2) = \omega_i r_i$ (verified to `0.0 m/s`).

### 2.3 Feature Clearance vs Particle Spacing (`dp = 0.5, 1.0, 1.5, 2.0 mm`)

Generated by `python3 -I validation/data/target_casing_srb/estimate.py` (`>= 4 dp` = **RESOLVED**, `2–4 dp` = **MARGINAL**, `< 2 dp` = **SUB-PARTICLE**):

| Feature | Gap (mm) | `dp = 2.0 mm` | `dp = 1.5 mm` | `dp = 1.0 mm` | `dp = 0.5 mm` | Verdict @ `1.0 mm` |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Main `OUT` drain bore (`d_out`) | 25.000 | 12.50 | 16.67 | 25.00 | 50.00 | **RESOLVED** |
| Bearing drain channel width | 15.000 | 7.50 | 10.00 | 15.00 | 30.00 | **RESOLVED** |
| `IN_L` / `IN_R` feed passage bore | 10.000 | 5.00 | 6.67 | 10.00 | 20.00 | **RESOLVED** |
| SRB central W33 axial gap | 8.929 | 4.46 | 5.95 | 8.93 | 17.86 | **RESOLVED** |
| SRB inter-roller chord gap (no cage) | 5.311 | 2.66 | 3.54 | 5.31 | 10.62 | **RESOLVED** |
| SRB roller-to-cage pocket gap | 1.155 | 0.58 | 0.77 | 1.16 | 2.31 | **SUB-PARTICLE** |
| Outboard labyrinth / lip seal gap | 0.300 | 0.15 | 0.20 | 0.30 | 0.60 | **SUB-PARTICLE** |
| SRB radial internal clearance (ISO CN) | 0.080 | 0.04 | 0.05 | 0.08 | 0.16 | **SUB-PARTICLE** |
| SRB EHL contact film thickness | 0.001 | 0.00 | 0.00 | 0.00 | 0.00 | **SUB-PARTICLE** |

### 2.4 Interaction with `exact_wall_map` (Decision 0017) & Sub-Particle Models (Decision 0015)

1. **What SPH + `exact_wall_map` CAN resolve:** Bulk flow through `IN_L`/`IN_R` galleries, W33 central annulus, macro pumping/churning by orbiting & spinning barrel rollers (`dp <= 1.0–1.5 mm`), axial oil ejection into the gear cavity and bearing drain chutes, gear splash, sump inventory, and `OUT` gravity drainage.
2. **What SPH CANNOT resolve (sub-particle by `1–3.5` orders of magnitude):** Roller-to-raceway EHL films (`~1 µm`), radial internal clearance (`50–110 µm`), roller-to-cage pocket lubrication films (`0.3–1.2 mm`), and outboard seal clearances (`~0.3 mm`). At the roller-raceway contact lines, adjacent `WallMap` surfaces are `< 0.1 mm` apart (well inside `2h = 1.5–6.0 mm`), so particles cannot pass through the contact line itself; they flow around the crowned roller ends and through the inter-roller/annular passages.
3. **Recommended two-tier execution strategy (honouring both `target-casing-srb` and decision 0015):**
   - **Tier A — Isolated single-SRB component rig** (`~200 × 200 × 80 mm` local box around one real 3D SRB with W33 `IN` feed and lower drain): runs at **`dp = 1.0 mm`** (dense map `1.69 GB`, fits A2000 12 GB) or **`dp = 0.5 mm`** (sparse map `~1.2 GB`, fits A2000 12 GB) with instanced compound-motion barrel rollers to measure real SRB pumping, churning torque, and inboard-vs-drain flow split.
   - **Tier B — Full target casing (`CASING.png`)** at **`dp = 2.0 mm`** (or `1.5 mm` with sparse `WallMap`): runs on RTX A2000 12 GB (`18–24 h/s` at `2.0 mm`) either with resolved cageless SRB rollers (inter-roller gap `2.7–3.5 dp`) or with a calibrated decision 0015 SRB port/resistance sub-model validated against Tier A.

---

## 3. Read-Only Codebase Readiness Audit

Audited at base commit `3e7aecdb` across `crates/particlesimulation/src/{scene.rs,case.rs,wall_map.rs,kinematics.rs,wcsph.rs,gear_sump.rs,pool.rs}` and `scripts/render_2d_slices.py`.

### 3.1 Already Supported (No Solver Changes Needed)

- **Multi-body `SceneCase` with per-body loads and `InvoluteGear`:** `SceneCase` supports multiple rigid bodies (`case.rs:55-60, 109-120`), including `Shape::InvoluteGear` (`case.rs:57`; `gear_sump.rs:198-200`), per-body force/moment/torque logging (`scene.rs:684-685`; `wcsph.rs:1240`), and meshing-gear validation (`scene.rs:128-133, 522-611`).
- **Multi-emitter / multi-outlet `DevicePool` core:** `DevicePool::new` already accepts slices `&[Emitter]`, `&[Outlet]`, and `&[LevelGauge]` (`pool.rs:389-391, 418-456`), with fixed-flow ramped `Emitter` (`pool.rs:70-80`), head-driven `Outlet` planes (`pool.rs:86-97`), monotone `u64` particle `ids` (`pool.rs:12-13, 425, 447`), and an exact per-step device mass ledger (`pool.rs:24-27`).
- **Validated `f32` `exact_wall_map` + `wall_map_guard` + `wall_map_ksum_lattice` scheme:** Rest-frame per-group `WallMap` lookup (`wall_map.rs:317-330`; `wcsph.rs:1437-1451, 1851-1882`) transforms fluid particles into each moving body's frame without rebuilding maps each step.
- **2D gear rendering in `render_2d_slices.py`:** `gear_polygon_xy_mm()` (`scripts/render_2d_slices.py:155-246`) already renders both `"gear"` and `"involute_gear"` in `xy` and `xz`.

### 3.2 Bounded Extensions Required for Target Casing + Real SRB

| # | Area | Exact location(s) | Current limitation | Minimal bounded extension |
| --- | --- | --- | --- | --- |
| 1 | **`MAX_BODIES` cap** | `case.rs:23, 223`; `scene.rs:113-114` | `MAX_BODIES = 64`. Two double-row SRBs (`2 × 36 = 72` rollers) + 2 inner rings + 2 cages + shaft + central gear = **78+ moving bodies**, which is rejected today. | Raise `MAX_BODIES` (e.g. `256`) **and** support **instanced prototype `WallMap`s** so all 72 identical barrel rollers share one `WallMap` buffer in VRAM (`7 MB` instead of `530 MB` at `1.0 mm`). |
| 2 | **Compound planetary + tilted-axis kinematics** | `kinematics.rs:12-22, 69-100`; `case.rs:109-120, 186-188`; `wcsph.rs:1189, 1664-1687, 1858-1869` | `RotatingBody` only rotates about a fixed axis through a fixed `origin_m`, and `BodySpec::motion()` hard-codes `axis: [0.0, 0.0, 1.0]`. SRB rollers orbit at `omega_c` about `+z` while spinning at `omega_r_rel` about their own moving axis tilted by `±alpha`. | Add a 2-level `PlanetaryBody` (or `KinematicTransform` returning `(R(t), x_c(t), omega_total(t), alpha_total(t), a_c(t))`) used by `wcsph::Solver::map_pose` / `launch_map_rates` and `ps_wall_kinematics`. |
| 3 | **General 3D revolved / CSG / mesh `WallShape` & housing** | `wall_map.rs:31-40, 55-64, 67-91`; `case.rs:55-60`; `scene.rs:81, 250-276` | `WallShape` only has `Outside` (box), `Box`, `Cylinder`, `OutsideCylinder`; `SceneCase.housing` is a plain rectangular `Housing`; `scene.rs:257` refuses `Gear` / `InvoluteGear` for `exact_wall_map`. Cannot represent stepped casing, L-shaped `IN` bores, drain chutes, flanged `OUT` pipe, spherical raceways, or barrel rollers. | Add general SDF / triangle-mesh / revolved-profile + CSG `WallShape` (plus extruded 2D gear `WallShape` from M1-036) feeding the existing `WallMap` ray/lattice builder; allow non-box `Housing` in `SceneCase`. |
| 4 | **Close-contact rolling-element validation** | `scene.rs:120-134, 522-611` | `SceneCase::validate()` rejects any two non-box bodies closer than one kernel support `2h` unless they are a meshing gear pair. SRB rollers sit `< 0.1 mm` from raceways and `~1–5 mm` from cage/neighbours. | Add a `BearingAssembly` / close-clearance kinematic exemption (analogous to `validate_meshing_pair`) verifying zero solid penetration over a cage revolution without requiring `2h` separation. |
| 5 | **Multi-inlet fixed supply, head-driven `OUT`, & pool headroom** | `scene.rs:67-76, 85, 164-194, 631-641`; `pool.rs:70-97, 389-390` | `SceneCase` only exposes a single `Circulation` with one box `Window` and one `ReturnFlow`, and sets `PoolLayout::new(n, n)` (`scene.rs:635`) with **zero spare capacity** for net hold-up growth when `Q_in > Q_out` transiently. No decision 0015 orifice sub-model yet. | Expose `emitters: Vec<Emitter>` (`IN_L`, `IN_R`), `outlets: Vec<Outlet>` (`OUT`, optional bearing-drain gauges), configurable `pool_capacity` (`> n_initial` for hold-up headroom), flooding threshold `h_oil_max`, and decision 0015 item 2a orifice drain option. |
| 6 | **Multi-inlet provenance & flow-path tracking** | `pool.rs:12-13, 425, 447`; `scene.rs:787-791` | `DevicePool` assigns unique `u64` `ids` but stores no per-particle `source_id` (`u8`/`u16` for initial sump vs `IN_L` vs `IN_R`) or `birth_time_s`, and only writes 5 frame dumps. | Add compact `source_id` (`u8`) and `birth_time_s` (`f32`) per pool slot, incremented on emission and tallied per outlet at drain time to report `IN_L`/`IN_R`/sump shares and residence-time histograms (decision 0006). |
| 7 | **Narrow-band sparse `WallMap`** | `wall_map.rs:24-26, 333-354`; `wcsph.rs:1982` | Dense `WallMap` hits `MAX_MAP_NODES = 19.17 M` (`1.07 GB`) at `2.0 mm` (`54.4 M` nodes / `3.05 GB`), exceeds M1-110 `4 GiB` cap at `1.5 mm` (`7.10 GB`), and exceeds 24 GB VRAM at `1.0 mm` (`22.93 GB`). | Implement narrow-band (`±2h`) block-sparse `WallMap` (e.g. `8×8×8` active bricks + hash/page table) so `1.5 mm` (`2.93 GB`) fits A2000 12 GB and `1.0 mm` (`6.60 GB`) fits RTX 3090 24 GB. |
| 8 | **Axial `y–z` (`r–z`) slice & SRB rendering** | `scripts/render_2d_slices.py:275-480` | Only renders `xy` and `xz` slices of box housings, cylinders, boxes, and gears. No `yz` (`r–z`) axial section matching `CASING.png`, no revolved casing outline, no `IN`/`OUT` port markers, and no orbiting/tilted SRB rollers. | Add a `draw_geometry_yz()` axial-section view (matching `CASING.png` orientation) plotting casing profile, `IN_L`/`IN_R`/`OUT` ports, bearing rings, and roller projections coloured by `source_id` (operator ruling `review-2d-particle-figures`). |

---

## 4. Resource, VRAM & Wall-Time Estimate (RTX A2000 12 GB vs RTX 3090 24 GB)

Generated by `python3 -I validation/data/target_casing_srb/estimate.py` (**LLM-built estimate, not a measurement**).

- **Fluid inventory (baseline):** `7.38 L` (`6.37 kg` at `864 kg/m³`; `35.0 mm` gear immersion in `90 mm` sump depth).
- **Throughput basis:**
  - RTX A2000 12 GB (measured in git, `exact_wall_map` at `2 mm`): **`2.75 M`** fluid-particle-steps/s ([validation/runs/M1-109/summary.json](../../runs/M1-109/summary.json), 1.0 s splash) to **`3.59 M`** fluid-particle-steps/s ([validation/runs/M1-035/step1_summary.json](../../runs/M1-035/step1_summary.json), 0.3 s start-up).
  - RTX 3090 24 GB (**estimated, unmeasured**): conservative `2.5×` bandwidth-ratio scaling over A2000 (936 vs 288 GB/s derated). Per operator ruling 2026-12-12, use RTX A2000 by default and request a 3090 only when VRAM exceeds 12 GB.
- **Time step:** Exact `scene.rs:336-358` CFL (`h = 1.5 dp`, `v_max = 17.28 m/s` at `1000 rpm`, `c0 = 172.8 m/s`, `cfl = 0.25`; acoustic CFL binds at all four spacings).

### 4.1 `WallMap` Memory & GPU VRAM Fit (`14` `f32` fields/node, `step = dp/2`)

| `dp` (mm) | Fluid particles | Casing dense map (GB) | 72× rollers un-instanced (GB) | 1× instanced roller (GB) | Total dense VRAM (GB) | Dense GPU fit | Sparse maps (GB) | Total sparse VRAM (GB) | Sparse GPU fit |
| ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| 2.0 | 0.92 M | 3.05 | 0.14 | 0.002 | 4.61 | **A2000 12 GB OK** (needs M1-110 `4 GiB` cap) | 1.65 | 2.47 | **A2000 12 GB OK** |
| 1.5 | 2.19 M | 7.10 | 0.29 | 0.004 | 10.26 | **A2000 12 GB tight** (exceeds `4 GiB` cap) | 2.93 | 4.40 | **A2000 12 GB OK** |
| 1.0 | 7.38 M | 22.93 | 0.53 | 0.007 | 32.15 | **EXCEEDS 24 GB** | 6.60 | 10.72 | **3090 24 GB ONLY** |
| 0.5 | 59.02 M | 177.75 | 2.64 | 0.037 | 245.97 | **EXCEEDS 24 GB** | 26.38 | 56.95 | **EXCEEDS 24 GB** (multi-GPU / isolated rig only) |

### 4.2 Wall-Time Estimate (`n = 1000 rpm`, `v_max = 17.28 m/s`)

| `dp` (mm) | Fluid particles | `c0` (m/s) | `dt` (µs) | Steps / 1.0 s | RTX A2000 (1.0 s) | RTX 3090 est. (1.0 s) | RTX A2000 (5.0 s transient, mid) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2.0 | 0.92 M | 172.8 | 3.95 | 253.4 k | **18.1 .. 23.6 h** | 7.2 .. 9.4 h | 104.1 h |
| 1.5 | 2.19 M | 172.8 | 2.96 | 337.9 k | **57.1 .. 74.5 h** | 22.8 .. 29.8 h | 329.0 h |
| 1.0 | 7.38 M | 172.8 | 1.97 | 506.8 k | 288.9 .. 377.3 h | 115.6 .. 150.9 h | 1,665.5 h |
| 0.5 | 59.02 M | 172.8 | 0.99 | 1,013.7 k | 4,622.6 .. 6,036.3 h | 1,849.1 .. 2,414.5 h | 26,647.3 h |

---

## 5. Missing Dimensions & Operating Parameters from `CASING.png`

`docs/reference/CASING.png` is an un-dimensioned schematic. All missing parameters are catalogued in [baseline_params.csv](baseline_params.csv) with `status = missing_from_drawing` and summarised below so implementation can start with explicit, easily updated defaults:

| Group | Missing parameter(s) | Assumed reference default | Why it matters / how to resolve |
| --- | --- | --- | --- |
| **SRB designation** | ISO series & bore size (`d, D, B, alpha, Z_r, D_w, L_w`), cage type, W33 groove/hole count | ISO 15 `22220` (`100/180/46 mm`, `alpha = 10°`, `Z_r = 18/row`, `D_w = 19 mm`, `L_w = 16 mm`) | Sets inter-roller gap, body count (`4 Z_r`), and bearing oil throughput. Confirm target ISO designation with operator. |
| **Casing 3D envelope** | Interior height `H_y`, axial length `L_z`, **transverse width `W_x`** (not visible in 2D `r–z` section), circular vs box cross-section, internal ribs/baffles | `420 × 440 × 260 mm` interior, `200 mm` bearing span | Controls sump volume, fluid particle count, and `WallMap` memory. Request CAD / STEP or 3-view dimensions. |
| **Central gear / wheel** | Tip/root diameters, face width, tooth count/module/helix angle, axial offset from mid-plane | `d_a = 330 mm`, `b = 65 mm` (smooth/spur placeholder) | Sets `v_max` (hence acoustic `dt`), churning torque, and splash onto bearing walls. |
| **Shaft & left-end detail** | Inner shaft OD, quill steps, and whether the left-end hidden-line feature is a blind plug/key or an internal oil gallery | `d_shaft_in = 74 mm`; left-end feature treated as closed | If the left-end detail is a third oil port, it changes the inlet topology and mass ledger. |
| **Ports & drains** | `IN_L`/`IN_R` bore diameter & nozzle angle, bearing drain slot width & azimuthal arc, `OUT` pipe ID, invert height & downstream back-pressure | `d_in = 10 mm`, `w_bdrain = 15 mm`, `d_out = 25 mm` (DN25), `y_out_inv = 10 mm`, atmospheric discharge | Controls gravity drain curve (`Q_out(h)`), steady hold-up, and whether bearing pockets back up. |
| **Outboard seals** | Seal type (lip vs labyrinth), radial clearance, and whether zero leakage is assumed | `h_seal_gap = 0.30 mm`, zero leakage (closed boundary) | Sub-particle; must be modelled as closed wall or decision 0015 port. |
| **Operating point & fluid** | Shaft speed `n` & rotation direction, `Q_in_L`, `Q_in_R`, initial sump level `h_oil_init`, flooding limit `h_oil_max`, oil grade & operating temperature (`rho, nu`) | `1000 rpm`, `2.0 + 2.0 L/min`, `h_oil_init = 90 mm`, `h_oil_max = 180 mm`, ISO VG 100 @ 40 °C (`864 kg/m³`, `95 mm²/s`) | Directly governs `dt` (via `v_tip`), steady hold-up, and total GPU hours. |

---

## 6. Files & Verification

| File | Purpose |
| --- | --- |
| `docs/reference/CASING.png` | Operator-supplied target casing cross-section schematic (tracked unchanged, SHA-256 verified) |
| `validation/data/target_casing_srb/baseline_params.csv` | 39-row parametric baseline table with explicit `missing_from_drawing` / `derived` / `repo_measured` / `estimated` flags |
| `validation/data/target_casing_srb/estimate.py` | Stdlib-only SRB geometry/kinematics, feature resolution, dense vs sparse `WallMap` memory, and A2000/3090 wall-time estimator |
| `validation/data/target_casing_srb/test_spec.py` | Stdlib-only self-check suite (9 tests: PNG integrity, CSV schema & derived consistency, SRB bounds, pure-rolling kinematics, drain non-flooding, `WallMap` caps, CLI run) |

```sh
python3 -I validation/data/target_casing_srb/estimate.py
python3 -I validation/data/target_casing_srb/test_spec.py
```

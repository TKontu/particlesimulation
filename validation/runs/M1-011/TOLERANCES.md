# M1-011 declared tolerances (written and committed before any Torricelli comparison was run)

LLM-built (R14/A1 executor). No expert has reviewed these. The commit that adds this file comes before the
commit that adds the tank run records, so the git history shows the order.

## Case (cases/tank_drain)

- Open-top box tank, interior 40 × 40 × 100 mm, lattice spacing dp = 2 mm, water-like liquid (ρ0 = 1000 kg/m³,
  μ = 1e-3 Pa s), c0 = 15 m/s, dummy-particle walls 3 layers (6 mm) thick.
- Drain: a 12 × 12 mm square hole (6 × 6 lattice columns) through the 6 mm floor, centred at (12, 20) mm.
  Geometric outlet area A = 1.44e-4 m². Outflow is not prescribed: liquid leaves under its own head.
- Supply: one fixed-flow emitter, 12 × 12 mm, at z = 90 mm, emitting downward; Q = 55, 70 and 85 mL/s for the
  Torricelli runs and 160 mL/s for the flooding run. Ramp 0.05 s.
- FP64 particle maths (`wcsph.precision = "f64"`), guard readback interval 50 steps.
- Drain capture: a particle leaves the pool when it crosses the outlet plane (z = −6 mm, the bottom face of the
  floor) moving downward, anywhere within ±40 mm of the hole centre. That rectangle covers the whole underside of
  the tank. Liquid that clings to the underside and creeps sideways is still outflow. The hole itself stays 12 × 12 mm.
  This was set after a 0.5 s smoke run in which 14 such particles escaped. No Torricelli figure had been computed then.

## Head and Torricelli

- **Head** h = (mean over the steady window of the two side-strip level gauges) − z_outlet, z_outlet = −6 mm
  (the outlet plane, the bottom face of the floor: free discharge from a short square-edged hole). Gauge level =
  count of active particles in the strip box × dp³ / strip area. The strips are 40 × 8 mm along the two y walls,
  away from the jet and the hole.
- **Torricelli:** h_T = (Q / (Cd A))² / (2 g), g = 9.81 m/s².
- **Cd, declared basis: calibrated on one run.** Cd = Q_70 / (A √(2 g h_70)) from the Q = 70 mL/s run. With this Cd,
  the law is tested by predicting the head at the other two flows, 55 and 85 mL/s. So the check is that h scales as
  Q² at a constant discharge coefficient. Literature gives Cd ≈ 0.61 for a sharp-edged orifice. A square-edged
  hole whose length is 0.5 of its width behaves close to that, because the flow does not reattach. At 6 particles
  across the hole, the realised SPH value is not expected to equal 0.61. So 0.61 is reported for information and
  is not the acceptance basis.
- **Plausibility (pass/fail, declared):** 0.5 ≤ Cd(calibrated) ≤ 1.0.

| check | criterion (pass if) | basis |
| --- | --- | --- |
| steady state at 55, 70, 85 mL/s | record verdict `steady`: over the last 1.5 s \|Q_out / Q_in − 1\| ≤ 5 % and \|ΔV\| ≤ 2 % of the mean inventory | decision 0006 (steady state = outflow matches supply within a declared tolerance) |
| Torricelli at 55 mL/s | \|h_sim − h_T\| / h_T ≤ 10 % with the calibrated Cd | 10 % on h is 5 % on Q at a given head. This is the same as the steady outflow tolerance, and above the gauge noise of a 2 mm lattice (one particle layer in the strip = 2 mm of level, averaged over ~150 samples) |
| Torricelli at 85 mL/s | same, 10 % | same |
| Cd plausibility | 0.5 ≤ Cd ≤ 1.0 | sharp-edged orifice 0.61 up to a well-rounded entry about 0.98 |
| ledger | every step: particle residual (Δ active) − (emitted − drained − captured) = 0, and residual in kg ≤ 1e-12 kg; steps checked = steps run | exact counting (constant particle mass) |
| ids | no duplicate id among active slots (every record, and the GPU test across slot reuse); GPU test: activations > capacity, and a slot seen active under two ids | decision 0007 item 2 |
| flooding | the 160 mL/s run is flagged `flooding` (inventory > max hold-up 1.12e-4 m³, i.e. a 70 mm level) | supply above the drain capacity at the maximum hold-up (about 107 mL/s at Cd 0.61) |
| integrity | no non-finite, no escaped particle, no emit deficit, max \|u\| ≤ 0.1 c0 (run stops otherwise) | as earlier runs |
| collector reproduction | the 1 mm, 19 mm collector case at the head (FP64, N = 1) captures exactly the M1-007 count (242), and its mass balance passes | the pool code is not active without a pool. Any difference is reported |

A miss is reported and diagnosed. It is not re-declared.

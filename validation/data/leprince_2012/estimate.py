#!/usr/bin/env python3
"""ESTIMATE (not a measurement) of particles, memory and run time for the recommended point. LLM-built."""
import math

LX, LZ, LY = 0.394, 0.266, 0.104      # housing inside, m (2020 thesis)
AXIS, R, B = 0.138, 0.0805, 0.025     # axis above floor (2016 thesis); disk 1
LEVEL = AXIS - 0.75 * R               # oil depth, h/R = 0.25
C0 = 10 * 2 * math.pi * 1000 / 60 * R  # decision 0012: c0 >= 10 x the rim speed
DT_REF = 1.362e-5 * 50 / 2e-3         # dt*c0/dp of the 1.29M-particle dam break, validation/runs/M1-014
RATE = 6.11e6                         # all-particle-steps/s, same run, f64, RTX 3090
BYTES = 755                           # per particle, pooled lists, validation/runs/M1-014/step3
T = 3.0                               # s simulated: 1 s start-up + 2 s averaging (assumption)

fluid = LX * LY * LEVEL               # bath; the collector tank and the immersed disk are not subtracted
walls = 2 * (LX * LZ + LX * LY + LZ * LY) + 2 * math.pi * R * (R + B) + 0.05   # box, disk, tank (guess 0.05 m2)
print(f"oil depth {LEVEL * 1e3:.1f} mm, bath {fluid * 1e3:.2f} L, c0 {C0:.0f} m/s")
print("dp_mm  fluid_M  wall_M  total_M  mem_GB  dt_s      steps_k  hours_3s  across_disk")
for dp in (2e-3, 1.5e-3, 1e-3, 0.75e-3):
    nf, nw = fluid / dp**3, 3 * walls / dp**2          # three wall layers
    dt = DT_REF * dp / C0
    n, steps = nf + nw, T / dt
    print(f"{dp * 1e3:5.2f}  {nf / 1e6:7.2f}  {nw / 1e6:6.2f}  {n / 1e6:7.2f}  {n * BYTES / 1e9:6.2f}  {dt:.2e}  "
          f"{steps / 1e3:7.0f}  {n * steps / RATE / 3600:8.0f}  {B / dp:11.0f}")
print(f"bath level lost without returning the collected oil: {177.5e-6 / (LX * LY) * 1e3:.1f} mm/s; "
      f"per 192 mL tank filling: {192e-6 / (LX * LY) * 1e3:.1f} mm")

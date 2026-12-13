# splash_collector (M1-050)

`splash_collector.json`: a smooth disk (161 x 25 mm, 1000 rpm) dips into an oil bath and throws oil through the open window of a fixed tank.
The oil that enters the window is counted and returned to the bath. Geometry: the first operating point of
`validation/data/leprince_2012/README.md`. Coarse (4 mm, 0.5 s), to show that the case works. **Do not compare its flow with the measurement.**
Rules for that comparison: `validation/runs/M1-050/RULES.md`.

```sh
particlesimulation run cases/splash_collector/splash_collector.json --out record.json --frames frames/   # --init-only: no GPU
```

- **Frame:** x across (near wall 0), y up, z along the shaft. The disk turns about +z, so its rim leaves the bath on the tank side.
- **Distances from the axis** are those of the rig: level 60.4 mm below, window 130 mm away, 20 to 115 mm above, 40 mm wide.
- **Axis:** 134 mm from the near wall and 136.4 mm above the floor (sources: 135 and 138), so that level and window plane fall on lattice planes.
  For 3, 2 and 1.5 mm use level 78 mm and axis 138.4 mm, and raise the window with it.
- **Tank:** 80 x 266 x 64 mm, floor to ceiling. This size is our assumption; the sources give none. No shaft (shape unknown).
- **Return:** behind the tank, 16 mm above the level, over 24 x 72 mm. The rig does not return the oil: it fills 192 mL per measurement.

## The `circulation` block of a scene

- `window`: rectangle in a face of a fixed `box` body, `normal` pointing into it, one kernel support (3 spacings) inside the face edges. The wall behind it is open.
  A particle that crosses it inwards counts once and leaves the bath. One that slips in at the edge of the opening is counted one spacing behind it.
- `return` (optional): flow = (counted - returned) / `averaging_s`, at most `max_flow_m3_s`. It never returns more than was counted.
- `gauges`: boxes; level = liquid volume in the box over its x-z area.
- `readback_interval_steps`: how often count and gauges are read and the return is updated.

The record holds all of it under `scene.circulation`. A run that stops is recorded with its reason and last frame, and exits with an error.

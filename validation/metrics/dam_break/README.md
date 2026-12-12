# Dam-break scores (decision 0012 item 1)

LLM-built (M1-031). `dam_break_scores.py` scores sensor-1 histories of the Lobovský H = 300 mm case on front speed, pressure impulse, sensor-area peak and the pressure after the
impact, with the raw peak as a diagnostic. The rules are in [DEFINITIONS.md](DEFINITIONS.md). Caller: the before/after comparison of each scheme change in M1-032.

```
# needs numpy and scipy
python3 validation/metrics/dam_break/dam_break_scores.py --check
# one history; leave out --area if the run has no 4.2 mm probe (the peak is then not scored)
python3 validation/metrics/dam_break/dam_break_scores.py HISTORY.csv --spacing 0.005 --c0 50 --area pa_s1_pa
# the same with a run record: spacing, c0 and the early stop are read from it
python3 validation/metrics/dam_break/dam_break_scores.py HISTORY.csv --record RECORD.json --area pa_s1_pa
# run sets
python3 validation/metrics/dam_break/dam_break_scores.py --manifest validation/runs/M1-031/manifest.json --out validation/runs/M1-031/summary.json
```

- A history is a CSV (optionally gzipped) with `t_s`, `front_x_m` and the pressure columns in Pa, from release, sampled every step.
- New runs need the 4.2 mm area probe (`sensor_diameter_m`), a record to at least 88 ms after arrival, and several runs per setting: one run is one draw from a spread (M1-021).
- Manifest: `sets`, each with `name`, `item`, `scheme`, `spacing_m`, `c0_m_s`, `probes` (label to column) and `runs` (`run`, `history`, `stopped`). Paths are relative to the repository.
  Optional: `record` per run, the run record; it then replaces `stopped`; `reach_gap_spacings` per set; `front_history` or `recorded_front` (`speed`, `reached_wall`, `source`) per run when the history does not hold the front from release.
- **With a run record the script refuses any other case** than Lobovský H = 300 mm (tank, column, density, gravity, sensor-1 position and diameter). Without one nothing is checked:
  the caller must know the case and the early stop.
- The script reuses the functions and reference files of M1-012, M1-026 and M1-027, so those folders must stay.

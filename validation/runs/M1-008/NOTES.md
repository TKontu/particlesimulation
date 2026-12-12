# M1-008: fresh-checkout reproduction of the fill comparison (run notes)

LLM-built (R25/A7 executor): the run, the comparison and this text. No expert has reviewed them.

## Declared before the runs

- **Revision under test:** 2ebf53a, cloned from the public GitHub URL into a new directory. No file copied in, no code edit.
- **Case:** `cases/gear_sump/gear_sump_collector.json` with its defaults (f64, guard interval 1, stored neighbour list),
  through the `--fill-pair 0.019 0.027` command in `cases/gear_sump/README.md`.
- **Primary reference:** `validation/runs/M1-007/full/collector_fill{19,27}_f64_n1.json` and their CSVs (revision 2f27072). This is the
  newest committed full-length pair of this case at default settings. M1-011 has a newer 19 mm record (25cc134, also 242 captured) but
  no 27 mm record; the M1-014 records of this case stop at 0.12 s.
- **Second reference:** `validation/runs/M1-004/fill_pair/` (revision 81788d7), the original comparison.
- **Fields, compared exactly:** case digest, particle count (total and fluid), steps, revolutions in the window, captured count and
  mass, remaining count, count and mass balance errors, the run's pass flag, the 27 − 19 mm difference in particles, and the
  capture CSV byte for byte.
- **Reported, not compared:** device, elapsed time, peak device memory. The device is shared, so the time is not a benchmark.
- **Mass balance:** initial = remaining + captured, exactly in particles and within the case's 1e-12 kg.
- A difference is reported as it is. Nothing is tuned and no run is repeated to remove one.

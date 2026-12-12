#!/usr/bin/env python3
"""Compare second_reading.csv with the first reading; exit 1 if any point differs by more than read_err. LLM-built."""
import csv
import sys
from pathlib import Path

here = Path(__file__).parent
first = {r["id"]: r for n in ("flow_measured.csv", "churning_measured.csv") for r in csv.DictReader(open(here / n))}
worst, bad, n = {}, 0, 0
for s in csv.DictReader(open(here / "second_reading.csv")):
    r = first[s["id"]]
    d = float(s["value"]) - float(r["value"])
    ok = abs(d) <= float(r["read_err"]) + 1e-9
    n, bad = n + 1, bad + (not ok)
    worst[r["quantity"]] = max(worst.get(r["quantity"], 0), abs(d))
    print(f"{s['id']} {r['item']:12s} {r['quantity']:16s} first {r['value']:>6s} second {s['value']:>6s} "
          f"diff {d:+.3f} stated +-{r['read_err']} {'ok' if ok else 'OUTSIDE'}")
print(f"{n} points, {bad} outside the stated reading error; largest difference: "
      + ", ".join(f"{k} {v:.3f}" for k, v in worst.items()))
sys.exit(bad > 0)

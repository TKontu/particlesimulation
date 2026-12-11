#!/usr/bin/env python3
"""M1-020: surge front from DualSPHysics PartVTK CSVs (<out>/parts/Fluid_*.csv) -> <out>/front.csv.
Front = max x of fluid with z < 12.5 mm: the two lowest particle rows (wall particle line at z = 0, first fluid row
at z = dp), the counterpart of our y < front_band_m = 10 mm with the wall face at y = 0. LLM-built (R24/A5)."""
import glob, sys
out = sys.argv[1]
with open(f"{out}/front.csv", "w") as fo:
    fo.write("t_s,front_x_m\n")
    for f in sorted(glob.glob(f"{out}/parts/Fluid_[0-9]*.csv")):
        lines = open(f).read().splitlines()
        t = float(lines[1].split(";")[0])
        k = next(i for i, l in enumerate(lines) if l.startswith("Pos.x"))
        xmax = None
        for l in lines[k + 1:]:
            p = l.split(";")
            if len(p) < 3:
                continue
            x, z = float(p[0]), float(p[2])
            if z < 0.0125 and (xmax is None or x > xmax):
                xmax = x
        fo.write(f"{t},{'' if xmax is None else xmax}\n")

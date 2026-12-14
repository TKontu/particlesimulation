#!/usr/bin/env python3
"""Case file of M1-058 with the no-penetration correction: case91.py SPACING_MM OUT_Def.xml END_S FRAME_S on|off. LLM-built.
Everything comes from validation/runs/M1-058/make_case.py; "on" adds one parameter, "off" gives its text unchanged."""
import pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "M1-058"))
from make_case import case, disk_points, void_points, write_points

AFTER, ADDED = '<parameter key="SlipMode" value="2" />', '<parameter key="NoPenetration" value="1" />'


def text(dp, end, frame, on):
    t = case(dp, "mdbc", end, frame)
    if not on:
        return t
    line = next(q for q in t.splitlines(keepends=True) if AFTER in q)
    assert t.count(AFTER) == 1 and "NoPenetration" not in t
    return t.replace(line, line + line.replace(AFTER, ADDED))


if __name__ == "__main__":
    dp, out = float(sys.argv[1]) / 1000, pathlib.Path(sys.argv[2]).resolve()
    assert sys.argv[5] in ("on", "off")
    out.write_text(text(dp, float(sys.argv[3]), float(sys.argv[4]), sys.argv[5] == "on"))
    write_points(out.parent / "disk_points.vtk", disk_points(dp))
    write_points(out.parent / "void_points.vtk", void_points(dp))

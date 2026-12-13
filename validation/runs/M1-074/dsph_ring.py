"""The ring of M1-056 in DualSPHysics v5.4.0 (LLM-built; RULES.md, note of 2026-12-13). `dsph_ring.py RAW 4mm|2mm`; $DSPH = the installed package (read only); needs a leased GPU.
Same places as couette.rs: rings of particles, three wall layers each side. The axis is x, periodic. Case text is ours; option names from the documentation of v5.4.0."""
import math
import os
import re
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

NU, RHO, OMEGA, R1, C = 0.103545 / 885, 885.0, 104.71975511965977, 0.0805, 100.0
END, EVERY = 0.028, 0.0004
CENTRE = 0.2                                                                     # the axis lies at y = z = 0.2, away from negative places


def node(tag, *children, **a):
    e = ET.Element(tag, {k: str(v) for k, v in a.items()})
    e.extend(children)
    return e


def at(tag, *p):
    return node(tag, **{k: "%.9g" % v for k, v in zip("xyz", p)})


def rings(radii, dp, nx):
    out = []
    for r in radii:
        n = round(2 * math.pi * r / dp)
        out += [((k + 0.5) * dp, CENTRE + r * math.cos(2 * math.pi * i / n), CENTRE + r * math.sin(2 * math.pi * i / n)) for k in range(nx) for i in range(n)]
    return out


def vtk(path, pts, polys=None):
    with open(path, "w") as f:
        f.write(f"# vtk DataFile Version 3.0\nring of M1-074\nASCII\nDATASET POLYDATA\nPOINTS {len(pts)} float\n")
        f.writelines("%.9g %.9g %.9g\n" % p for p in pts)
        if polys is None:
            polys, kind = [(i,) for i in range(len(pts))], "VERTICES"
        else:
            kind = "POLYGONS"
        f.write(f"{kind} {len(polys)} {sum(len(p) + 1 for p in polys)}\n")
        f.writelines(" ".join(map(str, (len(p), *p))) + "\n" for p in polys)


def surface(path, r2, dp, nx):
    """both cylinders as 1440 flat strips, longer than the period; the winding faces the oil"""
    pts, polys, n = [], [], 1440
    for r, out in ((R1, True), (r2, False)):
        b = len(pts)
        for i in range(n):
            a = 2 * math.pi * i / n
            pts += [(x, CENTRE + r * math.cos(a), CENTRE + r * math.sin(a)) for x in (-4 * dp, (nx + 4) * dp)]
        for i in range(n):
            p, q = b + 2 * i, b + 2 * ((i + 1) % n)
            quad = (p, q, q + 1, p + 1)                                          # normal (0, e_theta) x (+x) = away from the axis
            polys.append(quad if out else quad[::-1])
    vtk(path, pts, polys)


def case(dp, nx, r2):
    pad = 3 * dp
    lo, hi = CENTRE - r2 - pad - dp, CENTRE + r2 + pad + dp
    points = lambda f: node("drawfilevtk", node("polyselec"), file=f)
    def drawn(f):
        e = points(f)
        e[0].text = "points"
        return e
    const = [at("gravity", 0, 0, 0)] + [node(k, value=v) for k, v in dict(rhop0=RHO, gamma=7, coefsound=10, coefh=0.8660254, cflnumber=0.2).items()]
    const += [node("speedsystem", value=C / 10, auto="false"), node("hswl", value=0.1, auto="false"), node("speedsound", value=0, auto="true")]
    main = node("mainlist", node("setdrawmode", mode="full"), node("setfrdrawmode", auto="true"), node("setmkbound", mk=0), drawn("outer.vtk"), node("setmkbound", mk=1), drawn("inner.vtk"),
                node("setmkfluid", mk=0), drawn("oil.vtk"), node("setfrdrawmode", auto="false"))
    definition = node("casedef", node("constantsdef", *const), node("mkconfig", boundcount=240, fluidcount=9),
                      node("geometry", node("definition", at("pointref", dp / 2, 0, 0), at("pointmin", -2 * dp, lo, lo), at("pointmax", (2 * nx + 6) * dp, hi, hi), dp=dp), node("commands", main)),
                      node("normals", node("norgeometry", node("geometryfile", file="walls.vtk"))),
                      node("motion", node("objreal", node("begin", mov=1, start=0), node("mvrot", node("vel", ang=OMEGA), at("axisp1", 0, CENTRE, CENTRE), at("axisp2", 1, CENTRE, CENTRE), id=1, duration=100, anglesunits="radians"), ref=1)))
    run = dict(SavePosDouble=1, TimeMax=END, TimeOut=EVERY, StepAlgorithm=2, ViscoTreatment=3, Visco="%.8g" % NU, DensityDT=2, Boundary=2, SlipMode=2, RhopOutMin=400, RhopOutMax=2000, XPeriodicIncZ=0)
    top = node("case", definition, node("execution", node("parameters", *(node("parameter", key=k, value=v) for k, v in run.items()),
               node("simulationdomain", node("posmin", x="default", y="default - 0.02", z="default - 0.02"), node("posmax", x="default", y="default + 0.02", z="default + 0.02")))))
    ET.indent(top)
    return ET.tostring(top, encoding="unicode") + "\n"


def place(f, oil, dp, nx, walls):
    """move the oil back in the start file; every particle must then be where couette.rs puts it"""
    b = bytearray(f.read_bytes())
    k = b.index(b"RRAY" + struct.pack("<I", 4) + b"Posd") + 20
    n, size = struct.unpack_from("<II", b, k)
    assert size == 24 * n == 24 * (len(oil) + sum(map(len, walls.values()))), (n, len(oil), {a: len(v) for a, v in walls.items()})
    x = np.frombuffer(b, "<f8", 3 * n, k + 8).reshape(n, 3)
    x[-len(oil):, 0] -= (nx + 4) * dp
    want = np.vstack([np.array(v) for v in (oil, *walls.values())])
    d, j = cKDTree(x).query(want)
    assert d.max() < 1e-6 and len(set(j)) == n
    struct.pack_into("<d", b, b.index(b"CasePosMax") + 14, x[:, 0].max())          # the stored extent, from which the domain is made
    f.write_bytes(b)


def main():
    raw, size = Path(sys.argv[1]).resolve(), sys.argv[2]
    assert len(sys.argv) > 3 or os.environ.get("CUDA_VISIBLE_DEVICES"), "no lease: CUDA_VISIBLE_DEVICES is unset"
    dp, nx = float(size[0]) / 1e3, 12
    r2 = R1 + 8 * dp
    d = raw / f"dsph_ring_{size}"
    (d / "case").mkdir(parents=True)
    oil = rings([R1 + (k + 0.5) * dp for k in range(8)], dp, nx)
    vtk(d / "oil.vtk", [(x + (nx + 4) * dp, y, z) for x, y, z in oil])          # GenCase drops wall particles about one spacing from oil: drawn beside the walls, moved back by `place`
    vtk(d / "inner.vtk", rings([R1 - (k + 0.5) * dp for k in range(3)], dp, nx))
    vtk(d / "outer.vtk", rings([r2 + (k + 0.5) * dp for k in range(3)], dp, nx))
    surface(d / "case/walls.vtk", r2, dp, nx)
    (d / "ring_Def.xml").write_text(case(dp, nx, r2))
    b = Path(os.environ["DSPH"]) / "bin/linux"
    env = dict(os.environ, LD_LIBRARY_PATH=str(b))

    def tool(exe, *a):
        r = subprocess.run([str(b / exe), *a], cwd=d, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        (d / (exe.split("_")[0] + ".log")).write_text(r.stdout)
        print(exe, r.returncode, flush=True)
        return r.returncode
    assert tool("GenCase_linux64", "ring_Def", "case/ring", "-save:all", "-threads:4") == 0
    place(d / "case/ring.bi4", oil, dp, nx, {"inner": rings([R1 - (k + 0.5) * dp for k in range(3)], dp, nx), "outer": rings([r2 + (k + 0.5) * dp for k in range(3)], dp, nx)})
    print(re.findall(r"<particles .*?>", (d / "case/ring.xml").read_text())[0])
    if len(sys.argv) > 3:
        return                                                                   # "make": case files only, no device
    tool("DualSPHysics5.4_linux64", "-gpu", "case/ring", "run", "-stable")
    tool("PartVTK_linux64", "-dirdata", "run/data", "-savecsv", "csv/p", "-onlytype:-all,+fluid", "-vars:-all,+idp,+vel,+rhop")


if __name__ == "__main__":
    main()

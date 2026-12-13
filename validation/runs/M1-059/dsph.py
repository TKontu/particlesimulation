"""DualSPHysics v5.4.0 on the particle sets of M1-059 (LLM-built). Runs the installed package ($DSPH, read only); needs a leased GPU.
GenCase places particles on its lattice only, so it makes walls, normals and particle counts, and the liquid is then moved in the written start file."""
import csv
import json
import os
import re
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

import setups as st

SPEED_FACTOR, WALL_LAYERS = 10, 3
FLUID = dict(StepAlgorithm=2, ViscoTreatment=3, Visco="0.000001", DensityDT=2)      # symplectic; laminar, 1 mm2/s; Fourtakas density diffusion
WALLS = dict(Boundary=2, SlipMode=2)                                                # mirrored values from normals, no slip
LIMITS = dict(SavePosDouble=1, CoefDtMin=0.0001, RhopOutMin=500, RhopOutMax=2000)   # liquid inside walls must neither be excluded nor stop the time step
ROOM = dict(posmin=(0.01, 0.01, 0.05), posmax=(0.01, 0.01, 0.5))                    # the domain is this much larger than the particles on each side [m]


def node(tag, *children, **attributes):
    """element; a child that is a string becomes its text"""
    e = ET.Element(tag, {k: str(v) for k, v in attributes.items()})
    e.text = "".join(c for c in children if isinstance(c, str)) or None
    e.extend(c for c in children if not isinstance(c, str))
    return e


def at(tag, p):
    return node(tag, **{k: v if isinstance(v, str) else f"{v:.9g}" for k, v in zip("xyz", p)})


def block(a, b):
    return node("drawbox", node("boxfill", "solid"), at("point", a), at("endpoint", b))


def surface(*corners):
    return node("drawquadri", *(at("point", c) for c in corners))


def case(liquid_box, end, every, nopen, g):
    """liquid_box: the box of setups.box; else the flat plate of setups.plate with one liquid particle.
    Left out: what the format documentation gives as default, i.e. Wendland kernel, density diffusion constant 0.1, no shifting."""
    d = st.DP
    n = st.NX if liquid_box else 12
    L, eps, top, low = n * d, d / 100, (st.NZ + 4) * d, -WALL_LAYERS * d            # eps keeps box edges clear of particle places
    wall, liquid = node("setmkbound", mk=0), node("setmkfluid", mk=0)
    if liquid_box:
        depth = st.NZ * d
        drawn = [wall, block([low + eps] * 3, (L - low - eps, L - low - eps, top - eps)), node("setmkvoid"), block([eps] * 3, (L - eps, L - eps, top - eps)),
                 liquid, block([eps] * 3, (L - eps, L - eps, depth - eps))]
        # floor, then the walls at x = 0, x = L, y = 0 and y = L; each winding faces the liquid
        faces = [surface((0, 0, 0), (L, 0, 0), (L, L, 0), (0, L, 0)), surface((0, 0, 0), (0, L, 0), (0, L, top), (0, 0, top)), surface((L, 0, top), (L, L, top), (L, L, 0), (L, 0, 0)),
                 surface((0, 0, 0), (0, 0, top), (L, 0, top), (L, 0, 0)), surface((L, L, 0), (L, L, top), (0, L, top), (0, L, 0))]
    else:
        depth, m = d, 6 * d
        drawn = [wall, block((eps, eps, low + eps), (L - eps, L - eps, -eps)), liquid, block((m + eps, m + eps, 2 * d + eps), (m + d - eps, m + d - eps, 3 * d - eps))]
        faces = [surface((-L, -L, 0), (2 * L, -L, 0), (2 * L, 2 * L, 0), (-L, 2 * L, 0))]
    constants = [at("gravity", (0, 0, g))] + [node(k, value=v) for k, v in dict(rhop0=st.RHO, gamma=7, coefsound=SPEED_FACTOR, coefh=0.8660254, cflnumber=0.2).items()]
    constants += [node("speedsystem", value=st.C / SPEED_FACTOR, auto="false"), node("hswl", value=depth, auto="false"), node("speedsound", value=0, auto="true")]
    grid = node("definition", at("pointref", [d / 2] * 3), at("pointmin", [-2.9 * d] * 3), at("pointmax", (L + 2.9 * d, L + 2.9 * d, top + d)), dp=d)
    commands = node("mainlist", node("setdrawmode", mode="full"), node("setactive", drawpoints="true", drawshapes="false"), *drawn,
                    node("setshapemode", "actual | bound"), node("setdrawmode", mode="face"), node("setactive", drawpoints="false", drawshapes="true"),
                    node("setmkbound", mk=0), *faces, node("shapeout", file="walls"))
    numbers = dict(TimeMax=end, TimeOut=every, **FLUID, **WALLS, NoPenetration=int(nopen), **LIMITS)
    domain = node("simulationdomain", *(at(k, [f"default {'-' if k == 'posmin' else '+'} {v}" for v in size]) for k, size in ROOM.items()))
    top_node = node("case",
                    node("casedef", node("constantsdef", *constants), node("mkconfig", boundcount=240, fluidcount=9), node("geometry", grid, node("commands", commands)),
                         node("normals", node("norgeometry", node("geometryfile", file="[CaseName]_walls_Actual.vtk")))),
                    node("execution", node("parameters", *(node("parameter", key=k, value=v) for k, v in numbers.items()), domain)))
    ET.indent(top_node)
    return ET.tostring(top_node, encoding="unicode") + "\n"


def arrays(b):
    """{name: (offset of the data, count)} of the two arrays changed here"""
    out = {}
    for name, size in (("Posd", 24), ("Vel", 12)):
        k = b.index(b"RRAY" + struct.pack("<I", len(name)) + name.encode()) + 8 + len(name) + 8
        count, total = struct.unpack_from("<II", b, k)
        assert total == count * size, name
        out[name] = (k + 8, count)
    return out


def run(name, end, every, nopen, g=0.0, liquid_box=False, x=None, u=None):
    """x, u: positions and velocities of the liquid, nearest first to the GenCase place (None: as made). Returns t, pos, vel, rho, log facts."""
    d = st.RAW / "dsph" / name
    key = json.dumps([end, every, nopen, g, liquid_box, None if x is None else np.round(x, 12).tolist(), None if u is None else np.asarray(u).tolist()])
    if not ((d / "key").exists() and (d / "key").read_text() == key):
        assert os.environ.get("CUDA_VISIBLE_DEVICES"), "no lease: CUDA_VISIBLE_DEVICES is unset"
        shutil.rmtree(d, ignore_errors=True)
        (d / "case").mkdir(parents=True)
        bin_ = Path(os.environ["DSPH"]) / "bin/linux"
        env = dict(os.environ, LD_LIBRARY_PATH=str(bin_))
        (d / f"{name}_Def.xml").write_text(case(liquid_box, end, every, nopen, g))

        def tool(exe, *a):
            r = subprocess.run([str(bin_ / exe), *a], cwd=d, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            (d / (exe.split("_")[0] + ".log")).write_text(r.stdout)
            return r.returncode
        assert tool("GenCase_linux64", f"{name}_Def", f"case/{name}", "-save:-all,+bi", "-threads:4") == 0, d
        f = d / "case" / f"{name}.bi4"
        b = bytearray(f.read_bytes())
        ar = arrays(b)
        (px, n), (pv, _) = ar["Posd"], ar["Vel"]
        pos, vel = np.frombuffer(b, "<f8", 3 * n, px).reshape(n, 3), np.frombuffer(b, "<f4", 3 * n, pv).reshape(n, 3)
        nb = int(re.search(r'<particles np="(\d+)" nb="(\d+)"', (d / "case" / f"{name}.xml").read_text())[2])
        if x is not None:
            order = np.lexsort(np.round(pos[nb:] / st.DP - 0.5).astype(int).T)  # by z, then y, then x
            mine = np.lexsort(np.round(st.box().x / st.DP - 0.5).astype(int).T) if liquid_box else np.arange(1)
            assert len(order) == len(x)
            if liquid_box:
                assert np.allclose(pos[nb:][order], st.box().x[mine], atol=1e-7)
            pos[nb:][order] = np.asarray(x)[mine]
            if u is not None:
                vel[nb:][order] = np.asarray(u)[mine]
        f.write_bytes(b)
        code = tool("DualSPHysics5.4_linux64", "-gpu", f"case/{name}", "run", "-stable")
        tool("PartVTK_linux64", "-dirdata", "run/data", "-savecsv", "csv/p", "-onlytype:-all,+fluid", "-vars:-all,+idp,+vel,+rhop")
        (d / "exit").write_text(str(code))
        (d / "key").write_text(key)
    log = (d / "DualSPHysics5.4.log").read_text()
    t, frames = [], []
    for f in sorted((d / "csv").glob("p_[0-9]*.csv")):
        rows = [r for r in csv.reader(f.open(), delimiter=";") if r]
        h = next(i for i, r in enumerate(rows) if r[0].strip().startswith("Pos"))
        t.append(float(rows[1][0]))
        head = [c.split(" ")[0].strip() for c in rows[h]]
        a = np.array([[float(v) for v in r if v.strip()] for r in rows[h + 1:]])
        col = {c: a[:, k] for k, c in enumerate(c for c in head if c)}
        o = np.argsort(col["Idp"])
        frames.append({k: v[o] for k, v in col.items()})
    steps = re.findall(r"Steps of simulation[. ]*: *(\d+)", log)
    return {"t": np.array(t), "frames": frames, "exit": int((d / "exit").read_text()), "steps": int(steps[-1]) if steps else None,
            "mode": re.findall(r"(?:No Penetration|SlipMode|Boundary)=.*", log)}

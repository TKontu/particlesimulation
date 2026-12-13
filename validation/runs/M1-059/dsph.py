"""DualSPHysics v5.4.0 on the particle sets of M1-059 (LLM-built). Runs the installed package ($DSPH, read only); needs a leased GPU.
GenCase places particles on its lattice only, so it makes walls, normals and particle counts, and the liquid is then moved in the written start file."""
import csv
import json
import os
import re
import shutil
import struct
import subprocess
from pathlib import Path

import numpy as np

import setups as st

T = """<?xml version="1.0" encoding="UTF-8" ?>
<case>
    <casedef>
        <constantsdef>
            <gravity x="0" y="0" z="{g}" /><rhop0 value="1000" /><rhopgradient value="2" /><hswl value="{depth}" auto="false" /><gamma value="7" />
            <speedsystem value="{cs}" auto="false" /><coefsound value="10" /><speedsound value="0" auto="true" /><coefh value="0.8660254" /><cflnumber value="0.2" />
        </constantsdef>
        <mkconfig boundcount="240" fluidcount="9" />
        <geometry>
            <definition dp="{dp}"><pointref x="{p}" y="{p}" z="{p}" /><pointmin x="{lo}" y="{lo}" z="{lo}" /><pointmax x="{hi}" y="{hi}" z="{zhi}" /></definition>
            <commands><mainlist>
                <setshapemode>actual | bound</setshapemode>
                <setactive drawpoints="true" drawshapes="false" />
                <setdrawmode mode="full" />
{points}
                <setactive drawpoints="false" drawshapes="true" />
                <setdrawmode mode="face" />
                <setmkbound mk="0" />
{faces}
                <shapeout file="walls" />
            </mainlist></commands>
        </geometry>
        <normals active="true"><norgeometry><geometryfile file="[CaseName]_walls_Actual.vtk" /><distanceh v="2" /></norgeometry></normals>
    </casedef>
    <execution><parameters>
        <parameter key="SavePosDouble" value="1" /><parameter key="Boundary" value="2" /><parameter key="SlipMode" value="2" /><parameter key="NoPenetration" value="{nopen}" />
        <parameter key="StepAlgorithm" value="2" /><parameter key="Kernel" value="2" /><parameter key="ViscoTreatment" value="3" /><parameter key="Visco" value="0.000001" />
        <parameter key="ViscoBoundFactor" value="1" /><parameter key="DensityDT" value="2" /><parameter key="DensityDTvalue" value="0.1" /><parameter key="Shifting" value="0" />
        <parameter key="CoefDtMin" value="0.0001" /><parameter key="TimeMax" value="{end}" /><parameter key="TimeOut" value="{every}" />
        <parameter key="RhopOutMin" value="500" /><parameter key="RhopOutMax" value="2000" />
        <simulationdomain><posmin x="default - 0.01" y="default - 0.01" z="default - 0.05" /><posmax x="default + 0.01" y="default + 0.01" z="default + 0.5" /></simulationdomain>
    </parameters></execution>
</case>
"""


def draw(kind, a, b):
    f = lambda p: " ".join(f'{n}="{v:.9g}"' for n, v in zip("xyz", p))
    return f'                <set{kind} />\n                <drawbox><boxfill>solid</boxfill><point {f(a)} /><endpoint {f(b)} /></drawbox>'


def quad(*p):
    return "                <drawquadri>" + "".join(f'<point x="{a:.9g}" y="{b:.9g}" z="{c:.9g}" />' for a, b, c in p) + "</drawquadri>"


def case(liquid_box, end, every, nopen, g):
    """liquid_box: the box of setups.box; else the flat plate of setups.plate with one liquid particle"""
    d = st.DP
    n = st.NX if liquid_box else 12
    L, eps, top = n * d, d / 100, (st.NZ + 4) * d
    if liquid_box:
        pts = [draw('mkbound mk="0"', [-3 * d + eps] * 3, [L + 3 * d - eps] * 2 + [top - eps]), draw("mkvoid", [eps] * 3, [L - eps] * 2 + [top - eps]),
               draw('mkfluid mk="0"', [eps] * 3, [L - eps] * 2 + [st.NZ * d - eps])]
        faces = [quad((0, 0, 0), (L, 0, 0), (L, L, 0), (0, L, 0)), quad((0, 0, 0), (0, L, 0), (0, L, top), (0, 0, top)), quad((L, 0, top), (L, L, top), (L, L, 0), (L, 0, 0)),
                 quad((0, 0, 0), (0, 0, top), (L, 0, top), (L, 0, 0)), quad((L, L, 0), (L, L, top), (0, L, top), (0, L, 0))]
    else:
        m = 6 * d
        pts = [draw('mkbound mk="0"', [eps, eps, -3 * d + eps], [L - eps, L - eps, -eps]), draw('mkfluid mk="0"', [m + eps, m + eps, 2 * d + eps], [m + d - eps, m + d - eps, 3 * d - eps])]
        faces = [quad((-L, -L, 0), (2 * L, -L, 0), (2 * L, 2 * L, 0), (-L, 2 * L, 0))]
    return T.format(g=g, depth=st.NZ * d if liquid_box else d, cs=st.C / 10, dp=d, p=d / 2, lo=-2.9 * d, hi=L + 2.9 * d, zhi=top + d, points="\n".join(pts), faces="\n".join(faces),
                    nopen=int(nopen), end=end, every=every)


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

#!/usr/bin/env python3
"""DualSPHysics v5.4 case file for the splash collector of M1-050/M1-051: make_case.py SPACING_MM mdbc|dbc OUT_Def.xml [END_S] [FRAME_S]. LLM-built.

Our own case text; option names from the documentation shipped with v5.4.0. Axes: DualSPHysics x = our x, y = our z (along the shaft), z = our y (up)."""
import math, os, sys

NU, RHO, OMEGA, RAMP = 0.103545 / 885, 885.0, 104.71975511965977, 0.1
R, WIDTH, WALL, LAYERS = 0.0805, 0.025, 0.012, 3                # tank wall 12 mm at both spacings


def geometry(dp):
    """Same numbers as cases/splash_collector (4 mm) and M1-051/make_cases.py (2 mm). Our solver cuts the housing to whole spacings; so does this."""
    up = 0.002 if dp < 0.003 else 0.0
    size = [math.floor(v / dp * (1 + 1e-9)) * dp for v in (0.394, 0.104, 0.266)]
    return dict(size=size, level=0.076 + up, axis=(0.134, 0.052, 0.1364 + up), tank=((0.264, 0.020), (0.344, 0.084)),
                window=((0.032, 0.072), (0.1564 + up, 0.2514 + up)))


def case(dp, wall, end, frame):
    g = geometry(dp)
    (sx, sy, sz), (ax, ay, az) = g["size"], g["axis"]
    ((x0, y0), (x1, y1)), ((wy0, wy1), (wz0, wz1)) = g["tank"], g["window"]
    p = lambda tag, *v: "<%s x=\"%.7g\" y=\"%.7g\" z=\"%.7g\" />" % (tag, *v)
    box = lambda fill, a, b, extra="": f"<drawbox><boxfill>{fill}</boxfill>{p('point', *a)}{p('endpoint', *b)}{extra}</drawbox>"
    quad = lambda *q: "<drawquadri>" + "".join(p("point", *v) for v in q) + "</drawquadri>"
    # A wall particle gets its normal only from surfaces whose winding faces the liquid, so every face names its liquid side (+1 or -1 along its axis).
    def rect(axis, side, at, u, v):
        """face at coordinate `at` of `axis`; u, v = ranges on the next two axes in cyclic order"""
        if u[1] - u[0] < 1e-9 or v[1] - v[0] < 1e-9:
            return ""
        c = [(u[0], v[0]), (u[1], v[0]), (u[1], v[1]), (u[0], v[1])][::side]
        pts = []
        for m, n in c:
            q = [0.0] * 3
            q[axis], q[(axis + 1) % 3], q[(axis + 2) % 3] = at, m, n
            pts.append(q)
        return quad(*pts)
    ix0, ix1, iy0, iy1 = x0 + WALL, x1 - WALL, y0 + WALL, y1 - WALL
    room = (ix0, ix1, iy0, iy1)
    # An odd number of wall layers (4 mm) leaves the middle one at equal distance from both faces. It must look at the bath, not into the empty tank,
    # so the inner surface used for the normals is moved by a thousandth of a spacing. No effect at 2 mm (six layers). See RULES.md, note of 2026-12-13.
    tie = dp * 1e-3 if round(WALL / dp) % 2 else 0.0
    ix0, ix1, iy0, iy1 = ix0 + tie, ix1 - tie, iy0 + tie, iy1 - tie
    X, Y, Z = (0, sx), (0, sy), (0, sz)
    def with_hole(side, x, ya, yb):
        return (rect(0, side, x, (ya, yb), (0, wz0)) + rect(0, side, x, (ya, yb), (wz1, sz)) + rect(0, side, x, (ya, wy0), (wz0, wz1)) + rect(0, side, x, (wy1, yb), (wz0, wz1)))
    faces = [rect(0, 1, 0, Y, Z), rect(0, -1, sx, Y, Z), rect(1, 1, 0, Z, X), rect(1, -1, sy, Z, X), rect(2, 1, 0, X, Y), rect(2, -1, sz, X, Y),   # housing
             with_hole(-1, x0, y0, y1), rect(0, 1, x1, (y0, y1), Z), rect(1, -1, y0, Z, (x0, x1)), rect(1, 1, y1, Z, (x0, x1)),                       # tank, outside
             with_hole(1, ix0, iy0, iy1), rect(0, -1, ix1, (iy0, iy1), Z), rect(1, 1, iy0, Z, (ix0, ix1)), rect(1, -1, iy1, Z, (ix0, ix1)),           # tank, inside
             rect(1, 1, wy0, (wz0, wz1), (x0, ix0)), rect(1, -1, wy1, (wz0, wz1), (x0, ix0)),                                                         # window edges
             rect(2, 1, wz0, (x0, ix0), (wy0, wy1)), rect(2, -1, wz1, (x0, ix0), (wy0, wy1))]
    ix0, ix1, iy0, iy1 = room
    pad = LAYERS * dp + dp / 2
    e = dp * 1e-3
    cyl = lambda r, half, extra="": f"<drawcylinder radius=\"{r:.7g}\">{p('point', ax, ay - half, az)}{p('point', ax, ay + half, az)}{extra}</drawcylinder>"
    normals = "" if wall == "dbc" else """
        <normals active="true">
            <norgeometry>
                <geometryfile file="[CaseName]_walls_Actual.vtk" />
                <distanceh v="2" />
            </norgeometry>
        </normals>"""
    return f"""<?xml version="1.0" encoding="UTF-8" ?>
<!-- M1-058 (R25/A36): splash collector of M1-050 for DualSPHysics v5.4.0, {dp * 1e3:g} mm, walls: {wall}. Written by make_case.py (LLM-built). -->
<case>
    <casedef>
        <constantsdef>
            <gravity x="0" y="0" z="-9.81" />
            <rhop0 value="{RHO:g}" />
            <rhopgradient value="2" />
            <hswl value="0" auto="true" />
            <gamma value="7" />
            <speedsystem value="{OMEGA * R:.6g}" auto="false" />
            <coefsound value="20" />
            <speedsound value="0" auto="true" />
            <coefh value="0.866025" />
            <cflnumber value="0.2" />
        </constantsdef>
        <mkconfig boundcount="240" fluidcount="9" />
        <geometry>
            <definition dp="{dp:g}">
                {p('pointref', dp / 2, dp / 2, dp / 2)}
                {p('pointmin', -pad, -pad, -pad)}
                {p('pointmax', sx + pad, sy + pad, sz + pad)}
            </definition>
            <commands>
                <mainlist>
                    <setshapemode>actual | bound</setshapemode>
                    <setdpctes ctecylindernumsides="360" />
                    <setactive drawpoints="true" drawshapes="false" />
                    <setdrawmode mode="full" />
                    <!-- everything wall, then the room, then the oil up to the level -->
                    <setmkbound mk="0" />
                    {box('solid', [e - LAYERS * dp] * 3, (sx + LAYERS * dp - e, sy + LAYERS * dp - e, sz + LAYERS * dp - e))}
                    <setmkvoid />
                    {box('solid', (e, e, e), (sx - e, sy - e, sz - e))}
                    <setmkfluid mk="0" />
                    {box('solid', (e, e, e), (sx - e, sy - e, g['level'] - e))}
                    <!-- no oil in the disk or closer than 0.49 spacings to it: the same start state as in our solver -->
                    <setmkvoid />
                    <drawfilevtk file="void_points.vtk"><polyselec>points</polyselec></drawfilevtk>
                    <!-- tank with its inside and its window -->
                    <setmkbound mk="1" />
                    {box('solid', (x0 + e, y0 + e, e), (x1 - e, y1 - e, sz - e))}
                    <setmkvoid />
                    {box('solid', (ix0 + e, iy0 + e, e), (ix1 - e, iy1 - e, sz - e))}
                    {box('solid', (x0 + e, wy0 + e, wz0 + e), (ix0 + e, wy1 - e, wz1 - e))}
                    <setmkbound mk="2" />
                    DISK
                    <!-- wall surfaces, for the normals only -->
                    <setactive drawpoints="false" drawshapes="true" />
                    <setdrawmode mode="face" />
                    <setmkbound mk="0" />
                    {(chr(10) + ' ' * 20).join(f for f in faces)}
                    {cyl(R, WIDTH / 2)}
                    <shapeout file="walls" />
                </mainlist>
            </commands>
        </geometry>{normals}
        <!-- turns so that the bottom of the disk moves towards the tank (+x) -->
        <motion>
            <objreal ref="2">
                <begin mov="1" start="0" />
                <mvrotace id="1" duration="{RAMP}" anglesunits="radians" next="2">
                    <ace ang="{OMEGA / RAMP:.10g}" />
                    <velini ang="0" />
                    {p('axisp1', ax, 0, az)}
                    {p('axisp2', ax, 1, az)}
                </mvrotace>
                <mvrot id="2" duration="100" anglesunits="radians">
                    <vel ang="{OMEGA:.10g}" />
                    {p('axisp1', ax, 0, az)}
                    {p('axisp2', ax, 1, az)}
                </mvrot>
            </objreal>
        </motion>
    </casedef>
    <execution>
        <parameters>
            <parameter key="SavePosDouble" value="0" />
            <parameter key="Boundary" value="{1 if wall == 'dbc' else 2}" />
            <parameter key="SlipMode" value="2" />
            <parameter key="NoPenetration" value="0" />
            <parameter key="StepAlgorithm" value="2" />
            <parameter key="Kernel" value="2" />
            <parameter key="ViscoTreatment" value="3" />
            <parameter key="Visco" value="{NU:.8g}" />
            <parameter key="ViscoBoundFactor" value="1" />
            <parameter key="DensityDT" value="2" />
            <parameter key="DensityDTvalue" value="0.1" />
            <parameter key="Shifting" value="0" />
            <parameter key="CoefDtMin" value="0.05" />
            <parameter key="TimeMax" value="{end:g}" />
            <parameter key="TimeOut" value="{frame:g}" />
            <parameter key="RhopOutMin" value="700" />
            <parameter key="RhopOutMax" value="1300" />
        </parameters>
    </execution>
</case>
""".replace("DISK", """<setfrdrawmode auto="true" />
                    <drawfilevtk file="disk_points.vtk"><polyselec>points</polyselec></drawfilevtk>
                    <setfrdrawmode auto="false" />""")


def disk_points(dp):
    """Wall particles of the disk: three closed shells 0.5, 1.5 and 2.5 spacings below its surface, each of rings about one spacing apart.
    Nested GenCase cylinders left holes in the outer shell (RULES.md, second note of 2026-12-13)."""
    ax, ay, az = geometry(dp)["axis"]
    out = []

    def ring(r, y, turn):
        n = max(1, round(2 * math.pi * r / dp))
        out.extend((ax + r * math.cos(2 * math.pi * (i + turn) / n), y, az + r * math.sin(2 * math.pi * (i + turn) / n)) for i in range(n))
    for k in range(LAYERS):
        r, h = R - (k + 0.5) * dp, WIDTH / 2 - (k + 0.5) * dp
        n = max(1, round(2 * h / dp))
        for j in range(1, n):
            ring(r, ay - h + 2 * h * j / n, 0.5 * (j % 2))
        m = round(r / dp)
        for side in (-1, 1):
            for j in range(m + 1):
                ring(r * j / m, ay + side * h, 0.0)
    return out


def void_points(dp):
    """Cell centres below the level that our solver leaves empty for the disk: in it or closer than 0.49 spacings. GenCase's own cylinder cuts too roughly."""
    g = geometry(dp)
    ax, ay, az = g["axis"]
    out = []
    for k in range(round(g["level"] / dp)):
        for j in range(round(g["size"][1] / dp)):
            for i in range(round(g["size"][0] / dp)):
                x, y, z = (i + 0.5) * dp, (j + 0.5) * dp, (k + 0.5) * dp
                if math.hypot(max(math.hypot(x - ax, z - az) - R, 0), max(abs(y - ay) - WIDTH / 2, 0)) < 0.49 * dp:
                    out.append((x, y, z))
    return out


def write_points(path, pts):
    with open(path, "w") as f:
        f.write(f"# vtk DataFile Version 3.0\npoints of M1-058\nASCII\nDATASET POLYDATA\nPOINTS {len(pts)} float\n")
        f.writelines("%.8g %.8g %.8g\n" % p for p in pts)
        f.write(f"VERTICES {len(pts)} {2 * len(pts)}\n")
        f.writelines(f"1 {i}\n" for i in range(len(pts)))


if __name__ == "__main__":
    dp, wall, out = float(sys.argv[1]) / 1000, sys.argv[2], sys.argv[3]
    assert wall in ("mdbc", "dbc")
    open(out, "w").write(case(dp, wall, float(sys.argv[4]) if len(sys.argv) > 4 else 0.3, float(sys.argv[5]) if len(sys.argv) > 5 else 0.0025))
    write_points(os.path.join(os.path.dirname(os.path.abspath(out)), "disk_points.vtk"), disk_points(dp))
    write_points(os.path.join(os.path.dirname(os.path.abspath(out)), "void_points.vtk"), void_points(dp))

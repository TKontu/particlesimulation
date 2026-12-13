#!/usr/bin/env python3
"""DualSPHysics v5.4 case file for the splash collector of M1-050/M1-051: make_case.py SPACING_MM mdbc|dbc OUT_Def.xml [END_S] [FRAME_S]. LLM-built.

Our own case text; option names from the documentation shipped with v5.4.0. Axes: DualSPHysics x = our x, y = our z (along the shaft), z = our y (up)."""
import math, os, sys
import xml.etree.ElementTree as ET

NU, RHO, OMEGA, RAMP = 0.103545 / 885, 885.0, 104.71975511965977, 0.1
R, WIDTH, WALL, LAYERS = 0.0805, 0.025, 0.012, 3                # tank wall 12 mm at both spacings
DISK = 2                                                        # wall group of the disk, the one that turns


def geometry(dp):
    """Same numbers as cases/splash_collector (4 mm) and M1-051/make_cases.py (2 mm). Our solver cuts the housing to whole spacings; so does this."""
    up = 0.002 if dp < 0.003 else 0.0
    size = [math.floor(v / dp * (1 + 1e-9)) * dp for v in (0.394, 0.104, 0.266)]
    return dict(size=size, level=0.076 + up, axis=(0.134, 0.052, 0.1364 + up), tank=((0.264, 0.020), (0.344, 0.084)),
                window=((0.032, 0.072), (0.1564 + up, 0.2514 + up)))


def node(tag, *children, **attributes):
    e = ET.Element(tag, {k: v if isinstance(v, str) else "%.10g" % v for k, v in attributes.items()})
    for c in children:
        if isinstance(c, str):
            e.text = c
        else:
            e.append(c)
    return e


def at(tag, *xyz):
    """a place; seven digits, as in the recorded runs"""
    return node(tag, **{k: "%.7g" % v for k, v in zip("xyz", xyz)})


def block(a, b):
    return node("drawbox", node("boxfill", "solid"), at("point", *a), at("endpoint", *b))


def points_of(file):
    return node("drawfilevtk", node("polyselec", "points"), file=file)


def face(axis, side, level, u, v):
    """Rectangle at `level` of `axis`; u, v = ranges on the next two axes in cyclic order. Empty ranges give none.
    A wall particle gets its normal only from surfaces whose winding faces the liquid, so every face names its liquid side (+1 or -1 along its axis)."""
    if u[1] - u[0] < 1e-9 or v[1] - v[0] < 1e-9:
        return []
    corners = []
    for m, n in [(u[0], v[0]), (u[1], v[0]), (u[1], v[1]), (u[0], v[1])][::side]:
        q = [0.0] * 3
        q[axis], q[(axis + 1) % 3], q[(axis + 2) % 3] = level, m, n
        corners.append(at("point", *q))
    return [node("drawquadri", *corners)]


def surfaces(dp):
    """true wall surfaces, from which the normals are made: housing, tank with its window, disk"""
    g = geometry(dp)
    (sx, sy, sz), (ax, ay, az) = g["size"], g["axis"]
    ((x0, y0), (x1, y1)), ((wy0, wy1), (wz0, wz1)) = g["tank"], g["window"]
    # An odd number of wall layers (4 mm) leaves the middle one at equal distance from both faces. It must look at the bath, not into the empty tank,
    # so the inner surface used for the normals is moved by a thousandth of a spacing. No effect at 2 mm (six layers). See RULES.md, note of 2026-12-13.
    inset = WALL + (dp * 1e-3 if round(WALL / dp) % 2 else 0.0)
    ix0, ix1, iy0, iy1 = x0 + inset, x1 - inset, y0 + inset, y1 - inset
    X, Y, Z, WY, WZ, edge = (0, sx), (0, sy), (0, sz), (wy0, wy1), (wz0, wz1), (x0, ix0)

    def front(side, x, ya, yb):
        """the tank's front wall: below, above and on both sides of the window"""
        return face(0, side, x, (ya, yb), (0, wz0)) + face(0, side, x, (ya, yb), (wz1, sz)) + face(0, side, x, (ya, wy0), WZ) + face(0, side, x, (wy1, yb), WZ)
    housing = face(0, 1, 0, Y, Z) + face(0, -1, sx, Y, Z) + face(1, 1, 0, Z, X) + face(1, -1, sy, Z, X) + face(2, 1, 0, X, Y) + face(2, -1, sz, X, Y)
    outside = front(-1, x0, y0, y1) + face(0, 1, x1, (y0, y1), Z) + face(1, -1, y0, Z, (x0, x1)) + face(1, 1, y1, Z, (x0, x1))
    inside = front(1, ix0, iy0, iy1) + face(0, -1, ix1, (iy0, iy1), Z) + face(1, 1, iy0, Z, (ix0, ix1)) + face(1, -1, iy1, Z, (ix0, ix1))
    window = face(1, 1, wy0, WZ, edge) + face(1, -1, wy1, WZ, edge) + face(2, 1, wz0, edge, WY) + face(2, -1, wz1, edge, WY)
    disk = node("drawcylinder", at("point", ax, ay - WIDTH / 2, az), at("point", ax, ay + WIDTH / 2, az), radius="%.7g" % R)
    return housing + outside + inside + window + [disk]


def particles(dp):
    """Drawing steps in order, each over the one before: walls everywhere, the room, the oil up to its level, the place of the disk, the tank, its inside and window, the disk.
    The oil starts as in our solver: none in the disk or closer than 0.49 spacings to it (void_points)."""
    g = geometry(dp)
    (sx, sy, sz), ((x0, y0), (x1, y1)), ((wy0, wy1), (wz0, wz1)) = g["size"], g["tank"], g["window"]
    e, shell = dp * 1e-3, LAYERS * dp                       # e keeps every box edge clear of particle places
    low = (e, e, e)
    ix0, ix1, iy0, iy1 = x0 + WALL, x1 - WALL, y0 + WALL, y1 - WALL
    wall, empty = lambda mk: node("setmkbound", mk=mk), lambda: node("setmkvoid")
    return [wall(0), block([e - shell] * 3, [s + shell - e for s in g["size"]]),
            empty(), block(low, (sx - e, sy - e, sz - e)),
            node("setmkfluid", mk=0), block(low, (sx - e, sy - e, g["level"] - e)),
            empty(), points_of("void_points.vtk"),
            wall(1), block((x0 + e, y0 + e, e), (x1 - e, y1 - e, sz - e)),
            empty(), block((ix0 + e, iy0 + e, e), (ix1 - e, iy1 - e, sz - e)), block((x0 + e, wy0 + e, wz0 + e), (ix0 + e, wy1 - e, wz1 - e)),
            wall(DISK), node("setfrdrawmode", auto="true"), points_of("disk_points.vtk"), node("setfrdrawmode", auto="false")]       # disk particles lie off the lattice


def turning(axis):
    """The disk from rest to full speed at a steady rate, then on at that speed. The bottom of the disk moves towards the tank (+x)."""
    def part(kind, i, duration, speed, **more):
        ends = [at("axisp%d" % (k + 1), axis[0], k, axis[2]) for k in (0, 1)]
        return node(kind, *speed, *ends, id=i, duration=duration, anglesunits="radians", **more)
    return node("motion", node("objreal", node("begin", mov=1, start=0), part("mvrotace", 1, RAMP, [node("ace", ang=OMEGA / RAMP), node("velini", ang=0)], next=2),
                               part("mvrot", 2, 100, [node("vel", ang=OMEGA)]), ref=DISK))


def case(dp, wall, end, frame):
    """The whole input as text. Left out are the parameters whose documented default is what we want: Wendland kernel, density diffusion constant 0.1, no shifting,
    no-penetration correction off, density limits 700 to 1300 kg/m3, smallest time step 0.05 h/c, positions in single precision."""
    g = geometry(dp)
    pad = LAYERS * dp + dp / 2
    value = lambda **settings: [node(k, value=v) for k, v in settings.items()]
    constants = [at("gravity", 0, 0, -9.81), *value(rhop0=RHO, gamma=7, coefsound=20, coefh=0.866025, cflnumber=0.2),       # sound speed 20 times the rim speed, h = 1.5 spacings
                 node("speedsystem", value="%.6g" % (OMEGA * R), auto="false"), *(node(k, value=0, auto="true") for k in ("speedsound", "hswl"))]
    room = node("definition", at("pointref", *[dp / 2] * 3), at("pointmin", *[-pad] * 3), at("pointmax", *(s + pad for s in g["size"])), dp=dp)
    drawing = node("mainlist", node("setdrawmode", mode="full"), node("setactive", drawpoints="true", drawshapes="false"), *particles(dp),
                   node("setshapemode", "actual | bound"), node("setdpctes", ctecylindernumsides=360), node("setdrawmode", mode="face"),
                   node("setactive", drawpoints="false", drawshapes="true"), node("setmkbound", mk=0), *surfaces(dp), node("shapeout", file="walls"))
    definition = node("casedef", node("constantsdef", *constants), node("mkconfig", boundcount=240, fluidcount=9), node("geometry", room, node("commands", drawing)), turning(g["axis"]))
    run = dict(TimeMax=end, TimeOut=frame, StepAlgorithm=2, ViscoTreatment=3, Visco="%.8g" % NU, DensityDT=2)               # symplectic; laminar; Fourtakas
    if wall == "mdbc":
        run.update(Boundary=2, SlipMode=2)                                                                                  # mirrored values, no slip
        definition.append(node("normals", node("norgeometry", node("geometryfile", file="[CaseName]_walls_Actual.vtk"))))
    top = node("case", definition, node("execution", node("parameters", *(node("parameter", key=k, value=v) for k, v in run.items()))))
    ET.indent(top)
    return ET.tostring(top, encoding="unicode", xml_declaration=True) + "\n"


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

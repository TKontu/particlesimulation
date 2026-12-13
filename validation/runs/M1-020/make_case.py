#!/usr/bin/env python3
"""DualSPHysics v5.4.0 input for the Lobovsky H = 300 mm dam break, 2-D in x-z: make_case.py OUT_Def.xml. LLM-built.

Written from our own settings; element and parameter names from the format documentation shipped with the program.
Parameters whose documented default is the wanted value are not written: Verlet with an Euler step every 40 steps, Wendland kernel, artificial viscosity,
dynamic boundaries, no shifting, density diffusion constant 0.1, density limits 700 to 1300 kg/m3, single precision."""
import sys
import xml.etree.ElementTree as ET

DP = 0.005                                          # particle spacing [m]
TANK, WALL_TOP = 1.61, 0.6                          # wall particles on the lines x = 0, x = TANK and z = 0 [m]
COLUMN = (0.6, 0.3)                                 # water at the start, width and height [m]; the first particle is one spacing from the walls
ROOM = ((-0.05, -0.05), (1.7, 0.7))                 # where GenCase may place particles, x and z [m]
WATER = dict(gravity=9.81, density=997, tait_gamma=7)
SOUND_FACTOR = 20                                   # speed of sound over the dam-break speed, which GenCase takes from the water depth
H_FACTOR = 1.0                                      # h = factor * sqrt(2) * DP in 2-D
CFL = 0.2
RUN = dict(Visco=0.02, DensityDT=2, TimeMax=1.2, TimeOut=0.002)     # artificial viscosity; Fourtakas density diffusion; end and frame distance [s]
SKY = "50%"                                         # the domain is this much higher than the walls
# Pressure probes (score.py turns density into pressure): heights of cases/dam_break/lobovsky_h300.json on the right wall. Each is a row of points from
# the wall particles into the water. Below KERNEL_SUM a point gives no value; the program's default of 0.5 would lose the points nearest the wall.
PROBES = dict(P_s1=0.003, P_s2=0.015, P_s3=0.03, P_s4=0.08)
PROBE_REACH, PROBE_STEP, KERNEL_SUM = 0.02, 0.00125, 0.05


def node(tag, *children, **attributes):
    e = ET.Element(tag, {k: v if isinstance(v, str) else "%.9g" % v for k, v in attributes.items()})
    e.extend(children)
    return e


def at(tag, x, z, y=0):
    return node(tag, x=x, y=y, z=z)


def value(**settings):
    return [node(k, value=v) for k, v in settings.items()]


def geometry():
    corners = [(0, WALL_TOP), (0, 0), (TANK, 0), (TANK, WALL_TOP)]
    water = node("drawbox", node("boxfill"), at("point", DP, DP, -DP), at("endpoint", *COLUMN, DP))
    water[0].text = "solid"
    draw = node("mainlist", node("setdrawmode", mode="full"), node("setmkbound", mk=0), node("drawlines", *(at("point", *c) for c in corners)), node("setmkfluid", mk=0), water)
    return node("geometry", node("definition", at("pointref", 0, 0), at("pointmin", *ROOM[0]), at("pointmax", *ROOM[1]), dp=DP), node("commands", draw))


def probes():
    every_step = value(output="true", computedt=0, outputdt=0)
    rows = [node("mesh", at("point", TANK, z), at("vec1", -1, 0), node("size1", length=PROBE_REACH, distpt=PROBE_STEP), *value(outputdata="rhop", kclimit=KERNEL_SUM), name=name)
            for name, z in PROBES.items()]
    return node("gauges", node("default", *every_step), *rows)


def case():
    constants = [at("gravity", 0, -WATER["gravity"]), *value(rhop0=WATER["density"], gamma=WATER["tait_gamma"], coefsound=SOUND_FACTOR, coefh=H_FACTOR, cflnumber=CFL),
                 *(node(k, auto="true", value=0) for k in ("hswl", "speedsystem", "speedsound"))]       # water depth and both speeds: worked out by GenCase
    domain = node("simulationdomain", node("posmax", z="default + " + SKY))
    return node("case", node("casedef", node("constantsdef", *constants), node("mkconfig", boundcount=240, fluidcount=9), geometry()),
                node("execution", node("parameters", *(node("parameter", key=k, value=v) for k, v in RUN.items()), domain), node("special", probes())))


if __name__ == "__main__":
    tree = ET.ElementTree(case())
    ET.indent(tree)
    tree.write(sys.argv[1], encoding="UTF-8", xml_declaration=True)

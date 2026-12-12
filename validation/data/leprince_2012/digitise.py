#!/usr/bin/env python3
"""Read the measured values out of Leprince et al. 2012 and the 2011 thesis (M1-034). LLM-built.

    python3 -I digitise.py PAPER.pdf THESIS.pdf OUTDIR

The PDFs are not in the repository (see README.md for the sources); their SHA-256 is checked first,
because drawings are addressed by their index on the page. Needs pymupdf, numpy and pillow.
Vector figures: marker coordinates are taken from the PDF drawing commands. Raster figures: gridlines
are located in the image, then a marker outline is fitted around a seed value given in this file.
"""
import csv
import hashlib
import io
import math
import sys
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image, ImageDraw

SHA = {
    "paper": "17486b5c6c1a68e6c1aa049a14018f263ecad0e179f4c398be7093ff5b1f9ce9",
    "thesis": "03ff890ae1fced68ec28137c25c58ebbc66282efa1c7dfba9f2d7b9b406a6787",
}
FIELDS = ["id", "source", "item", "basis", "method", "body", "fluid", "T_C", "h_over_Rp", "L_mm", "H_mm",
          "N_rpm", "quantity", "value", "read_err", "sd", "role", "note"]
rows, model, torque = [], [], []


def add(table, prefix, **kw):
    kw.setdefault("method", "vector")
    kw.setdefault("basis", "figure")
    kw.setdefault("role", "primary")
    if not isinstance(kw["value"], str):
        kw["value"] = f"{kw['value']:.{kw.pop('digits', 1)}f}"
    kw.pop("digits", None)
    table.append({"id": f"{prefix}{len(table) + 1:03d}", **{k: kw.get(k, "") for k in FIELDS[1:]}})


def lin(p0, v0, p1, v1):
    return lambda p: v0 + (p - p0) * (v1 - v0) / (p1 - p0)


def log(p0, v0, p1, v1):
    f = lin(p0, math.log(v0), p1, math.log(v1))
    return lambda p: math.exp(f(p))


def mid(r):
    r = r.rect if isinstance(r, pymupdf.Quad) else r
    return ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)


def close(value, expected, tol, what):
    if abs(value - expected) > tol:
        raise SystemExit(f"{what}: read {value}, expected {expected} +- {tol}; calibration or index is wrong")


# ---------------------------------------------------------------- paper, all figures are vector
def paper(doc):
    P = dict(source="paper", fluid="oil", T_C=20, L_mm=130, quantity="flow_mL_s", read_err=1)
    # Tables
    reps = {500: ((174, 168, 166), 169.3, 4.16), 1000: ((119, 118, 119), 118.7, 0.58),
            2000: ((86, 88, 93), 89.0, 3.61), 3000: ((79, 80, 81), 80.0, 1.00)}
    for n, (tests, mean, sd) in reps.items():
        k = dict(P, item="Table 2", basis="table", method="typed", body="gear1", h_over_Rp=0.25, L_mm=105,
                 H_mm=20, N_rpm=n, read_err=0, T_C="")
        for i, t in enumerate(tests):
            add(rows, "F", **k, value=float(t), role="repeat", note=f"test {i + 1}")
        add(rows, "F", **k, value=mean, sd=sd, note="mean of 3 tests; h/Rp from thesis Table III-2, temperature not given")

    d = doc[2].get_drawings()                                   # page 3: figures 4 and 5
    x, y = lin(79.79, 0, 262.06, 250), lin(409.95, 98, 284.10, 116)
    ty = lin(409.95, 15, 284.10, 25)
    n_acq = (10, 20, 50, 100, 200)
    tops = [298.74, 319.32, 301.91, 312.60, 347.82]
    lows = [350.98, 353.75, 353.75, 364.04, 394.51]
    for n, i, a, b in zip(n_acq, (9, 11, 13, 15, 17), tops, lows):
        px, py = mid(d[i]["rect"])
        close(x(px), n, 1.5, "fig 4 x")
        add(rows, "F", **dict(P, item="Fig. 4", body="gear1", h_over_Rp=0.3, L_mm=110, H_mm=10, N_rpm=1500, read_err=0.2,
                              T_C=""), value=y(py), sd=f"{(y(a) - y(b)) / 2:.1f}",
            role="primary" if n == 50 else "repeat", note=f"mean of {n} acquisitions; sd = half of the plotted bar")
    circles = d[20]["items"]                                    # oil temperature, 4 circles of 4 arcs
    for n, k in zip((20, 50, 100, 200), range(0, 16, 4)):
        pts = [p for it in circles[k:k + 4] for p in it[1:]]
        cy = (min(p.y for p in pts) + max(p.y for p in pts)) / 2
        add(rows, "F", **dict(P, item="Fig. 4", body="gear1", h_over_Rp=0.3, L_mm=110, H_mm=10, N_rpm=1500, read_err=0.1,
                              T_C="", quantity="oil_temperature_C"), value=ty(cy), role="repeat",
            note=f"mean of {n} acquisitions")

    x, y = lin(339.57, 0, 537.99, 4000), lin(384.73, 0, 283.48, 200)
    it = d[29]["items"]
    lines = [i for i in it if i[0] == "l"]
    for s, h in enumerate((10, 20, 30)):                        # vertices of the three data lines
        seg = lines[6 * s:6 * s + 6]
        for n, p in zip(range(500, 3501, 500), [seg[0][1]] + [g[2] for g in seg]):
            close(x(p.x), n, 10, "fig 5 x")
            add(rows, "F", **dict(P, item="Fig. 5", body="gear2", h_over_Rp=0.25, H_mm=h, N_rpm=n), value=y(p.y))

    d = doc[3].get_drawings()                                   # page 4: figures 6 and 7
    x, y = lin(82.25, 0, 279.58, 3000), lin(189.2, 0, 77.44, 200)
    for n, i in zip((1000, 1500, 2000, 2500), (2, 3, 4, 5)):
        px, py = mid(d[i]["rect"])
        close(x(px), n, 20, "fig 6 x")
        add(rows, "F", **dict(P, item="Fig. 6", body="disk1", h_over_Rp=0.25, H_mm=20, N_rpm=n), value=y(py),
            note="thesis Fig. III-11 plots 157 here" if n == 2500 else "")
    arcs = [i for i in d[6]["items"] if i[0] == "c"]
    for n, k in zip((1000, 1500, 2000, 2500), range(0, 16, 4)):
        pts = [p for a in arcs[k:k + 4] for p in a[1:]]
        cx = (min(p.x for p in pts) + max(p.x for p in pts)) / 2
        cy = (min(p.y for p in pts) + max(p.y for p in pts)) / 2
        close(x(cx), n, 20, "fig 6 x")
        add(rows, "F", **dict(P, item="Fig. 6", body="disk1", h_over_Rp=0.25, H_mm=40, N_rpm=n), value=y(cy))
    y = lin(364.46, 0, 281.82, 160)
    bars = [("disk2", "oil", 20, 0.27, "thesis Fig. III-14 gives this value at H = 20 mm, h/R = 0.25"),
            ("disk2", "oil", 20, 0.44, ""), ("disk1", "oil", 20, 0.26, ""), ("gear2", "oil", 20, 0.26, ""),
            ("gear2", "oil", 50, 0.26, ""), ("gear2", "water", "", 0.26, "temperature 20 C in thesis Fig. III-22")]
    for (body, fl, t, h, note), i in zip(bars, (9, 11, 13, 15, 17, 19)):
        add(rows, "F", **dict(P, item="Fig. 7", body=body, fluid=fl, T_C=t, h_over_Rp=h, H_mm=10, N_rpm=1500),
            value=y(d[i]["rect"].y0), note=note)

    d = doc[4].get_drawings()                                   # page 5: figures 9 and 10
    x, y = lin(82.5, 500, 280.92, 2500), lin(202.5, 60, 78.84, 160)
    li = [i for i in d[2]["items"] if i[0] == "l"]
    meas, calc = [li[0][1], li[0][2], li[1][2]], [li[2][1], li[2][2], li[3][2]]
    for n, m, c in zip((1000, 1500, 2000), meas, calc):
        close(x(m.x), n, 10, "fig 9 x")
        k = dict(P, item="Fig. 9", body="disk2", h_over_Rp=0.44, H_mm=10, N_rpm=n)
        add(rows, "F", **k, value=y(m.y))
        add(model, "M", **k, value=y(c.y), role="model", note="paper's boundary-layer estimate, eqs. (3)+(4)")
    x, y = log(340.60, 0.5, 539.03, 2.0), log(190.47, 30, 74.67, 300)
    close(x(439.81), 1.0, 0.005, "fig 10 unlabelled gridline")
    close(x(497.63), 1.5, 0.005, "fig 10 unlabelled gridline")
    it = d[6]["items"]
    dia = sorted([mid(i[1]) for i in it if i[0] == "qu" and mid(i[1])[0] > 360 and abs(i[1].rect.width - i[1].rect.height) < .05])
    sq = sorted([mid(i[1]) for i in it if i[0] == "re" and mid(i[1])[0] > 360 and i[1].width < 10])
    # Triangles: three came out as quads (bounding box), one as three lines.
    tri = [mid(i[1]) for i in it if i[0] == "qu" and mid(i[1])[0] > 360 and abs(i[1].rect.width - i[1].rect.height) >= .05]
    tri = sorted(tri + [(489.70, (154.00 + 157.46) / 2)])
    for L, pts in ((130, dia), (95, sq), (90, tri)):
        if len(pts) != 4:
            raise SystemExit(f"fig 10 L={L}: {len(pts)} markers")
        for H, (px, py) in zip((30, 40, 50, 60), pts):
            r, h = 45.0, 0.33 * 45.0                            # gear 4, pitch radius
            tg = (r - h + H) / (L - r * math.sin(math.acos(1 - h / r)))
            close(x(px), tg, 0.005, f"fig 10 tan(theta) L={L} H={H}")
            add(rows, "F", **dict(P, item="Fig. 10", body="gear4", T_C="", h_over_Rp=0.33, L_mm=L, H_mm=H, N_rpm="",
                                  read_err=2), value=y(py),
                note=f"tan(theta) read {x(px):.3f}; speed and temperature not given; H assigned from tan(theta)")

    d = doc[5].get_drawings()                                   # page 6: figures 11 and 12
    Q = dict(P, quantity="q_dimensionless", read_err=0.003)
    x, y = lin(339.86, 0, 538.29, 4000), lin(197.27, 0, 77.73, 0.6)
    spec11 = [(10, (18, 20, 22, 24, 26, 28)), (20, (31, 32, 33, 34, 35, 36))]
    for h, idx in spec11:
        for n, i in zip(range(1000, 3501, 500), idx):
            px, py = mid(d[i]["rect"])
            close(x(px), n, 30, "fig 11 x")
            add(rows, "F", **dict(Q, item="Fig. 11", body="gear1", h_over_Rp=0.36, H_mm=h, N_rpm=n), value=y(py), digits=3)
    quads = [mid(i[1]) for i in d[30]["items"]]
    for n, (px, py) in zip(range(500, 3501, 500), sorted(quads)):
        add(model, "M", **dict(Q, item="Fig. 11", body="gear1", h_over_Rp=0.36, H_mm=10, N_rpm=n), value=y(py), digits=3,
            role="model", note="paper's fitted formulas (13)-(16)")
    for n, (px, py) in zip(range(500, 3501, 500), circles_of(d[37])):
        add(model, "M", **dict(Q, item="Fig. 11", body="gear1", h_over_Rp=0.36, H_mm=20, N_rpm=n), value=y(py), digits=3,
            role="model", note="paper's fitted formulas (13)-(16)")
    x, y = lin(339.57, 0, 537.99, 3000), lin(426.36, 0, 305.67, 0.6)
    for h, idx in ((10, (47, 49, 51, 53, 55)), (30, (58, 59, 60, 61, 62))):
        for n, i in zip(range(500, 2501, 500), idx):
            px, py = mid(d[i]["rect"])
            close(x(px), n, 30, "fig 12 x")
            add(rows, "F", **dict(Q, item="Fig. 12", body="gear2", T_C=50, h_over_Rp=0.25, H_mm=h, N_rpm=n), value=y(py), digits=3)
    for h, pts in ((10, sorted(mid(i[1]) for i in d[57]["items"])), (30, circles_of(d[63]))):
        for n, (px, py) in zip(range(500, 2501, 500), pts):
            add(model, "M", **dict(Q, item="Fig. 12", body="gear2", T_C=50, h_over_Rp=0.25, H_mm=h, N_rpm=n), value=y(py),
                digits=3, role="model", note="paper's fitted formulas (13)-(16)")


def circles_of(drawing):
    a, out = drawing["items"], []
    for k in range(0, len(a), 4):
        pts = [p for it in a[k:k + 4] for p in it[1:]]
        out.append(((min(p.x for p in pts) + max(p.x for p in pts)) / 2, (min(p.y for p in pts) + max(p.y for p in pts)) / 2))
    return sorted(out)


# ---------------------------------------------------------------- raster figures of the thesis
def template(shape, s):
    """Outline of a marker of half-size s, as (stroke mask, interior mask), 4x supersampled then reduced."""
    n, z = 2 * (s + 3) + 1, 4
    c = n * z / 2
    box = {"diamond": [(0, -s), (s, 0), (0, s), (-s, 0)], "square": [(-s, -s), (s, -s), (s, s), (-s, s)],
           "triangle": [(0, -s), (s, s), (-s, s)]}.get(shape)
    im, inner = Image.new("L", (n * z, n * z)), Image.new("L", (n * z, n * z))
    if shape == "circle":
        e = [c - s * z, c - s * z, c + s * z, c + s * z]
        ImageDraw.Draw(im).ellipse(e, outline=255, width=2 * z)
        ImageDraw.Draw(inner).ellipse([e[0] + 3 * z, e[1] + 3 * z, e[2] - 3 * z, e[3] - 3 * z], fill=255)
    else:
        pts = [(c + a * z, c + b * z) for a, b in box]
        ImageDraw.Draw(im).line(pts + [pts[0], pts[1]], fill=255, width=2 * z, joint="curve")
        ImageDraw.Draw(inner).polygon([(c + a * .6 * z, c + b * .6 * z + (.25 * s * z if shape == "triangle" else 0)) for a, b in box], fill=255)
    f = lambda m: np.asarray(m.resize((n, n), Image.BOX), float) / 255
    return f(im), f(inner)


def fit(dark, shape, s, x0, y0, reach=6):
    """Best marker centre near the seed: dark on the outline, light inside."""
    best = None
    for size in (s - 1, s, s + 1):
        t, inner = template(shape, size)
        t, inner = t / t.sum(), inner / inner.sum()
        n = t.shape[0] // 2
        for cy in range(round(y0) - reach, round(y0) + reach + 1):
            for cx in range(round(x0) - reach, round(x0) + reach + 1):
                w = dark[cy - n:cy + n + 1, cx - n:cx + n + 1]
                if w.shape != t.shape:
                    continue
                v = (w * t).sum() - 0.3 * (w * inner).sum()
                if best is None or v > best[0] + 1e-12:
                    best = (v, cx, cy)
    return best[1], best[2]


def gridrow(dark, guess):
    """Row of the gridline nearest the guess, as the darkness-weighted centre, and its column extent."""
    g = int(round(guess))
    sums = dark[g - 4:g + 5].mean(axis=1)
    k = int(np.argmax(sums)) + g - 4
    w = dark[k - 1:k + 2].mean(axis=1)
    w = np.where(w > 0.5 * w.max(), w, 0)
    return float((w * np.arange(k - 1, k + 2)).sum() / w.sum())


def raster(dark, axes, series, base, err):
    (y0, v0, y1, v1), (x0, u0, x1, u1) = axes
    r0, r1 = gridrow(dark, y0), gridrow(dark, y1)
    y, yi = lin(r0, v0, r1, v1), lin(v0, r0, v1, r1)
    xi = lin(u0, x0, u1, x1)
    for shape, s, attrs, pts in series:
        for u, seed in pts:
            cx, cy = fit(dark, shape, s, xi(u), yi(seed))
            kw = dict(base, **attrs)
            kw[kw.pop("x_is")] = u
            add(kw.pop("table"), kw.pop("prefix"), **kw, value=y(cy), read_err=err, method="raster")


def thesis(doc):
    T = dict(source="thesis", fluid="oil", T_C=20, L_mm=130, quantity="flow_mL_s")
    d = doc[81].get_drawings()                                  # Fig. III-11, vector
    x, y = lin(123.0, 0, 494.4, 4000), lin(648.84, 0, 432.48, 200)
    for i, body, h, n0, role in ((9, "disk1", 20, 1000, "repeat"), (14, "gear2", 20, 500, "repeat"),
                                 (22, "disk1", 40, 1000, "repeat"), (27, "gear2", 40, 500, "primary")):
        seg = d[i]["items"]
        for k, p in enumerate([seg[0][1]] + [g[2] for g in seg]):
            close(x(p.x), n0 + 500 * k, 10, "fig III-11 x")
            clash = body == "disk1" and h == 20 and n0 + 500 * k == 2500
            add(rows, "F", **dict(T, item="Fig. III-11", body=body, h_over_Rp=0.25, H_mm=h, N_rpm=n0 + 500 * k, read_err=1),
                value=y(p.y), role=role, note="paper Fig. 6 plots 147 here" if clash else "")

    def image(xref):
        g = Image.open(io.BytesIO(doc.extract_image(xref)["image"])).convert("L")
        return 1 - np.asarray(g, float) / 255
    B = dict(T, table=rows, prefix="F", x_is="N_rpm")
    sp = range(500, 3501, 500)
    raster(image(917), ((496, 0, 26, 160), (111, 0, 894, 4000)), [
        ("diamond", 9, dict(H_mm=10), zip(sp, (140, 107, 88, 89, 96, 88, 85))),
        ("square", 8, dict(H_mm=20), zip(sp, (126, 85, 73, 57, 45, 49, 51)))],
        dict(B, item="Fig. III-10", body="gear1", h_over_Rp=0.22), 1.5)
    raster(image(936), ((347, 0, 36, 200), (102, 0, 736, 3000)), [
        ("diamond", 9, dict(body="disk2"), zip(sp, (41, 47, 27))),
        ("triangle", 9, dict(body="disk1"), [(500, 165)]),
        ("triangle", 9, dict(body="disk1", role="repeat"), zip(range(1000, 2501, 500), (177, 140, 140, 157)))],
        dict(B, item="Fig. III-14", h_over_Rp=0.25, H_mm=20), 1.5)
    raster(image(971), ((459, 0, 26, 200), (111, 0, 903, 4000)), [
        ("diamond", 9, dict(H_mm=10, role="repeat"), zip(sp, (190, 110, 102, 105, 119, 117, 106))),
        ("triangle", 9, dict(H_mm=30, role="repeat"), zip(sp, (121, 77, 63, 61, 65, 75, 82))),
        ("diamond", 9, dict(H_mm=10, T_C=50), zip(sp, (126, 83, 74, 70, 66))),
        ("triangle", 9, dict(H_mm=30, T_C=50), zip(sp, (89, 64, 42, 33, 32))),
        ("circle", 9, dict(H_mm=10, fluid="water"), zip(sp, (56, 23, 16)))],
        dict(B, item="Fig. III-22", body="gear2", h_over_Rp=0.25), 1.5)

    # Churning losses, same rig without the collector tank.
    p = doc[44]
    pm = p.get_pixmap(dpi=300, clip=pymupdf.Rect(60, 380, 540, 720), colorspace=pymupdf.csGRAY)
    dark = 1 - np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.stride)[:, :pm.width].astype(float) / 255
    raster(dark, ((1246, 0, 508, 450), (317, 0, 1769, 120)), [
        ("circle", 16, {}, ((20, 226), (30, 250), (40, 289), (50, 298), (61, 345), (70, 354), (80, 354), (90, 373), (100, 378)))],
        dict(source="thesis", item="Fig. II-6", body="disk1", fluid="oil", h_over_Rp=0.53, N_rpm=4000, quantity="loss_W",
             table=torque, prefix="C", x_is="T_C"), 5)
    tests = [r.split() for r in """1 gear1 1 .5 2000|2 gear1 1 .5 4000|3 gear1 1 .5 6000|13 gear2 1 .5 6000|14 gear3 1 .5 4000
        |15 gear3 1 .5 6000|22 gear4 1 .5 2000|23 gear4 1 .5 4000|24 gear4 1 .5 6000|25 gear1 1 .3 4000|26 gear1 1 .3 6000""".split("|")]
    bars = {}                                                   # Table II-11: seven charts, four groups each
    ds = doc[66].get_drawings()
    plots = [g for g in ds if g.get("fill") and abs(g["fill"][0] - 0.31) < 0.02 and len(g["items"]) == 4]
    frames = [g["rect"] for g in ds if g["type"] == "s" and len(g["items"]) == 5 and 140 < g["rect"].width < 155 and g["rect"].height > 70]
    plots.sort(key=lambda g: (round(g["rect"].y1 / 30), g["rect"].x0))
    if len(plots) != 7 or len(frames) != 7:
        raise SystemExit(f"table II-11: {len(plots)} bar groups, {len(frames)} frames")
    for c, g in enumerate(plots):
        near = [f for f in frames if abs(f.x0 - g["rect"].x0) < 40 and 70 < g["rect"].y1 - f.y0 < 110]
        if len(near) != 1:
            raise SystemExit(f"table II-11 chart {c + 1}: {len(near)} candidate frames")
        fr = near[0]
        val = lin(g["rect"].y1, 0, fr.y0, 1000)
        for k, it in enumerate(sorted(g["items"], key=lambda i: i[1].x0)):
            bars[4 * c + k + 1] = val(it[1].y0)
    for no, body, _, h, n in tests:
        add(torque, "C", source="thesis", item="Table II-11", body=body, fluid="oil", T_C=100, h_over_Rp=float(h), N_rpm=int(n),
            quantity="loss_W", value=bars[int(no)], digits=0, read_err=5, note=f"bar chart, test {no}")


def write(path, table, extra=()):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS + list(extra), lineterminator="\n")
        w.writeheader()
        w.writerows(table)


def main():
    docs = {}
    for name, path in zip(("paper", "thesis"), sys.argv[1:3]):
        raw = Path(path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != SHA[name]:
            raise SystemExit(f"{name}: SHA-256 differs from the copy the drawing indices were taken from")
        docs[name] = pymupdf.open(stream=raw, filetype="pdf")
    paper(docs["paper"])
    thesis(docs["thesis"])
    for r in torque:                                            # torque = loss / angular speed
        r["torque_Nm"] = f"{float(r['value']) / (2 * math.pi * r['N_rpm'] / 60):.3f}"
    out = Path(sys.argv[3])
    write(out / "flow_measured.csv", rows)
    write(out / "flow_model_paper.csv", model)
    write(out / "churning_measured.csv", torque, ["torque_Nm"])
    print(len(rows), "measured,", len(model), "model,", len(torque), "churning")


if __name__ == "__main__":
    main()

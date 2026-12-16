#!/usr/bin/env python3
"""Render 2D spatial particle-slice figures (oil particles + geometry outlines) from SPH run states.

LLM-built utility fulfilling operator ruling `review-2d-particle-figures`:
every simulation entry in `review/index.html` includes inline 2D spatial particle
slices (not only charts). Reads archived `record.json` + `state_*.bin` snapshots
one file at a time (CPU-only, numpy + matplotlib Agg).

Examples:
  # Multi-time xy mid-plane slices for any splash/tank run:
  python3 scripts/render_2d_slices.py slice \\
      --run /work/particlesimulation-data/validation/runs/M1-101/splash_2mm_sym_1s \\
      --times 0.15,0.50,1.00 --plane xy --color speed \\
      --out validation/runs/M1-101/slices.png

  # Side-by-side comparison of two runs at t = 0.30 s:
  python3 scripts/render_2d_slices.py compare \\
      --runs /path/to/run_a /path/to/run_b \\
      --labels "run A" "run B" --time 0.30 --plane xy --color speed \\
      --out validation/runs/M1-100/slices.png

  # Reproducibly regenerate M1-100, M1-101, and M1-102 backfill figures:
  python3 scripts/render_2d_slices.py backfill
"""

from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Circle, FancyArrowPatch, Polygon, Rectangle

# Palette matching validation/runs/M1-086/pictures.py & M1-091/pictures91.py
INK = "#52514e"
MUTED = "#8b8a84"
BLUE = "#257de0"
RED = "#c0392b"
TEAL = "#1f8a70"
BG = "#fcfcfb"
SOLID_FILL = "#e2e1da"

plt.rcParams.update(
    {
        "font.size": 9.5,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.edgecolor": "#c3c2b7",
        "text.color": INK,
        "axes.labelcolor": INK,
        "xtick.color": INK,
        "ytick.color": INK,
        "figure.facecolor": BG,
        "axes.facecolor": BG,
    }
)


def read_state_header(path: pathlib.Path) -> tuple[int, float]:
    """Read (particle_count, time_s) from a state_*.bin 16-byte header."""
    with path.open("rb") as fh:
        n, t = np.frombuffer(fh.read(16), "<f8", 2)
    return int(n), float(t)


def load_state(path: pathlib.Path) -> tuple[float, np.ndarray]:
    """Load one state_*.bin file -> (time_s, array[N, 7] of x,y,z,vx,vy,vz,p)."""
    raw = path.read_bytes()
    n, t = np.frombuffer(raw, "<f8", 2)
    arr = np.frombuffer(raw, "<f4", offset=16).reshape(int(n), 7)
    return float(t), arr


def list_state_files(run_dir: pathlib.Path) -> list[tuple[pathlib.Path, float]]:
    """Return sorted (path, time_s) pairs for all state_*.bin snapshots in run_dir."""
    out: list[tuple[pathlib.Path, float]] = []
    for p in sorted(run_dir.glob("state_*.bin")):
        if p.stem == "state_999":
            continue
        _, t = read_state_header(p)
        out.append((p, t))
    if not out:
        raise FileNotFoundError(f"No state_*.bin files found in {run_dir}")
    return out


def pick_state_for_time(run_dir: pathlib.Path, want_s: float) -> tuple[pathlib.Path, float]:
    """Pick the state_*.bin file in run_dir closest in time to want_s."""
    files = list_state_files(run_dir)
    return min(files, key=lambda item: abs(item[1] - want_s))


def load_case(run_dir: pathlib.Path) -> dict[str, Any]:
    """Load case geometry metadata from run_dir/record.json."""
    rec_path = run_dir / "record.json"
    if not rec_path.exists():
        raise FileNotFoundError(f"Missing record.json in {run_dir}")
    rec = json.loads(rec_path.read_text())
    return rec["case"]


def _window_bounds_mm(case: dict[str, Any]) -> dict[str, Any] | None:
    """Extract collector window opening bounds in mm if defined."""
    circ = case.get("circulation") or {}
    win = circ.get("window")
    if not win:
        return None
    c = np.asarray(win["centre_m"], dtype=float) * 1e3
    u = np.asarray(win["axis_u"], dtype=float)
    n = np.asarray(win["normal"], dtype=float)
    v = np.cross(n, u)
    hu, hv = [float(x) * 1e3 for x in win["half_extents_m"]]
    corners = np.array(
        [
            c + su * hu * u + sv * hv * v
            for su in (-1.0, 1.0)
            for sv in (-1.0, 1.0)
        ]
    )
    return {
        "body": win.get("body"),
        "centre_mm": c,
        "min_mm": corners.min(axis=0),
        "max_mm": corners.max(axis=0),
    }


def body_angle_rad(body: dict[str, Any], t_s: float = 0.0) -> float:
    """Instantaneous rotation angle [rad] of a scene body at time t_s (matches kinematics.rs)."""
    start = float(body.get("start_angle_rad", 0.0))
    omega = float(body.get("omega_rad_s") or 0.0)
    ramp = float(body.get("ramp_s", 0.0))
    if t_s <= 0.0 or omega == 0.0:
        return start
    if ramp > 0.0 and t_s < ramp:
        return start + 0.5 * omega * t_s * t_s / ramp
    return start + omega * (t_s - 0.5 * ramp)


def gear_polygon_xy_mm(
    shape: dict[str, Any],
    angle_rad: float = 0.0,
    *,
    n_flank: int = 12,
    n_tip: int = 4,
    n_root: int = 2,
) -> tuple[np.ndarray, tuple[float, float], float, float]:
    """Return (vertices_mm[N, 2], (cx_mm, cy_mm), tip_radius_mm, root_radius_mm) for a gear shape."""
    pts: list[tuple[float, float]] = []
    if "gear" in shape:
        g = shape["gear"]
        cx, cy = float(g["centre_m"][0]) * 1e3, float(g["centre_m"][1]) * 1e3
        r_tip = float(g["tip_radius_m"]) * 1e3
        r_root = float(g["root_radius_m"]) * 1e3
        z = int(g["teeth"])
        w = float(g["tooth_width_m"]) * 1e3
        pitch = 2.0 * math.pi / z
        a_root = math.asin(min(1.0, 0.5 * w / r_root))
        a_tip = math.asin(min(1.0, 0.5 * w / r_tip))
        for k in range(z):
            c = k * pitch
            for i in range(n_root):
                t = c - 0.5 * pitch + (0.5 * pitch - a_root) * (i / n_root)
                pts.append((r_root * math.cos(t), r_root * math.sin(t)))
            pts.append((r_root * math.cos(c - a_root), r_root * math.sin(c - a_root)))
            pts.append((r_tip * math.cos(c - a_tip), r_tip * math.sin(c - a_tip)))
            for i in range(1, n_tip):
                t = c - a_tip + (2.0 * a_tip) * (i / n_tip)
                pts.append((r_tip * math.cos(t), r_tip * math.sin(t)))
            pts.append((r_tip * math.cos(c + a_tip), r_tip * math.sin(c + a_tip)))
            pts.append((r_root * math.cos(c + a_root), r_root * math.sin(c + a_root)))
            for i in range(1, n_root):
                t = c + a_root + (0.5 * pitch - a_root) * (i / n_root)
                pts.append((r_root * math.cos(t), r_root * math.sin(t)))
    elif "involute_gear" in shape:
        g = shape["involute_gear"]
        cx, cy = float(g["centre_m"][0]) * 1e3, float(g["centre_m"][1]) * 1e3
        m = float(g["module_m"]) * 1e3
        z = int(g["teeth"])
        alpha_n = math.radians(float(g["pressure_angle_deg"]))
        x = float(g["profile_shift"])
        r_tip = 0.5 * float(g["tip_diameter_m"]) * 1e3
        r_root = 0.5 * float(g["root_diameter_m"]) * 1e3
        r_p = 0.5 * m * z
        r_b = r_p * math.cos(alpha_n)
        inv = lambda a: math.tan(a) - a
        psi_p = (0.5 * math.pi + 2.0 * x * math.tan(alpha_n)) / z
        base_half = psi_p + inv(alpha_n)
        psi_at = lambda r: base_half if r <= r_b else base_half - inv(math.acos(min(1.0, max(-1.0, r_b / r))))
        psi_root = psi_at(r_root)
        psi_tip = psi_at(r_tip)
        pitch = 2.0 * math.pi / z
        has_inv = r_tip > r_b
        r_start = max(r_root, r_b)
        a_start = math.acos(min(1.0, max(-1.0, r_b / r_start))) if has_inv else 0.0
        a_tip = math.acos(min(1.0, max(-1.0, r_b / r_tip))) if has_inv else 0.0
        for k in range(z):
            c = k * pitch
            for i in range(n_root):
                t = c - 0.5 * pitch + (0.5 * pitch - psi_root) * (i / n_root)
                pts.append((r_root * math.cos(t), r_root * math.sin(t)))
            if r_root < r_b:
                t = c - base_half
                pts.append((r_root * math.cos(t), r_root * math.sin(t)))
            if has_inv:
                for i in range(n_flank + 1):
                    a = a_start + (a_tip - a_start) * (i / n_flank)
                    r = r_b / math.cos(a)
                    t = c - (base_half - inv(a))
                    pts.append((r * math.cos(t), r * math.sin(t)))
            else:
                pts.append((r_tip * math.cos(c - base_half), r_tip * math.sin(c - base_half)))
            for i in range(1, n_tip):
                t = c - psi_tip + (2.0 * psi_tip) * (i / n_tip)
                pts.append((r_tip * math.cos(t), r_tip * math.sin(t)))
            if has_inv:
                for i in range(n_flank, -1, -1):
                    a = a_start + (a_tip - a_start) * (i / n_flank)
                    r = r_b / math.cos(a)
                    t = c + (base_half - inv(a))
                    pts.append((r * math.cos(t), r * math.sin(t)))
            else:
                pts.append((r_tip * math.cos(c + base_half), r_tip * math.sin(c + base_half)))
            if r_root < r_b:
                t = c + base_half
                pts.append((r_root * math.cos(t), r_root * math.sin(t)))
            for i in range(1, n_root):
                t = c + psi_root + (0.5 * pitch - psi_root) * (i / n_root)
                pts.append((r_root * math.cos(t), r_root * math.sin(t)))
    else:
        raise ValueError(f"Expected 'gear' or 'involute_gear' shape, got {list(shape.keys())}")

    arr = np.asarray(pts, dtype=np.float64)
    c_a, s_a = math.cos(angle_rad), math.sin(angle_rad)
    rot = np.empty_like(arr)
    rot[:, 0] = cx + c_a * arr[:, 0] - s_a * arr[:, 1]
    rot[:, 1] = cy + s_a * arr[:, 0] + c_a * arr[:, 1]
    return rot, (cx, cy), r_tip, r_root


def _draw_rotation_arrow(ax: plt.Axes, cx: float, cy: float, r: float, omega: float) -> None:
    """Draw a curved rotation direction arrow inside a rotating disc or gear."""
    # Positive omega around +z rotates CCW: bottom moves +x (right), top moves -x (left).
    r_arc = r * 0.62
    if omega > 0:
        p0 = (cx - r_arc * 0.72, cy - r_arc * 0.68)
        p1 = (cx + r_arc * 0.72, cy - r_arc * 0.68)
        rad = 0.45
    else:
        p0 = (cx + r_arc * 0.72, cy - r_arc * 0.68)
        p1 = (cx - r_arc * 0.72, cy - r_arc * 0.68)
        rad = -0.45
    ax.add_patch(
        FancyArrowPatch(
            p0,
            p1,
            connectionstyle=f"arc3,rad={rad}",
            arrowstyle="-|>,head_length=5,head_width=3",
            color=INK,
            lw=1.0,
            alpha=0.75,
            zorder=5,
        )
    )


def draw_geometry_xy(
    ax: plt.Axes,
    case: dict[str, Any],
    *,
    show_bath_line: bool = True,
    show_rotation_arrow: bool = True,
    t_s: float = 0.0,
) -> None:
    """Draw housing walls, rotating disks/gears, collector tank + open window, and rest bath line in xy [mm]."""
    hx, hy, _ = [float(v) * 1e3 for v in case["housing"]["size_m"]]
    ax.add_patch(
        Rectangle(
            (0.0, 0.0),
            hx,
            hy,
            fill=False,
            ec=INK,
            lw=1.35,
            zorder=4,
        )
    )

    win = _window_bounds_mm(case)

    for body in case.get("bodies", []):
        label = body.get("label", "")
        shape = body.get("shape", {})
        if "cylinder" in shape:
            cyl = shape["cylinder"]
            cx, cy, _ = [float(v) * 1e3 for v in cyl["centre_m"]]
            r = float(cyl["radius_m"]) * 1e3
            is_dummy = "dummy" in label
            ax.add_patch(
                Circle(
                    (cx, cy),
                    r,
                    fc=SOLID_FILL if not is_dummy else "#efefea",
                    ec=INK if not is_dummy else MUTED,
                    lw=1.2 if not is_dummy else 0.9,
                    ls="-" if not is_dummy else "--",
                    zorder=2,
                )
            )
            omega = float(body.get("omega_rad_s") or 0.0)
            if show_rotation_arrow and abs(omega) > 1e-6:
                _draw_rotation_arrow(ax, cx, cy, r, omega)
        elif "gear" in shape or "involute_gear" in shape:
            angle = body_angle_rad(body, t_s)
            verts, (cx, cy), _, r_root = gear_polygon_xy_mm(shape, angle)
            ax.add_patch(
                Polygon(
                    verts,
                    closed=True,
                    fc=SOLID_FILL,
                    ec=INK,
                    lw=1.1,
                    zorder=2,
                )
            )
            omega = float(body.get("omega_rad_s") or 0.0)
            if show_rotation_arrow and abs(omega) > 1e-6:
                _draw_rotation_arrow(ax, cx, cy, r_root, omega)
        elif "gear" in shape or "involute_gear" in shape:
            g = shape["gear"] if "gear" in shape else shape["involute_gear"]
            cx, cy, cz = [float(v) * 1e3 for v in g["centre_m"]]
            r = (float(g["tip_radius_m"]) if "gear" in shape else 0.5 * float(g["tip_diameter_m"])) * 1e3
            face_w = float(g["face_width_m"]) * 1e3
            if y_slice_mm is not None and abs(y_slice_mm - cy) < r:
                dx = float(np.sqrt(r**2 - (y_slice_mm - cy) ** 2))
                ax.add_patch(
                    Rectangle(
                        (cx - dx, cz - face_w / 2.0),
                        2.0 * dx,
                        face_w,
                        fc=SOLID_FILL,
                        ec=INK,
                        lw=1.1,
                        zorder=3,
                    )
                )
            else:
                ax.add_patch(
                    Rectangle(
                        (cx - r, cz - face_w / 2.0),
                        2.0 * r,
                        face_w,
                        fill=False,
                        ec=MUTED,
                        lw=0.85,
                        ls=":",
                        zorder=2,
                    )
                )
        elif "box" in shape:
            box = shape["box"]
            bx, by, _ = [float(v) * 1e3 for v in box["centre_m"]]
            sx, sy, _ = [float(v) * 1e3 for v in box["size_m"]]
            x0, x1 = bx - sx / 2.0, bx + sx / 2.0
            y0, y1 = by - sy / 2.0, by + sy / 2.0
            ax.add_patch(
                Rectangle(
                    (x0, y0),
                    sx,
                    sy,
                    fc=SOLID_FILL,
                    ec="none",
                    alpha=0.55,
                    zorder=1,
                )
            )
            # Draw box edges; leave open window mouth dashed if attached to this body
            if win and win["body"] == label and abs(win["centre_mm"][0] - x0) < 2.0:
                wy0, wy1 = float(win["min_mm"][1]), float(win["max_mm"][1])
                # Solid walls: bottom, top, right, and left segments outside window
                ax.plot([x0, x1, x1, x0], [y0, y0, y1, y1], color=INK, lw=1.25, zorder=4)
                if wy0 > y0:
                    ax.plot([x0, x0], [y0, wy0], color=INK, lw=1.25, zorder=4)
                if wy1 < y1:
                    ax.plot([x0, x0], [wy1, y1], color=INK, lw=1.25, zorder=4)
                # Open window mouth marker
                ax.plot([x0, x0], [wy0, wy1], color=TEAL, lw=1.8, ls="--", zorder=5)
            else:
                ax.add_patch(
                    Rectangle(
                        (x0, y0),
                        sx,
                        sy,
                        fill=False,
                        ec=INK,
                        lw=1.25,
                        zorder=4,
                    )
                )

    if show_bath_line and "fill_height_m" in case:
        y_bath = float(case["fill_height_m"]) * 1e3
        ax.axhline(y_bath, color=RED, lw=0.95, ls=":", alpha=0.85, zorder=5)

    ax.set_xlim(-4.0, hx + 4.0)
    ax.set_ylim(-4.0, hy + 4.0)
    ax.set_aspect("equal", adjustable="box")


def draw_geometry_xz(
    ax: plt.Axes,
    case: dict[str, Any],
    *,
    y_slice_mm: float | None = None,
    highlight_tank_edges: bool = False,
) -> None:
    """Draw housing walls, collector tank footprint, and optional 90-deg edge markers in xz [mm]."""
    hx, _, hz = [float(v) * 1e3 for v in case["housing"]["size_m"]]
    ax.add_patch(
        Rectangle(
            (0.0, 0.0),
            hx,
            hz,
            fill=False,
            ec=INK,
            lw=1.35,
            zorder=4,
        )
    )

    for body in case.get("bodies", []):
        label = body.get("label", "")
        shape = body.get("shape", {})
        if "cylinder" in shape and "dummy" not in label:
            cyl = shape["cylinder"]
            cx, cy, cz = [float(v) * 1e3 for v in cyl["centre_m"]]
            r = float(cyl["radius_m"]) * 1e3
            length = float(cyl["length_m"]) * 1e3
            # Show disk intersection at y_slice_mm if it intersects, else faint dashed projection
            if y_slice_mm is not None and abs(y_slice_mm - cy) < r:
                dx = float(np.sqrt(r**2 - (y_slice_mm - cy) ** 2))
                ax.add_patch(
                    Rectangle(
                        (cx - dx, cz - length / 2.0),
                        2.0 * dx,
                        length,
                        fc=SOLID_FILL,
                        ec=INK,
                        lw=1.1,
                        zorder=3,
                    )
                )
            else:
                ax.add_patch(
                    Rectangle(
                        (cx - r, cz - length / 2.0),
                        2.0 * r,
                        length,
                        fill=False,
                        ec=MUTED,
                        lw=0.85,
                        ls=":",
                        zorder=2,
                    )
                )
        elif "gear" in shape or "involute_gear" in shape:
            g = shape["gear"] if "gear" in shape else shape["involute_gear"]
            cx, cy, cz = [float(v) * 1e3 for v in g["centre_m"]]
            r = (float(g["tip_radius_m"]) if "gear" in shape else 0.5 * float(g["tip_diameter_m"])) * 1e3
            face_w = float(g["face_width_m"]) * 1e3
            if y_slice_mm is not None and abs(y_slice_mm - cy) < r:
                dx = float(np.sqrt(r**2 - (y_slice_mm - cy) ** 2))
                ax.add_patch(
                    Rectangle(
                        (cx - dx, cz - face_w / 2.0),
                        2.0 * dx,
                        face_w,
                        fc=SOLID_FILL,
                        ec=INK,
                        lw=1.1,
                        zorder=3,
                    )
                )
            else:
                ax.add_patch(
                    Rectangle(
                        (cx - r, cz - face_w / 2.0),
                        2.0 * r,
                        face_w,
                        fill=False,
                        ec=MUTED,
                        lw=0.85,
                        ls=":",
                        zorder=2,
                    )
                )
        elif "box" in shape:
            box = shape["box"]
            bx, _, bz = [float(v) * 1e3 for v in box["centre_m"]]
            sx, _, sz = [float(v) * 1e3 for v in box["size_m"]]
            x0, x1 = bx - sx / 2.0, bx + sx / 2.0
            z0, z1 = bz - sz / 2.0, bz + sz / 2.0
            ax.add_patch(
                Rectangle(
                    (x0, z0),
                    sx,
                    sz,
                    fc=SOLID_FILL,
                    ec=INK,
                    lw=1.3,
                    zorder=3,
                )
            )
            if highlight_tank_edges and "tank" in label:
                back_edges = [(x1, z0), (x1, z1)]
                front_edges = [(x0, z0), (x0, z1)]
                for ex, ez in back_edges:
                    ax.add_patch(
                        Circle((ex, ez), 6.5, fill=False, ec=RED, lw=1.6, zorder=6)
                    )
                for ex, ez in front_edges:
                    ax.add_patch(
                        Circle(
                            (ex, ez),
                            5.5,
                            fill=False,
                            ec=RED,
                            lw=1.2,
                            ls="--",
                            zorder=6,
                        )
                    )

    ax.set_xlim(-4.0, hx + 4.0)
    ax.set_ylim(-4.0, hz + 4.0)
    ax.set_aspect("equal", adjustable="box")


def render_slice_panel(
    ax: plt.Axes,
    state_path: pathlib.Path,
    case: dict[str, Any],
    *,
    plane: str = "xy",
    color_by: str = "speed",
    slice_center_mm: float | None = None,
    slice_half_mm: float | None = None,
    vmin: float | None = None,
    vmax: float | None = None,
    point_size: float | None = None,
    highlight_tank_edges: bool = False,
    show_bath_line: bool = True,
    show_rotation_arrow: bool = True,
    title: str | None = None,
) -> tuple[Any, float, int]:
    """Load one state file, slice particles, draw particles + geometry on ax.

    Returns (mappable, time_s, plotted_particle_count).
    """
    t_s, arr = load_state(state_path)
    pos_mm = arr[:, :3].astype(np.float64) * 1e3
    dp_mm = float(case.get("spacing_m", 0.002)) * 1e3
    hx, hy, hz = [float(v) * 1e3 for v in case["housing"]["size_m"]]

    if slice_half_mm is None:
        slice_half_mm = dp_mm

    if plane == "xy":
        if slice_center_mm is None:
            slice_center_mm = hz / 2.0
        mask = np.abs(pos_mm[:, 2] - slice_center_mm) <= slice_half_mm
        px, py = pos_mm[mask, 0], pos_mm[mask, 1]
    elif plane == "xz":
        if slice_center_mm is None:
            slice_center_mm = 0.5 * float(case.get("fill_height_m", 0.078)) * 1e3
        mask = np.abs(pos_mm[:, 1] - slice_center_mm) <= slice_half_mm
        px, py = pos_mm[mask, 0], pos_mm[mask, 2]
    else:
        raise ValueError(f"Unsupported plane {plane!r}; expected 'xy' or 'xz'")

    if color_by == "speed":
        vals = np.linalg.norm(arr[mask, 3:6].astype(np.float64), axis=1)
        cmap = "Blues"
        lo = -1.5 if vmin is None else vmin
        hi = 8.5 if vmax is None else vmax
    elif color_by == "pressure":
        vals = arr[mask, 6].astype(np.float64) * 1e-3  # kPa
        cmap = "RdBu_r"
        lo = -15.0 if vmin is None else vmin
        hi = 15.0 if vmax is None else vmax
    else:
        raise ValueError(f"Unsupported color_by {color_by!r}; expected 'speed' or 'pressure'")

    if point_size is None:
        point_size = 5.0 if dp_mm >= 3.5 else 2.2

    # Sort by |value| so high-speed / high-pressure features render on top
    order = np.argsort(np.abs(vals))
    px, py, vals = px[order], py[order], vals[order]

    sc = ax.scatter(
        px,
        py,
        c=vals,
        s=point_size,
        cmap=cmap,
        vmin=lo,
        vmax=hi,
        linewidths=0.0,
        rasterized=True,
        zorder=3,
    )

    if plane == "xy":
        draw_geometry_xy(
            ax,
            case,
            show_bath_line=show_bath_line,
            show_rotation_arrow=show_rotation_arrow,
            t_s=t_s,
        )
    else:
        draw_geometry_xz(
            ax,
            case,
            y_slice_mm=slice_center_mm,
            highlight_tank_edges=highlight_tank_edges,
        )

    if title:
        ax.set_title(title, fontsize=9.8, pad=5)

    return sc, t_s, int(mask.sum())


def _colorbar_label(color_by: str) -> str:
    return "speed [m/s]" if color_by == "speed" else "pressure [kPa]"


def cmd_slice(args: argparse.Namespace) -> None:
    run_dir = pathlib.Path(args.run)
    case = load_case(run_dir)
    times = [float(x.strip()) for x in args.times.split(",") if x.strip()]
    n = len(times)
    fig_w = max(6.2, 4.6 * n + 0.9)
    fig_h = 4.6 if args.plane == "xy" else 2.8
    fig, axes = plt.subplots(
        1,
        n,
        figsize=(fig_w, fig_h),
        constrained_layout=True,
        squeeze=False,
        sharex=True,
        sharey=True,
    )
    ax_list = list(axes[0])

    sc = None
    for ax, want in zip(ax_list, times):
        st_path, t_hdr = pick_state_for_time(run_dir, want)
        sc, t_actual, count = render_slice_panel(
            ax,
            st_path,
            case,
            plane=args.plane,
            color_by=args.color,
            slice_center_mm=args.slice_center,
            slice_half_mm=args.slice_half,
            vmin=args.vmin,
            vmax=args.vmax,
        )
        ax.set_title(f"t = {t_actual:.3f} s ({count:,} pts)", fontsize=9.8, pad=5)
        ax.set_xlabel("x [mm]")

    ax_list[0].set_ylabel("y [mm]" if args.plane == "xy" else "z [mm]")
    if sc is not None:
        cbar = fig.colorbar(sc, ax=ax_list, label=_colorbar_label(args.color), shrink=0.82, pad=0.02)
        if args.color == "speed" and args.vmin is None:
            cbar.set_ticks([0, 2, 4, 6, 8])

    if args.title:
        fig.suptitle(args.title, fontsize=10.8, fontweight="bold")

    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=args.dpi)
    plt.close(fig)
    print(f"wrote {out_path}")


def cmd_compare(args: argparse.Namespace) -> None:
    run_dirs = [pathlib.Path(r) for r in args.runs]
    labels = args.labels if args.labels else [p.name for p in run_dirs]
    if len(labels) != len(run_dirs):
        raise SystemExit("--labels count must match --runs count")

    n = len(run_dirs)
    fig_w = max(6.4, 5.6 * n + 0.9)
    fig_h = 4.7 if args.plane == "xy" else 3.0
    fig, axes = plt.subplots(
        1,
        n,
        figsize=(fig_w, fig_h),
        constrained_layout=True,
        squeeze=False,
        sharex=True,
        sharey=True,
    )
    ax_list = list(axes[0])

    sc = None
    for ax, run_dir, label in zip(ax_list, run_dirs, labels):
        case = load_case(run_dir)
        st_path, _ = pick_state_for_time(run_dir, args.time)
        sc, t_actual, count = render_slice_panel(
            ax,
            st_path,
            case,
            plane=args.plane,
            color_by=args.color,
            slice_center_mm=args.slice_center,
            slice_half_mm=args.slice_half,
            vmin=args.vmin,
            vmax=args.vmax,
        )
        ax.set_title(f"{label}  (t = {t_actual:.3f} s)", fontsize=9.8, pad=5)
        ax.set_xlabel("x [mm]")

    ax_list[0].set_ylabel("y [mm]" if args.plane == "xy" else "z [mm]")
    if sc is not None:
        cbar = fig.colorbar(sc, ax=ax_list, label=_colorbar_label(args.color), shrink=0.82, pad=0.02)
        if args.color == "speed" and args.vmin is None:
            cbar.set_ticks([0, 2, 4, 6, 8])

    if args.title:
        fig.suptitle(args.title, fontsize=10.8, fontweight="bold")

    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=args.dpi)
    plt.close(fig)
    print(f"wrote {out_path}")


def render_m1_100(data_root: pathlib.Path, repo_root: pathlib.Path, dpi: int = 140) -> pathlib.Path:
    """M1-100: 2D xy mid-plane comparison of splash_2mm_sym vs splash_2mm_combined at t = 0.30 s."""
    m100 = data_root / "M1-100"
    runs = [
        (m100 / "splash_2mm_sym", "(a) splash_2mm_sym (PASS, 0 runaways, 0.22% ever)"),
        (m100 / "splash_2mm_combined", "(b) splash_2mm_combined (344 runaways, 2.80% ever)"),
    ]
    fig, axes = plt.subplots(1, 2, figsize=(12.6, 5.0), constrained_layout=True, sharex=True, sharey=True)
    sc = None
    for ax, (run_dir, label) in zip(axes, runs):
        case = load_case(run_dir)
        st_path, t_actual = pick_state_for_time(run_dir, 0.30)
        sc, t_actual, _ = render_slice_panel(
            ax,
            st_path,
            case,
            plane="xy",
            color_by="speed",
            slice_center_mm=52.0,
            slice_half_mm=2.0,
            vmin=-1.5,
            vmax=8.5,
            point_size=2.2,
            title=f"{label}\nt = {t_actual:.2f} s",
        )
        ax.set_xlabel("x [mm]")

    axes[0].set_ylabel("y [mm]")
    axes[0].text(304, 18, "collector\ntank", ha="center", va="bottom", fontsize=8, color=INK)
    axes[0].text(260, 206, "window", ha="right", va="center", fontsize=8, color=TEAL)
    axes[0].text(6, 83, "rest bath\n(78 mm)", ha="left", va="bottom", fontsize=7.5, color=RED)

    cbar = fig.colorbar(sc, ax=axes, label="oil speed [m/s]", shrink=0.80, pad=0.015)
    cbar.set_ticks([0, 2, 4, 6, 8])
    fig.suptitle(
        "M1-100: 2 mm splash xy mid-plane slices (|z - 52 mm| <= 2 mm) at t = 0.30 s",
        fontsize=11,
        fontweight="bold",
    )

    out_path = repo_root / "validation" / "runs" / "M1-100" / "slices.png"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=dpi)
    plt.close(fig)
    print(f"wrote {out_path}")
    return out_path


def render_m1_101(data_root: pathlib.Path, repo_root: pathlib.Path, dpi: int = 140) -> pathlib.Path:
    """M1-101: 2D xy mid-plane evolution of splash_2mm_sym_1s at t = 0.15, 0.50, 1.00 s."""
    run_dir = data_root / "M1-101" / "splash_2mm_sym_1s"
    case = load_case(run_dir)
    panels = [
        (0.15, "(a) t = 0.15 s (spin-up & first plume)"),
        (0.50, "(b) t = 0.50 s (window fill & steady splash)"),
        (1.00, "(c) t = 1.00 s (late bath spread 3.01%, tank guard 5.8x)"),
    ]
    fig, axes = plt.subplots(1, 3, figsize=(14.4, 4.4), constrained_layout=True, sharex=True, sharey=True)
    sc = None
    for ax, (want_s, label) in zip(axes, panels):
        st_path, _ = pick_state_for_time(run_dir, want_s)
        sc, _, _ = render_slice_panel(
            ax,
            st_path,
            case,
            plane="xy",
            color_by="speed",
            slice_center_mm=52.0,
            slice_half_mm=2.0,
            vmin=-1.5,
            vmax=8.5,
            point_size=2.0,
            title=label,
        )
        ax.set_xlabel("x [mm]")

    axes[0].set_ylabel("y [mm]")
    axes[0].text(304, 18, "collector\ntank", ha="center", va="bottom", fontsize=7.8, color=INK)
    axes[0].text(260, 206, "window", ha="right", va="center", fontsize=7.8, color=TEAL)
    axes[0].text(6, 83, "rest bath\n(78 mm)", ha="left", va="bottom", fontsize=7.2, color=RED)

    cbar = fig.colorbar(sc, ax=axes, label="oil speed [m/s]", shrink=0.78, pad=0.012)
    cbar.set_ticks([0, 2, 4, 6, 8])
    fig.suptitle(
        "M1-101: splash_2mm_sym_1s xy mid-plane slices (|z - 52 mm| <= 2 mm), 0.15 s to 1.00 s",
        fontsize=11,
        fontweight="bold",
    )

    out_path = repo_root / "validation" / "runs" / "M1-101" / "slices.png"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=dpi)
    plt.close(fig)
    print(f"wrote {out_path}")
    return out_path


def render_m1_102(data_root: pathlib.Path, repo_root: pathlib.Path, dpi: int = 140) -> pathlib.Path:
    """M1-102: 2D spatial slices illustrating Track A (H1 wall-map pressure shock) and Track B (90-deg tank edges)."""
    m102 = data_root / "M1-102"
    m101_run = data_root / "M1-101" / "splash_2mm_sym_1s"

    fig, axes = plt.subplots(
        2,
        2,
        figsize=(13.2, 7.6),
        gridspec_kw={"height_ratios": [1.0, 1.05]},
        constrained_layout=True,
    )

    # Row 0 (Track A): t = 10 ms pressure slices (still_4mm_map vs wall_particles)
    track_a = [
        (
            axes[0, 0],
            m102 / "still_4mm_map_two_sided_20",
            "(a) Track A: still_4mm exact_wall_map (two_sided@20, t = 10 ms)\nH1 ksum mismatch -> wall/corner acoustic shock (p95 +28 kPa)",
        ),
        (
            axes[0, 1],
            m102 / "reset_4mm_wall_particles_two_sided_20",
            "(b) Track A: 4 mm wall_particles (two_sided@20, t = 10 ms)\nDiscrete wall sum matches fluid -> calm hydrostatic bath",
        ),
    ]
    sc_p = None
    for ax, run_dir, label in track_a:
        case = load_case(run_dir)
        st_path, _ = pick_state_for_time(run_dir, 0.010)
        sc_p, _, _ = render_slice_panel(
            ax,
            st_path,
            case,
            plane="xy",
            color_by="pressure",
            slice_center_mm=52.0,
            slice_half_mm=4.0,
            vmin=-15.0,
            vmax=15.0,
            point_size=7.0,
            show_rotation_arrow=False,
            title=label,
        )
        # Zoom vertically to the bath & lower housing so the pressure wave is crystal clear
        ax.set_ylim(-4.0, 140.0)
        ax.set_xlabel("x [mm]")
    axes[0, 0].set_ylabel("y [mm] (mid-plane |z - 52| <= 4 mm)")
    axes[0, 0].text(12, 80, "rest bath (76 mm)", ha="left", va="bottom", fontsize=7.8, color=RED)

    cbar_p = fig.colorbar(sc_p, ax=axes[0, :], label="pressure [kPa]", shrink=0.86, pad=0.015)
    cbar_p.set_ticks([-15, -10, -5, 0, 5, 10, 15])

    # Row 1 (Track B): M1-101 splash_2mm_sym_1s at t = 0.95 s (xz submerged slice + xy mid-plane)
    case_b = load_case(m101_run)
    st_95, _ = pick_state_for_time(m101_run, 0.95)
    y_xz_mm = 35.0

    # (c) Horizontal xz slice through submerged bath (y = 35 mm +/- 2 mm)
    sc_v, _, _ = render_slice_panel(
        axes[1, 0],
        st_95,
        case_b,
        plane="xz",
        color_by="speed",
        slice_center_mm=y_xz_mm,
        slice_half_mm=2.0,
        vmin=-1.5,
        vmax=8.5,
        point_size=3.0,
        highlight_tank_edges=True,
        title="(c) Track B: horizontal xz slice at y = 35 mm (submerged, t = 0.95 s)\n100% of collector_tank guard events on 4 sharp 90-deg edges (69.4% at x = 344 mm)",
    )
    axes[1, 0].set_xlabel("x [mm]")
    axes[1, 0].set_ylabel("z [mm]")
    axes[1, 0].text(304, 52, "collector_tank\n(solid)", ha="center", va="center", fontsize=8.0, color=INK)
    axes[1, 0].annotate(
        "back edges (x = 344 mm)\n69.4% of guard events",
        xy=(338, 84),
        xytext=(128, 72),
        fontsize=7.6,
        color=RED,
        arrowprops={"arrowstyle": "->", "color": RED, "lw": 1.0, "connectionstyle": "arc3,rad=-0.12"},
        zorder=7,
    )
    axes[1, 0].annotate(
        "front edges (30.6%)",
        xy=(259, 20),
        xytext=(138, 12),
        fontsize=7.5,
        color=RED,
        arrowprops={"arrowstyle": "->", "color": RED, "lw": 0.9, "ls": "--"},
        zorder=7,
    )

    # (d) Vertical xy mid-plane at t = 0.95 s showing the return flow behind tank + xz slice line
    render_slice_panel(
        axes[1, 1],
        st_95,
        case_b,
        plane="xy",
        color_by="speed",
        slice_center_mm=52.0,
        slice_half_mm=2.0,
        vmin=-1.5,
        vmax=8.5,
        point_size=2.0,
        title="(d) Track B: vertical xy mid-plane at t = 0.95 s (|z - 52| <= 2 mm)\nReturn flow behind collector_tank (x > 344 mm); dashed line = panel (c) slice",
    )
    axes[1, 1].axhline(y_xz_mm, color=INK, lw=1.0, ls="--", alpha=0.75, zorder=5)
    axes[1, 1].text(10, y_xz_mm + 4, "xz slice (y = 35 mm)", ha="left", va="bottom", fontsize=7.6, color=INK)
    axes[1, 1].text(304, 130, "collector\ntank", ha="center", va="center", fontsize=7.8, color=INK)
    axes[1, 1].text(260, 206, "window\n(0% guard)", ha="right", va="center", fontsize=7.5, color=TEAL)
    axes[1, 1].set_xlabel("x [mm]")
    axes[1, 1].set_ylabel("y [mm]")

    cbar_v = fig.colorbar(sc_v, ax=axes[1, :], label="oil speed [m/s]", shrink=0.84, pad=0.015)
    cbar_v.set_ticks([0, 2, 4, 6, 8])

    fig.suptitle(
        "M1-102: 2D spatial particle slices of the two diagnosed M1-035 blockers",
        fontsize=11.4,
        fontweight="bold",
    )

    out_path = repo_root / "validation" / "runs" / "M1-102" / "slices.png"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=dpi)
    plt.close(fig)
    print(f"wrote {out_path}")
    return out_path


def cmd_backfill(args: argparse.Namespace) -> None:
    data_root = pathlib.Path(args.data_root)
    repo_root = pathlib.Path(args.repo_root)
    dispatch = {
        "M1-100": render_m1_100,
        "M1-101": render_m1_101,
        "M1-102": render_m1_102,
    }
    items = args.items if args.items else ["M1-100", "M1-101", "M1-102"]
    for item in items:
        if item not in dispatch:
            raise SystemExit(f"Unknown backfill item {item!r}; expected one of {sorted(dispatch)}")
        dispatch[item](data_root, repo_root, dpi=args.dpi)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Render 2D spatial particle-slice PNG figures (oil + geometry) from SPH run directories."
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    p_slice = sub.add_parser("slice", help="Render 1+ time snapshots of a single run directory.")
    p_slice.add_argument("--run", required=True, help="Run directory containing record.json and state_*.bin.")
    p_slice.add_argument("--times", required=True, help="Comma-separated target times in seconds (e.g. 0.15,0.50,1.00).")
    p_slice.add_argument("--plane", choices=("xy", "xz"), default="xy", help="Slice plane (default: xy).")
    p_slice.add_argument("--color", choices=("speed", "pressure"), default="speed", help="Particle coloring field.")
    p_slice.add_argument("--slice-center", type=float, default=None, help="Slice center along normal axis in mm.")
    p_slice.add_argument("--slice-half", type=float, default=None, help="Half-thickness of slice slab in mm (default: dp).")
    p_slice.add_argument("--vmin", type=float, default=None, help="Minimum colorbar value.")
    p_slice.add_argument("--vmax", type=float, default=None, help="Maximum colorbar value.")
    p_slice.add_argument("--title", default=None, help="Optional figure super-title.")
    p_slice.add_argument("--out", required=True, help="Output PNG path.")
    p_slice.add_argument("--dpi", type=int, default=140, help="Output DPI (default: 140).")
    p_slice.set_defaults(func=cmd_slice)

    p_cmp = sub.add_parser("compare", help="Render side-by-side 2D slices comparing two or more runs.")
    p_cmp.add_argument("--runs", nargs="+", required=True, help="Run directories to compare.")
    p_cmp.add_argument("--labels", nargs="+", default=None, help="Panel labels matching --runs.")
    p_cmp.add_argument("--time", type=float, required=True, help="Target time in seconds.")
    p_cmp.add_argument("--plane", choices=("xy", "xz"), default="xy", help="Slice plane (default: xy).")
    p_cmp.add_argument("--color", choices=("speed", "pressure"), default="speed", help="Particle coloring field.")
    p_cmp.add_argument("--slice-center", type=float, default=None, help="Slice center along normal axis in mm.")
    p_cmp.add_argument("--slice-half", type=float, default=None, help="Half-thickness of slice slab in mm (default: dp).")
    p_cmp.add_argument("--vmin", type=float, default=None, help="Minimum colorbar value.")
    p_cmp.add_argument("--vmax", type=float, default=None, help="Maximum colorbar value.")
    p_cmp.add_argument("--title", default=None, help="Optional figure super-title.")
    p_cmp.add_argument("--out", required=True, help="Output PNG path.")
    p_cmp.add_argument("--dpi", type=int, default=140, help="Output DPI (default: 140).")
    p_cmp.set_defaults(func=cmd_compare)

    default_repo = pathlib.Path(__file__).resolve().parent.parent
    p_bf = sub.add_parser("backfill", help="Regenerate M1-100, M1-101, and M1-102 2D slice figures.")
    p_bf.add_argument(
        "--data-root",
        default="/work/particlesimulation-data/validation/runs",
        help="Root directory of archived raw run states.",
    )
    p_bf.add_argument(
        "--repo-root",
        default=str(default_repo),
        help="Repository root where validation/runs/M1-10X/slices.png are written.",
    )
    p_bf.add_argument(
        "--items",
        nargs="*",
        default=None,
        help="Optional subset of items to render (M1-100, M1-101, M1-102). Defaults to all three.",
    )
    p_bf.add_argument("--dpi", type=int, default=140, help="Output DPI (default: 140).")
    p_bf.set_defaults(func=cmd_backfill)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

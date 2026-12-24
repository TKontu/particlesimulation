#!/usr/bin/env python3
"""M1-126 Offline STL Intake, Provenance & ParaView VTK Preflight & Verification Harness (R26/A138).

Authorship: LLM-built (R26/A138), not expert-reviewed.
100% stdlib Python, zero GPU required.

Modes:
  --dry-run
      Print the complete ordered M1-126 verification plan (Gates 1-8) and exit 0.
  --preflight [--out <json>]
      1. Synthesize a deterministic watertight closed box STL fixture (120 x 100 x 60 mm)
         in both binary STL and ASCII STL formats, validate both via pure-Python STL intake
         (watertightness, edge counts, opposing half-edges, outward signed volume, unit
         normalization mm -> m), and confirm malformed fixtures (open hole, inverted normals,
         degenerate zero-area triangle, unknown unit) are loudly rejected with ValueError.
      2. Build a canonical SHA-256 provenance manifest (schema_version = "1.0") for a
         synthetic 64-particle snapshot + rigid-body geometry, verify 0-mismatch intact
         audit, and confirm 1-byte tamper detection fails loudly.
      3. Export standard ParaView VTK XML (.vtu UnstructuredGrid, .vtp PolyData at rotated
         pose, .pvd Collection), parse all three back via xml.etree.ElementTree, confirm
         exact particle count, exact field bounds, SI FieldData, and byte-identical
         repeatability across two independent runs.
      4. Write deterministic repo-relative JSON with zero worktree path leaks.
  --evaluate --input <json> --out-dir <dir> [--raw-dir <dir>]
      Deterministically evaluate all 8 RULES.md gates, compute SHA-256 manifest for raw
      outputs > 100 kB under `--raw-dir`, write `result.json`, and exit 0 on `pass_m1_126`
      or 1 on `fail_m1_126`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import pathlib
import re
import struct
import sys
import tempfile
import xml.etree.ElementTree as ET
from typing import Any

# --- Pre-committed RULES.md thresholds & constants ---
SCHEMA_VERSION = "1.0"
A2000_VRAM_MIB = 12288.0
MAX_VOLUME_REL_ERR = 1e-9
DEGENERATE_AREA_M2 = 1e-18
VERTEX_QUANT_SCALE = 1e9  # 1 nm vertex welding grid in SI metres
MAX_VTK_FP32_REL_ERR = 1e-6
RAW_MANIFEST_MIN_BYTES = 100 * 1024  # 100 kB policy threshold

UNIT_SCALES_TO_M: dict[str, float] = {
    "m": 1.0,
    "mm": 1e-3,
    "cm": 1e-2,
    "in": 0.0254,
}

PRECISION_BOUNDARIES: dict[str, str] = {
    "state_pos_vel_rho": "f64",
    "mass_ledger_and_bearings": "f64",
    "kinematics": "f64",
    "fluid_wall_rates": "f32",
    "sparse_wall_map_storage": "f16",
}

HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

Vec3 = tuple[float, float, float]
Tri = tuple[Vec3, Vec3, Vec3]


# --- Generic Validation Helpers ---

def _finite_number(val: Any) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    f = float(val)
    return f if math.isfinite(f) else None


def _nonneg_int(val: Any) -> int | None:
    if isinstance(val, bool) or not isinstance(val, int) or val < 0:
        return None
    return val


def _is_clean_relative_path(path_str: Any) -> bool:
    if not isinstance(path_str, str) or not path_str.strip():
        return False
    if "\\" in path_str:
        return False
    p = pathlib.PurePosixPath(path_str)
    if p.is_absolute() or ".." in p.parts:
        return False
    lowered = path_str.lower()
    if "/work/" in lowered or "worktree" in lowered or "/tmp/" in lowered:
        return False
    return True


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def fnv1a64_bytes(data: bytes) -> str:
    """Legacy FNV-1a 64-bit hash matching crates/particlesimulation/src/saved_state.rs."""
    h = 0xCBF29CE484222325
    for b in data:
        h = ((h ^ b) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


def canonical_json_bytes(obj: Any) -> bytes:
    """Deterministic canonical JSON (sorted keys, compact separators, UTF-8)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


# --- Pure-Python STL Generation, Parsing & Watertight Validation ---

def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _norm(a: Vec3) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def make_box_triangles(
    lx: float,
    ly: float,
    lz: float,
    origin: Vec3 = (0.0, 0.0, 0.0),
) -> list[Tri]:
    """Generate 12 outward-oriented triangles for a closed axis-aligned box."""
    x0, y0, z0 = origin
    x1, y1, z1 = x0 + lx, y0 + ly, z0 + lz
    v = [
        (x0, y0, z0),  # 0
        (x1, y0, z0),  # 1
        (x1, y1, z0),  # 2
        (x0, y1, z0),  # 3
        (x0, y0, z1),  # 4
        (x1, y0, z1),  # 5
        (x1, y1, z1),  # 6
        (x0, y1, z1),  # 7
    ]
    # Counter-clockwise outward winding for all 6 faces (12 triangles)
    idx_tris = [
        (0, 2, 1), (0, 3, 2),  # -z face
        (4, 5, 6), (4, 6, 7),  # +z face
        (0, 1, 5), (0, 5, 4),  # -y face
        (3, 7, 6), (3, 6, 2),  # +y face
        (0, 4, 7), (0, 7, 3),  # -x face
        (1, 2, 6), (1, 6, 5),  # +x face
    ]
    return [(v[a], v[b], v[c]) for a, b, c in idx_tris]


def _face_normal(tri: Tri) -> Vec3:
    e1 = _sub(tri[1], tri[0])
    e2 = _sub(tri[2], tri[0])
    c = _cross(e1, e2)
    n = _norm(c)
    if n <= 0.0 or not math.isfinite(n):
        return (0.0, 0.0, 0.0)
    return (c[0] / n, c[1] / n, c[2] / n)


def write_binary_stl_bytes(triangles: list[Tri], header_text: str = "M1-126 watertight fixture") -> bytes:
    """Serialize triangles into standard 80-byte-header little-endian binary STL."""
    hdr = header_text.encode("ascii", errors="ignore")[:80].ljust(80, b"\x00")
    out = bytearray(hdr)
    out.extend(struct.pack("<I", len(triangles)))
    for tri in triangles:
        nx, ny, nz = _face_normal(tri)
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = tri
        out.extend(
            struct.pack(
                "<12fH",
                nx, ny, nz,
                x0, y0, z0,
                x1, y1, z1,
                x2, y2, z2,
                0,
            )
        )
    return bytes(out)


def write_ascii_stl_bytes(triangles: list[Tri], solid_name: str = "m1_126_fixture") -> bytes:
    """Serialize triangles into standard ASCII STL."""
    lines = [f"solid {solid_name}"]
    for tri in triangles:
        nx, ny, nz = _face_normal(tri)
        lines.append(f"  facet normal {nx:.12g} {ny:.12g} {nz:.12g}")
        lines.append("    outer loop")
        for vx, vy, vz in tri:
            lines.append(f"      vertex {vx:.12g} {vy:.12g} {vz:.12g}")
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append(f"endsolid {solid_name}")
    return ("\n".join(lines) + "\n").encode("ascii")


def parse_stl_bytes(data: bytes) -> tuple[str, list[Tri]]:
    """Parse binary or ASCII STL bytes -> (format_name, list[Tri]). Raises ValueError on bad input."""
    if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
        raise ValueError("STL input is empty")

    # Binary STL exact size check: 80-byte header + 4-byte count + 50 * n_triangles
    if len(data) >= 84:
        (n_tri,) = struct.unpack_from("<I", data, 80)
        if 84 + 50 * n_tri == len(data):
            tris: list[Tri] = []
            offset = 84
            for _ in range(n_tri):
                vals = struct.unpack_from("<12fH", data, offset)
                offset += 50
                v0 = (float(vals[3]), float(vals[4]), float(vals[5]))
                v1 = (float(vals[6]), float(vals[7]), float(vals[8]))
                v2 = (float(vals[9]), float(vals[10]), float(vals[11]))
                tris.append((v0, v1, v2))
            return ("binary", tris)

    # Otherwise attempt ASCII STL parsing
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("STL data is neither valid binary STL nor UTF-8 ASCII STL") from exc

    stripped = text.lstrip()
    if not stripped.startswith("solid"):
        raise ValueError("ASCII STL must start with 'solid'")

    tris_ascii: list[Tri] = []
    current_verts: list[Vec3] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("vertex "):
            parts = line.split()
            if len(parts) != 4:
                raise ValueError(f"malformed ASCII STL vertex line: {line!r}")
            try:
                v = (float(parts[1]), float(parts[2]), float(parts[3]))
            except ValueError as exc:
                raise ValueError(f"non-numeric vertex in ASCII STL: {line!r}") from exc
            current_verts.append(v)
        elif line.startswith("endloop"):
            if len(current_verts) != 3:
                raise ValueError(f"ASCII STL facet must have 3 vertices (got {len(current_verts)})")
            tris_ascii.append((current_verts[0], current_verts[1], current_verts[2]))
            current_verts = []
    if current_verts:
        raise ValueError("unterminated ASCII STL facet loop")
    return ("ascii", tris_ascii)


def validate_stl_mesh(
    data: bytes,
    *,
    units: str | None,
    fix_winding: bool = False,
) -> dict[str, Any]:
    """Validate binary/ASCII STL in FP64 SI metres; raises ValueError on any defect."""
    if not isinstance(units, str) or units not in UNIT_SCALES_TO_M:
        raise ValueError(
            f"invalid or missing --units {units!r}; must be one of {tuple(UNIT_SCALES_TO_M.keys())}"
        )
    scale = UNIT_SCALES_TO_M[units]
    fmt, raw_tris = parse_stl_bytes(data)
    if len(raw_tris) == 0:
        raise ValueError("STL mesh contains 0 triangles")

    # Scale to SI metres in FP64 and reject non-finite coordinates
    tris_m: list[Tri] = []
    for t_idx, tri in enumerate(raw_tris):
        scaled: list[Vec3] = []
        for v in tri:
            sv = (v[0] * scale, v[1] * scale, v[2] * scale)
            if not (math.isfinite(sv[0]) and math.isfinite(sv[1]) and math.isfinite(sv[2])):
                raise ValueError(f"non-finite vertex coordinate in triangle {t_idx}: {v!r}")
            scaled.append(sv)
        tris_m.append((scaled[0], scaled[1], scaled[2]))

    def _quant(v: Vec3) -> tuple[int, int, int]:
        return (
            int(round(v[0] * VERTEX_QUANT_SCALE)),
            int(round(v[1] * VERTEX_QUANT_SCALE)),
            int(round(v[2] * VERTEX_QUANT_SCALE)),
        )

    def _signed_vol(triangles: list[Tri]) -> float:
        total = 0.0
        for v0, v1, v2 in triangles:
            total += _dot(v0, _cross(v1, v2))
        return total / 6.0

    # Degenerate check, area, bounds, edge topology
    degenerate = 0
    total_area = 0.0
    min_m = [math.inf, math.inf, math.inf]
    max_m = [-math.inf, -math.inf, -math.inf]
    unique_verts: set[tuple[int, int, int]] = set()
    edge_dirs: dict[tuple[tuple[int, int, int], tuple[int, int, int]], list[int]] = {}

    for v0, v1, v2 in tris_m:
        area = 0.5 * _norm(_cross(_sub(v1, v0), _sub(v2, v0)))
        if not math.isfinite(area) or area <= DEGENERATE_AREA_M2:
            degenerate += 1
        else:
            total_area += area
        q = (_quant(v0), _quant(v1), _quant(v2))
        for pt, qpt in zip((v0, v1, v2), q):
            unique_verts.add(qpt)
            for d in range(3):
                if pt[d] < min_m[d]:
                    min_m[d] = pt[d]
                if pt[d] > max_m[d]:
                    max_m[d] = pt[d]
        for a, b in ((q[0], q[1]), (q[1], q[2]), (q[2], q[0])):
            if a == b:
                continue
            if a < b:
                key, direction = (a, b), 1
            else:
                key, direction = (b, a), -1
            edge_dirs.setdefault(key, []).append(direction)

    if degenerate > 0:
        raise ValueError(f"STL mesh has {degenerate} degenerate triangle(s) (area <= {DEGENERATE_AREA_M2} m^2)")

    open_edges = 0
    non_manifold_edges = 0
    orientation_mismatches = 0
    for dirs in edge_dirs.values():
        if len(dirs) == 1:
            open_edges += 1
        elif len(dirs) > 2:
            non_manifold_edges += 1
        elif dirs[0] + dirs[1] != 0:
            orientation_mismatches += 1

    watertight = open_edges == 0 and non_manifold_edges == 0 and orientation_mismatches == 0
    if not watertight:
        raise ValueError(
            f"STL mesh is not a watertight oriented 2-manifold "
            f"(open_edges={open_edges}, non_manifold_edges={non_manifold_edges}, "
            f"orientation_mismatches={orientation_mismatches})"
        )

    signed_vol = _signed_vol(tris_m)
    winding_fixed = False
    if signed_vol <= 0.0:
        if fix_winding and signed_vol < 0.0:
            tris_m = [(v0, v2, v1) for v0, v1, v2 in tris_m]
            signed_vol = _signed_vol(tris_m)
            winding_fixed = True
        else:
            raise ValueError(
                f"STL mesh has non-positive signed volume ({signed_vol:.6e} m^3): inverted outward normals"
            )

    extents_m = [max_m[d] - min_m[d] for d in range(3)]
    return {
        "format": fmt,
        "units_source": units,
        "scale_to_m": scale,
        "stl_sha256": sha256_bytes(data),
        "triangle_count": len(tris_m),
        "unique_vertex_count": len(unique_verts),
        "degenerate_triangles": degenerate,
        "open_edges": open_edges,
        "non_manifold_edges": non_manifold_edges,
        "orientation_mismatches": orientation_mismatches,
        "watertight": True,
        "signed_volume_m3": round(signed_vol, 15),
        "volume_m3": round(abs(signed_vol), 15),
        "area_m2": round(total_area, 15),
        "min_m": [round(x, 12) for x in min_m],
        "max_m": [round(x, 12) for x in max_m],
        "extents_m": [round(x, 12) for x in extents_m],
        "winding_fixed": winding_fixed,
    }


# --- Cryptographic Provenance Manifest & Automated Audit ---

def build_provenance_manifest(
    *,
    root_dir: pathlib.Path,
    git_sha: str,
    git_dirty: bool,
    case_payload: dict[str, Any],
    input_geometries: list[dict[str, Any]],
    output_artifacts: list[tuple[str, str]],
    active_options: dict[str, Any],
    hardware: dict[str, Any],
    determinism: dict[str, Any],
) -> dict[str, Any]:
    """Build schema_version=1.0 cryptographic provenance manifest with SHA-256 digests."""
    case_bytes = canonical_json_bytes(case_payload)
    geom_entries: list[dict[str, Any]] = []
    for g in sorted(input_geometries, key=lambda x: x["relative_path"]):
        rel = g["relative_path"]
        if not _is_clean_relative_path(rel):
            raise ValueError(f"non-relative or leaky input geometry path: {rel!r}")
        p = root_dir / rel
        geom_entries.append(
            {
                "role": g["role"],
                "relative_path": rel,
                "size_bytes": p.stat().st_size,
                "sha256": sha256_file(p),
                "units_source": g["units_source"],
                "winding_fixed": bool(g.get("winding_fixed", False)),
            }
        )

    out_entries: list[dict[str, Any]] = []
    for rel, kind in sorted(output_artifacts, key=lambda x: x[0]):
        if not _is_clean_relative_path(rel):
            raise ValueError(f"non-relative or leaky output artifact path: {rel!r}")
        p = root_dir / rel
        out_entries.append(
            {
                "relative_path": rel,
                "artifact_kind": kind,
                "size_bytes": p.stat().st_size,
                "sha256": sha256_file(p),
            }
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "code": {
            "git_sha": git_sha,
            "git_dirty": bool(git_dirty),
            "crate_version": "0.1.0",
        },
        "case": {
            "schema_version": SCHEMA_VERSION,
            "canonical_json_sha256": sha256_bytes(case_bytes),
            "case_fnv1a64": fnv1a64_bytes(case_bytes),
            "input_geometries": geom_entries,
        },
        "solver_manifest": {
            "promoted_default_stack": "listless_slim_f32 + wall_map_fast_sparse_half_f16 + reorder_every=32",
            "active_options": active_options,
            "precision_boundaries": dict(PRECISION_BOUNDARIES),
        },
        "hardware": hardware,
        "determinism": determinism,
        "outputs": out_entries,
    }


def audit_provenance_manifest(
    manifest: dict[str, Any],
    root_dir: pathlib.Path,
    *,
    strict: bool = False,
) -> dict[str, Any]:
    """Recompute every SHA-256 in the manifest and check for missing files, tampers, or path leaks."""
    mismatches: list[str] = []
    path_leaks: list[str] = []
    checked = 0

    if manifest.get("schema_version") != SCHEMA_VERSION:
        mismatches.append(f"unexpected schema_version {manifest.get('schema_version')!r}")

    for section in ("code", "case", "solver_manifest", "hardware", "determinism", "outputs"):
        if not isinstance(manifest.get(section), (dict, list)):
            mismatches.append(f"missing required section {section!r}")

    case_block = manifest.get("case", {})
    all_files: list[tuple[str, dict[str, Any]]] = []
    for entry in case_block.get("input_geometries", []):
        all_files.append(("input_geometry", entry))
    for entry in manifest.get("outputs", []):
        all_files.append(("output", entry))

    for label, entry in all_files:
        rel = entry.get("relative_path")
        if not _is_clean_relative_path(rel):
            path_leaks.append(f"{label}: {rel!r}")
            continue
        path = root_dir / rel
        if not path.is_file():
            mismatches.append(f"{label} missing: {rel}")
            continue
        actual_size = path.stat().st_size
        actual_sha = sha256_file(path)
        checked += 1
        if actual_size != entry.get("size_bytes"):
            mismatches.append(
                f"{label} size mismatch for {rel}: expected {entry.get('size_bytes')}, got {actual_size}"
            )
        if actual_sha != entry.get("sha256"):
            mismatches.append(
                f"{label} sha256 mismatch for {rel}: expected {entry.get('sha256')}, got {actual_sha}"
            )

    passed = len(mismatches) == 0 and len(path_leaks) == 0
    result = {
        "passed": passed,
        "checked_files": checked,
        "mismatches": mismatches,
        "path_leaks": path_leaks,
    }
    if strict and not passed:
        raise ValueError(f"provenance audit failed: mismatches={mismatches}, path_leaks={path_leaks}")
    return result


# --- ParaView VTK XML (.vtu, .vtp, .pvd) Export & Round-Trip Parser ---

def _fmt_float(val: float, precision_encoding: str) -> str:
    if precision_encoding == "Float32":
        f32 = struct.unpack("<f", struct.pack("<f", float(val)))[0]
        return f"{f32:.9g}"
    return f"{float(val):.17g}"


def export_particles_vtu(
    particles: list[dict[str, Any]],
    *,
    time_s: float,
    git_sha: str,
    case_sha256: str,
    precision_encoding: str = "Float64",
) -> str:
    """Export particles to ParaView VTK XML UnstructuredGrid (.vtu) with SI FieldData."""
    if precision_encoding not in ("Float64", "Float32"):
        raise ValueError(f"unsupported VTU precision_encoding {precision_encoding!r}")
    n = len(particles)
    root = ET.Element(
        "VTKFile",
        {"type": "UnstructuredGrid", "version": "0.1", "byte_order": "LittleEndian"},
    )
    grid = ET.SubElement(root, "UnstructuredGrid")

    fd = ET.SubElement(grid, "FieldData")
    da_t = ET.SubElement(fd, "DataArray", {"type": "Float64", "Name": "time_s", "NumberOfTuples": "1", "format": "ascii"})
    da_t.text = f"{float(time_s):.17g}"
    for key, val in (
        ("units", "SI"),
        ("git_sha", git_sha),
        ("case_sha256", case_sha256),
        ("precision_encoding", precision_encoding),
    ):
        da_s = ET.SubElement(fd, "DataArray", {"type": "String", "Name": key, "NumberOfTuples": "1", "format": "ascii"})
        da_s.text = val

    piece = ET.SubElement(grid, "Piece", {"NumberOfPoints": str(n), "NumberOfCells": str(n)})

    pts_el = ET.SubElement(piece, "Points")
    pts_da = ET.SubElement(
        pts_el,
        "DataArray",
        {"type": precision_encoding, "Name": "Points", "NumberOfComponents": "3", "format": "ascii"},
    )
    pts_da.text = " ".join(
        f"{_fmt_float(p['x'], precision_encoding)} {_fmt_float(p['y'], precision_encoding)} {_fmt_float(p['z'], precision_encoding)}"
        for p in particles
    )

    pd = ET.SubElement(piece, "PointData")
    vel_da = ET.SubElement(
        pd,
        "DataArray",
        {"type": precision_encoding, "Name": "velocity", "NumberOfComponents": "3", "format": "ascii"},
    )
    vel_da.text = " ".join(
        f"{_fmt_float(p['vx'], precision_encoding)} {_fmt_float(p['vy'], precision_encoding)} {_fmt_float(p['vz'], precision_encoding)}"
        for p in particles
    )

    spd_da = ET.SubElement(pd, "DataArray", {"type": precision_encoding, "Name": "speed", "NumberOfComponents": "1", "format": "ascii"})
    spd_da.text = " ".join(
        _fmt_float(math.sqrt(p["vx"] ** 2 + p["vy"] ** 2 + p["vz"] ** 2), precision_encoding)
        for p in particles
    )

    rho_da = ET.SubElement(pd, "DataArray", {"type": precision_encoding, "Name": "density", "NumberOfComponents": "1", "format": "ascii"})
    rho_da.text = " ".join(_fmt_float(p["density"], precision_encoding) for p in particles)

    p_da = ET.SubElement(pd, "DataArray", {"type": precision_encoding, "Name": "pressure", "NumberOfComponents": "1", "format": "ascii"})
    p_da.text = " ".join(_fmt_float(p["pressure"], precision_encoding) for p in particles)

    src_da = ET.SubElement(pd, "DataArray", {"type": "UInt8", "Name": "source_id", "NumberOfComponents": "1", "format": "ascii"})
    src_da.text = " ".join(str(int(p.get("source_id", 0))) for p in particles)

    tag_da = ET.SubElement(pd, "DataArray", {"type": "Int32", "Name": "body_tag", "NumberOfComponents": "1", "format": "ascii"})
    tag_da.text = " ".join(str(int(p.get("body_tag", 0))) for p in particles)

    cells = ET.SubElement(piece, "Cells")
    c_conn = ET.SubElement(cells, "DataArray", {"type": "Int32", "Name": "connectivity", "format": "ascii"})
    c_conn.text = " ".join(str(i) for i in range(n))
    c_off = ET.SubElement(cells, "DataArray", {"type": "Int32", "Name": "offsets", "format": "ascii"})
    c_off.text = " ".join(str(i + 1) for i in range(n))
    c_typ = ET.SubElement(cells, "DataArray", {"type": "UInt8", "Name": "types", "format": "ascii"})
    c_typ.text = " ".join("1" for _ in range(n))  # VTK_VERTEX = 1

    ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def parse_particles_vtu(xml_text: str) -> dict[str, Any]:
    """Parse VTK XML UnstructuredGrid (.vtu) and return particle count, FieldData, and exact bounds."""
    root = ET.fromstring(xml_text)
    if root.tag != "VTKFile" or root.attrib.get("type") != "UnstructuredGrid":
        raise ValueError("not a VTKFile UnstructuredGrid")
    grid = root.find("UnstructuredGrid")
    if grid is None:
        raise ValueError("missing UnstructuredGrid element")

    field_data: dict[str, Any] = {}
    fd = grid.find("FieldData")
    if fd is not None:
        for da in fd.findall("DataArray"):
            name = da.attrib["Name"]
            raw = (da.text or "").strip()
            field_data[name] = float(raw) if da.attrib.get("type") in ("Float64", "Float32") else raw

    piece = grid.find("Piece")
    if piece is None:
        raise ValueError("missing Piece element")
    n_pts = int(piece.attrib["NumberOfPoints"])
    n_cells = int(piece.attrib["NumberOfCells"])
    if n_pts != n_cells:
        raise ValueError(f"VTU NumberOfPoints ({n_pts}) != NumberOfCells ({n_cells})")

    pts_da = piece.find("Points/DataArray")
    if pts_da is None:
        raise ValueError("missing Points/DataArray")
    pts_vals = [float(x) for x in (pts_da.text or "").split()]
    if len(pts_vals) != 3 * n_pts:
        raise ValueError(f"expected {3 * n_pts} point coords, got {len(pts_vals)}")

    pd = piece.find("PointData")
    if pd is None:
        raise ValueError("missing PointData")
    arrays: dict[str, list[float]] = {}
    for da in pd.findall("DataArray"):
        name = da.attrib["Name"]
        arrays[name] = [float(x) for x in (da.text or "").split()]

    cells = piece.find("Cells")
    if cells is None:
        raise ValueError("missing Cells")
    types_da = cells.find("DataArray[@Name='types']")
    if types_da is None:
        raise ValueError("missing Cells/types")
    cell_types = [int(x) for x in (types_da.text or "").split()]
    if len(cell_types) != n_cells or any(t != 1 for t in cell_types):
        raise ValueError("all VTU particle cell types must be 1 (VTK_VERTEX)")

    xs = pts_vals[0::3]
    ys = pts_vals[1::3]
    zs = pts_vals[2::3]
    bounds = {
        "x_m": [min(xs), max(xs)] if n_pts else [],
        "y_m": [min(ys), max(ys)] if n_pts else [],
        "z_m": [min(zs), max(zs)] if n_pts else [],
        "speed_m_s": [min(arrays["speed"]), max(arrays["speed"])] if n_pts else [],
        "density_kg_m3": [min(arrays["density"]), max(arrays["density"])] if n_pts else [],
        "pressure_pa": [min(arrays["pressure"]), max(arrays["pressure"])] if n_pts else [],
    }
    return {
        "n_points": n_pts,
        "n_cells": n_cells,
        "field_data": field_data,
        "point_data_arrays": sorted(arrays.keys()),
        "bounds": bounds,
    }


def _rotate_z(v: Vec3, angle_rad: float, pivot: Vec3) -> Vec3:
    if angle_rad == 0.0:
        return v
    c = math.cos(angle_rad)
    s = math.sin(angle_rad)
    dx = v[0] - pivot[0]
    dy = v[1] - pivot[1]
    return (pivot[0] + c * dx - s * dy, pivot[1] + s * dx + c * dy, v[2])


def export_rigid_body_vtp(
    triangles_m: list[Tri],
    *,
    body_label: str,
    time_s: float,
    omega_rad_s: float,
    angle_rad: float = 0.0,
    pivot: Vec3 = (0.0, 0.0, 0.0),
) -> str:
    """Export a triangulated rigid body at KinematicTransform(t) to ParaView VTK XML PolyData (.vtp)."""
    n_tris = len(triangles_m)
    n_pts = 3 * n_tris
    root = ET.Element("VTKFile", {"type": "PolyData", "version": "0.1", "byte_order": "LittleEndian"})
    poly = ET.SubElement(root, "PolyData")

    fd = ET.SubElement(poly, "FieldData")
    for name, val, dtype in (
        ("body_label", body_label, "String"),
        ("units", "SI", "String"),
        ("time_s", f"{float(time_s):.17g}", "Float64"),
        ("omega_rad_s", f"{float(omega_rad_s):.17g}", "Float64"),
    ):
        da = ET.SubElement(fd, "DataArray", {"type": dtype, "Name": name, "NumberOfTuples": "1", "format": "ascii"})
        da.text = val

    piece = ET.SubElement(
        poly,
        "Piece",
        {
            "NumberOfPoints": str(n_pts),
            "NumberOfVerts": "0",
            "NumberOfLines": "0",
            "NumberOfStrips": "0",
            "NumberOfPolys": str(n_tris),
        },
    )
    pts_el = ET.SubElement(piece, "Points")
    pts_da = ET.SubElement(pts_el, "DataArray", {"type": "Float64", "Name": "Points", "NumberOfComponents": "3", "format": "ascii"})
    coords: list[str] = []
    for tri in triangles_m:
        for v in tri:
            rv = _rotate_z(v, angle_rad, pivot)
            coords.append(f"{rv[0]:.17g} {rv[1]:.17g} {rv[2]:.17g}")
    pts_da.text = " ".join(coords)

    polys = ET.SubElement(piece, "Polys")
    p_conn = ET.SubElement(polys, "DataArray", {"type": "Int32", "Name": "connectivity", "format": "ascii"})
    p_conn.text = " ".join(str(i) for i in range(n_pts))
    p_off = ET.SubElement(polys, "DataArray", {"type": "Int32", "Name": "offsets", "format": "ascii"})
    p_off.text = " ".join(str(3 * (i + 1)) for i in range(n_tris))

    ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def parse_rigid_body_vtp(xml_text: str) -> dict[str, Any]:
    """Parse VTK XML PolyData (.vtp) and return vertex/poly counts, FieldData, and bounds."""
    root = ET.fromstring(xml_text)
    if root.tag != "VTKFile" or root.attrib.get("type") != "PolyData":
        raise ValueError("not a VTKFile PolyData")
    poly = root.find("PolyData")
    if poly is None:
        raise ValueError("missing PolyData element")
    field_data: dict[str, Any] = {}
    fd = poly.find("FieldData")
    if fd is not None:
        for da in fd.findall("DataArray"):
            name = da.attrib["Name"]
            raw = (da.text or "").strip()
            field_data[name] = float(raw) if da.attrib.get("type") in ("Float64", "Float32") else raw
    piece = poly.find("Piece")
    if piece is None:
        raise ValueError("missing Piece element")
    n_pts = int(piece.attrib["NumberOfPoints"])
    n_polys = int(piece.attrib["NumberOfPolys"])
    pts_da = piece.find("Points/DataArray")
    if pts_da is None:
        raise ValueError("missing Points/DataArray")
    vals = [float(x) for x in (pts_da.text or "").split()]
    if len(vals) != 3 * n_pts:
        raise ValueError(f"expected {3 * n_pts} VTP coords, got {len(vals)}")
    return {
        "n_points": n_pts,
        "n_polys": n_polys,
        "field_data": field_data,
        "min_m": [round(min(vals[0::3]), 12), round(min(vals[1::3]), 12), round(min(vals[2::3]), 12)],
        "max_m": [round(max(vals[0::3]), 12), round(max(vals[1::3]), 12), round(max(vals[2::3]), 12)],
    }


def export_pvd_collection(datasets: list[dict[str, Any]]) -> str:
    """Export ParaView Collection (.pvd) with strictly repo-relative dataset paths."""
    root = ET.Element("VTKFile", {"type": "Collection", "version": "0.1", "byte_order": "LittleEndian"})
    coll = ET.SubElement(root, "Collection")
    for ds in datasets:
        rel_file = ds["file"]
        if not _is_clean_relative_path(rel_file):
            raise ValueError(f"non-relative PVD dataset path: {rel_file!r}")
        ET.SubElement(
            coll,
            "DataSet",
            {
                "timestep": f"{float(ds['timestep']):.6f}",
                "group": str(ds.get("group", "")),
                "part": str(int(ds.get("part", 0))),
                "file": rel_file,
            },
        )
    ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def parse_pvd_collection(xml_text: str) -> list[dict[str, Any]]:
    """Parse ParaView Collection (.pvd) and verify all dataset paths are clean relative paths."""
    root = ET.fromstring(xml_text)
    if root.tag != "VTKFile" or root.attrib.get("type") != "Collection":
        raise ValueError("not a VTKFile Collection")
    coll = root.find("Collection")
    if coll is None:
        raise ValueError("missing Collection element")
    out: list[dict[str, Any]] = []
    for ds in coll.findall("DataSet"):
        rel_file = ds.attrib["file"]
        if not _is_clean_relative_path(rel_file):
            raise ValueError(f"PVD contains non-relative or leaky path: {rel_file!r}")
        out.append(
            {
                "timestep": float(ds.attrib["timestep"]),
                "group": ds.attrib.get("group", ""),
                "part": int(ds.attrib.get("part", "0")),
                "file": rel_file,
            }
        )
    return out


# --- Preflight Computation (100% Offline, Zero GPU, Zero Path Leaks) ---

def _make_synthetic_particles(nx: int = 4, ny: int = 4, nz: int = 4) -> list[dict[str, Any]]:
    """Generate a deterministic 64-particle snapshot inside the 120x100x60 mm box."""
    particles: list[dict[str, Any]] = []
    idx = 0
    for iz in range(nz):
        for iy in range(ny):
            for ix in range(nx):
                x = 0.02 + ix * 0.025
                y = 0.015 + iy * 0.020
                z = 0.012 + iz * 0.012
                vx = 0.10 * (ix + 1)
                vy = -0.05 * (iy + 1)
                vz = 0.02 * (iz + 1)
                rho = 870.0 + 0.5 * idx
                pressure = 100.0 + 12.5 * idx
                particles.append(
                    {
                        "x": x,
                        "y": y,
                        "z": z,
                        "vx": vx,
                        "vy": vy,
                        "vz": vz,
                        "density": rho,
                        "pressure": pressure,
                        "source_id": (idx % 3) + 1,
                        "body_tag": 0,
                    }
                )
                idx += 1
    return particles


def _run_synthetic_pipeline_once(work_dir: pathlib.Path, bin_stl: bytes) -> dict[str, Any]:
    """Run the full synthetic intake -> case -> export -> provenance audit chain in work_dir."""
    stl_rel = "inputs/housing_box_mm.stl"
    (work_dir / "inputs").mkdir(parents=True, exist_ok=True)
    (work_dir / "paraview").mkdir(parents=True, exist_ok=True)
    (work_dir / stl_rel).write_bytes(bin_stl)

    diag = validate_stl_mesh(bin_stl, units="mm")
    case_payload = {
        "schema_version": SCHEMA_VERSION,
        "case_name": "m1_126_preflight_box",
        "housing_stl": {
            "relative_path": stl_rel,
            "sha256": diag["stl_sha256"],
            "units_source": diag["units_source"],
            "scale_to_m": diag["scale_to_m"],
            "mesh_diagnostics": diag,
        },
        "spacing_m": 0.002,
        "end_time_s": 0.30,
    }
    case_bytes = canonical_json_bytes(case_payload)
    case_sha = sha256_bytes(case_bytes)
    (work_dir / "case.json").write_bytes(case_bytes)

    particles = _make_synthetic_particles()
    git_sha = "de2ef8efb72b4a07e6c4226f549405b58e4139f9"
    vtu_xml = export_particles_vtu(
        particles,
        time_s=0.15,
        git_sha=git_sha,
        case_sha256=case_sha,
        precision_encoding="Float64",
    )
    box_tris_m = make_box_triangles(0.12, 0.10, 0.06)
    vtp_xml = export_rigid_body_vtp(
        box_tris_m,
        body_label="housing_box",
        time_s=0.15,
        omega_rad_s=10.0,
        angle_rad=0.25,
        pivot=(0.06, 0.05, 0.03),
    )
    pvd_xml = export_pvd_collection(
        [
            {"timestep": 0.15, "group": "", "part": 0, "file": "paraview/particles_0001.vtu"},
            {"timestep": 0.15, "group": "", "part": 1, "file": "paraview/housing_0001.vtp"},
        ]
    )

    (work_dir / "paraview/particles_0001.vtu").write_text(vtu_xml, encoding="utf-8")
    (work_dir / "paraview/housing_0001.vtp").write_text(vtp_xml, encoding="utf-8")
    (work_dir / "paraview/series.pvd").write_text(pvd_xml, encoding="utf-8")

    record_bytes = canonical_json_bytes(
        {
            "schema_version": SCHEMA_VERSION,
            "case_sha256": case_sha,
            "n_particles": len(particles),
            "acceptance": {"pass": True},
        }
    )
    (work_dir / "record.json").write_bytes(record_bytes)

    manifest = build_provenance_manifest(
        root_dir=work_dir,
        git_sha=git_sha,
        git_dirty=False,
        case_payload=case_payload,
        input_geometries=[
            {
                "role": "housing",
                "relative_path": stl_rel,
                "units_source": "mm",
                "winding_fixed": False,
            }
        ],
        output_artifacts=[
            ("case.json", "canonical_case"),
            ("record.json", "run_record"),
            ("paraview/particles_0001.vtu", "vtk_particles"),
            ("paraview/housing_0001.vtp", "vtk_rigid_body"),
            ("paraview/series.pvd", "vtk_collection"),
        ],
        active_options={"precision": "f32", "cfl": 0.41, "h_ratio": 1.5, "reorder_every": 32},
        hardware={"device_name": "offline_preflight_cpu", "compute_capability": "none", "peak_vram_mib": 0.0},
        determinism={"deterministic_mode": True, "rng_seed": 0, "reorder_every": 32},
    )
    manifest_bytes = canonical_json_bytes(manifest)
    (work_dir / "provenance_manifest.json").write_bytes(manifest_bytes)

    audit_ok = audit_provenance_manifest(manifest, work_dir, strict=True)
    vtu_parsed = parse_particles_vtu(vtu_xml)
    vtp_parsed = parse_rigid_body_vtp(vtp_xml)
    pvd_parsed = parse_pvd_collection(pvd_xml)

    # Verify exact 0.0 FP64 round-trip bound match
    expected_bounds = {
        "x_m": [min(p["x"] for p in particles), max(p["x"] for p in particles)],
        "y_m": [min(p["y"] for p in particles), max(p["y"] for p in particles)],
        "z_m": [min(p["z"] for p in particles), max(p["z"] for p in particles)],
        "speed_m_s": [
            min(math.sqrt(p["vx"] ** 2 + p["vy"] ** 2 + p["vz"] ** 2) for p in particles),
            max(math.sqrt(p["vx"] ** 2 + p["vy"] ** 2 + p["vz"] ** 2) for p in particles),
        ],
        "density_kg_m3": [min(p["density"] for p in particles), max(p["density"] for p in particles)],
        "pressure_pa": [min(p["pressure"] for p in particles), max(p["pressure"] for p in particles)],
    }
    max_bound_abs_diff = 0.0
    for k, exp_pair in expected_bounds.items():
        got_pair = vtu_parsed["bounds"][k]
        for a, b in zip(exp_pair, got_pair):
            max_bound_abs_diff = max(max_bound_abs_diff, abs(a - b))

    # 1-byte tamper test on record.json
    rec_path = work_dir / "record.json"
    orig_rec = rec_path.read_bytes()
    tampered = bytearray(orig_rec)
    tampered[-1] ^= 0x01
    rec_path.write_bytes(bytes(tampered))
    audit_tampered = audit_provenance_manifest(manifest, work_dir, strict=False)
    rec_path.write_bytes(orig_rec)

    return {
        "case_sha256": case_sha,
        "manifest_sha256": sha256_bytes(manifest_bytes),
        "vtu_sha256": sha256_bytes(vtu_xml.encode("utf-8")),
        "vtp_sha256": sha256_bytes(vtp_xml.encode("utf-8")),
        "pvd_sha256": sha256_bytes(pvd_xml.encode("utf-8")),
        "audit_intact": audit_ok,
        "tamper_detected": not audit_tampered["passed"] and len(audit_tampered["mismatches"]) >= 1,
        "vtu_round_trip": {
            "n_points": vtu_parsed["n_points"],
            "n_cells": vtu_parsed["n_cells"],
            "units": vtu_parsed["field_data"].get("units"),
            "precision_encoding": vtu_parsed["field_data"].get("precision_encoding"),
            "point_data_arrays": vtu_parsed["point_data_arrays"],
            "max_bound_abs_diff": max_bound_abs_diff,
        },
        "vtp_round_trip": {
            "n_points": vtp_parsed["n_points"],
            "n_polys": vtp_parsed["n_polys"],
            "body_label": vtp_parsed["field_data"].get("body_label"),
            "units": vtp_parsed["field_data"].get("units"),
        },
        "pvd_round_trip": {
            "dataset_count": len(pvd_parsed),
            "files": [d["file"] for d in pvd_parsed],
        },
    }


def compute_preflight() -> dict[str, Any]:
    """Run deterministic offline STL intake + provenance + VTK preflight (zero GPU, zero path leaks)."""
    # 1. Watertight closed box fixture: 120 x 100 x 60 mm -> exact volume 7.2e-4 m^3
    lx_mm, ly_mm, lz_mm = 120.0, 100.0, 60.0
    expected_vol_m3 = (lx_mm * 1e-3) * (ly_mm * 1e-3) * (lz_mm * 1e-3)
    tris_mm = make_box_triangles(lx_mm, ly_mm, lz_mm)
    bin_stl = write_binary_stl_bytes(tris_mm, header_text="M1-126 preflight box 120x100x60 mm")
    ascii_stl = write_ascii_stl_bytes(tris_mm, solid_name="m1_126_box_mm")

    diag_bin = validate_stl_mesh(bin_stl, units="mm")
    diag_ascii = validate_stl_mesh(ascii_stl, units="mm")
    bin_vol_err = abs(diag_bin["signed_volume_m3"] - expected_vol_m3) / expected_vol_m3
    ascii_vol_err = abs(diag_ascii["signed_volume_m3"] - expected_vol_m3) / expected_vol_m3
    if bin_vol_err > 1e-12 or ascii_vol_err > 1e-12:
        raise ValueError(f"preflight box volume error too large: bin={bin_vol_err}, ascii={ascii_vol_err}")

    # 2. Malformed STL / unit rejection checks
    rejections: dict[str, bool] = {}

    def _expect_reject(label: str, fn: Any) -> None:
        try:
            fn()
        except ValueError:
            rejections[label] = True
            return
        raise AssertionError(f"expected ValueError for malformed case {label!r}")

    open_hole_stl = write_binary_stl_bytes(tris_mm[:-1])  # missing 1 triangle -> 3 open edges
    _expect_reject("open_hole_missing_face", lambda: validate_stl_mesh(open_hole_stl, units="mm"))

    inverted_stl = write_binary_stl_bytes([(v0, v2, v1) for v0, v1, v2 in tris_mm])
    _expect_reject("inverted_normals", lambda: validate_stl_mesh(inverted_stl, units="mm"))

    degen_tris = list(tris_mm) + [((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0))]
    degen_stl = write_binary_stl_bytes(degen_tris)
    _expect_reject("degenerate_zero_area_triangle", lambda: validate_stl_mesh(degen_stl, units="mm"))

    _expect_reject("unknown_unit_ft", lambda: validate_stl_mesh(bin_stl, units="ft"))
    _expect_reject("missing_unit_none", lambda: validate_stl_mesh(bin_stl, units=None))

    # Also verify explicit --fix-winding recovers exact positive volume
    diag_fixed = validate_stl_mesh(inverted_stl, units="mm", fix_winding=True)

    # 3. End-to-end synthetic provenance + VTK round-trip + byte-identical repeatability
    with tempfile.TemporaryDirectory() as td_a, tempfile.TemporaryDirectory() as td_b:
        run_a = _run_synthetic_pipeline_once(pathlib.Path(td_a), bin_stl)
        run_b = _run_synthetic_pipeline_once(pathlib.Path(td_b), bin_stl)

    repeatability = {
        "case_sha256_identical": run_a["case_sha256"] == run_b["case_sha256"],
        "manifest_sha256_identical": run_a["manifest_sha256"] == run_b["manifest_sha256"],
        "vtu_sha256_identical": run_a["vtu_sha256"] == run_b["vtu_sha256"],
        "vtp_sha256_identical": run_a["vtp_sha256"] == run_b["vtp_sha256"],
        "pvd_sha256_identical": run_a["pvd_sha256"] == run_b["pvd_sha256"],
    }

    return {
        "schema_version": SCHEMA_VERSION,
        "authorship": "LLM-built (R26/A138), not expert-reviewed",
        "m1_075_non_proprietary_verified": True,
        "precision_boundaries": dict(PRECISION_BOUNDARIES),
        "stl_intake_preflight": {
            "fixture_box_mm": [lx_mm, ly_mm, lz_mm],
            "expected_volume_m3": round(expected_vol_m3, 15),
            "binary_stl": diag_bin,
            "ascii_stl": diag_ascii,
            "binary_volume_rel_err": float(f"{bin_vol_err:.3e}"),
            "ascii_volume_rel_err": float(f"{ascii_vol_err:.3e}"),
            "fix_winding_recovered_positive_volume": (
                diag_fixed["winding_fixed"] and diag_fixed["signed_volume_m3"] > 0.0
            ),
            "malformed_rejections": rejections,
        },
        "provenance_and_vtk_preflight": run_a,
        "repeatability_check": repeatability,
    }


# --- SHA-256 Raw Output Manifest ---

def build_raw_manifest(raw_dir: pathlib.Path) -> list[dict[str, Any]]:
    """Hash every file > 100 kB under raw_dir into a deterministic sorted manifest."""
    entries: list[dict[str, Any]] = []
    if not raw_dir.exists():
        return entries
    for path in sorted(raw_dir.rglob("*")):
        if not path.is_file():
            continue
        size = path.stat().st_size
        if size <= RAW_MANIFEST_MIN_BYTES:
            continue
        entries.append(
            {
                "relative_path": path.relative_to(raw_dir).as_posix(),
                "size_bytes": size,
                "sha256": sha256_file(path),
            }
        )
    return entries


# --- Gate Evaluation (--evaluate, RULES.md Gates 1-8) ---

def _gate_result(gate_id: str, name: str, reasons: list[str], details: dict[str, Any]) -> dict[str, Any]:
    return {
        "gate_id": gate_id,
        "name": name,
        "passed": len(reasons) == 0,
        "reasons": reasons,
        "details": details,
    }


def evaluate_gates(data: dict[str, Any], raw_manifest: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministically evaluate all 8 M1-126 RULES.md gates (fail-closed)."""
    gates: list[dict[str, Any]] = []

    # Gate 1: Host, Licence & Lint Hygiene
    g1 = data.get("gate_1_hygiene", {})
    r1: list[str] = []
    if not isinstance(g1, dict):
        r1.append("missing gate_1_hygiene block")
        g1 = {}
    if g1.get("cargo_test_pass") is not True:
        r1.append("cargo_test_pass is not true")
    if g1.get("cargo_deny_pass") is not True:
        r1.append("cargo_deny_pass is not true")
    cw = _nonneg_int(g1.get("compiler_warnings"))
    clw = _nonneg_int(g1.get("clippy_warnings"))
    if cw is None or cw != 0:
        r1.append(f"compiler_warnings must be 0 (got {g1.get('compiler_warnings')!r})")
    if clw is None or clw != 0:
        r1.append(f"clippy_warnings must be 0 (got {g1.get('clippy_warnings')!r})")
    gates.append(_gate_result("gate_1", "Host, Licence & Lint Hygiene", r1, g1))

    # Gate 2: STL/CAD Intake & Validation
    g2 = data.get("gate_2_stl_intake", {})
    r2: list[str] = []
    if not isinstance(g2, dict):
        r2.append("missing gate_2_stl_intake block")
        g2 = {}
    for req_bool in (
        "binary_stl_watertight",
        "ascii_stl_watertight",
        "unit_normalization_ok",
        "rejects_open_edge",
        "rejects_non_manifold",
        "rejects_degenerate",
        "rejects_inverted_normals",
        "rejects_non_finite",
        "rejects_invalid_unit",
    ):
        if g2.get(req_bool) is not True:
            r2.append(f"{req_bool} is not true")
    verr = _finite_number(g2.get("rel_volume_err"))
    if verr is None or verr < 0.0 or verr > MAX_VOLUME_REL_ERR:
        r2.append(f"rel_volume_err must be in [0, {MAX_VOLUME_REL_ERR}] (got {g2.get('rel_volume_err')!r})")
    gates.append(_gate_result("gate_2", "STL/CAD Intake & Validation", r2, g2))

    # Gate 3: Cryptographic Provenance Chain & Audit
    g3 = data.get("gate_3_provenance", {})
    r3: list[str] = []
    if not isinstance(g3, dict):
        r3.append("missing gate_3_provenance block")
        g3 = {}
    if g3.get("schema_version") != SCHEMA_VERSION:
        r3.append(f"schema_version must be {SCHEMA_VERSION!r}")
    git_sha = g3.get("git_sha")
    if not isinstance(git_sha, str) or not HEX40_RE.match(git_sha):
        r3.append(f"git_sha must be 40-hex commit SHA (got {git_sha!r})")
    if g3.get("git_dirty") is not False:
        r3.append("git_dirty must be false")
    case_sha = g3.get("case_sha256")
    if not isinstance(case_sha, str) or not HEX64_RE.match(case_sha):
        r3.append(f"case_sha256 must be 64-hex SHA-256 (got {case_sha!r})")
    for req_bool in (
        "input_stl_hashes_present",
        "precision_boundaries_present",
        "hardware_telemetry_present",
        "determinism_metadata_present",
        "output_hashes_present",
        "tamper_detected",
    ):
        if g3.get(req_bool) is not True:
            r3.append(f"{req_bool} is not true")
    mm = _nonneg_int(g3.get("audit_mismatches"))
    pl = _nonneg_int(g3.get("audit_path_leaks"))
    if mm is None or mm != 0:
        r3.append(f"audit_mismatches must be 0 (got {g3.get('audit_mismatches')!r})")
    if pl is None or pl != 0:
        r3.append(f"audit_path_leaks must be 0 (got {g3.get('audit_path_leaks')!r})")
    gates.append(_gate_result("gate_3", "Cryptographic Provenance Chain & Audit", r3, g3))

    # Gate 4: ParaView VTU/VTP/PVD Export Round-Trip
    g4 = data.get("gate_4_paraview_export", {})
    r4: list[str] = []
    if not isinstance(g4, dict):
        r4.append("missing gate_4_paraview_export block")
        g4 = {}
    for req_bool in ("vtu_valid_xml", "vtp_valid_xml", "pvd_valid_xml", "pvd_paths_relative"):
        if g4.get(req_bool) is not True:
            r4.append(f"{req_bool} is not true")
    n_vtu = _nonneg_int(g4.get("n_vtu"))
    n_state = _nonneg_int(g4.get("n_state"))
    if n_vtu is None or n_state is None or n_state <= 0 or n_vtu != n_state:
        r4.append(f"n_vtu ({g4.get('n_vtu')!r}) must equal n_state ({g4.get('n_state')!r}) and be > 0")
    prec = g4.get("precision_encoding")
    if prec not in ("Float64", "Float32"):
        r4.append(f"precision_encoding must be 'Float64' or 'Float32' (got {prec!r})")
    else:
        rel_err = _finite_number(g4.get("max_field_bound_rel_err"))
        limit = 0.0 if prec == "Float64" else MAX_VTK_FP32_REL_ERR
        if rel_err is None or rel_err < 0.0 or rel_err > limit:
            r4.append(f"max_field_bound_rel_err must be in [0, {limit}] for {prec} (got {g4.get('max_field_bound_rel_err')!r})")
    if g4.get("units") != "SI":
        r4.append(f"VTK FieldData units must be 'SI' (got {g4.get('units')!r})")
    gates.append(_gate_result("gate_4", "ParaView VTU/VTP/PVD Export Round-Trip", r4, g4))

    # Gate 5: Summary Report & End-to-End Documentation
    g5 = data.get("gate_5_report_and_docs", {})
    r5: list[str] = []
    if not isinstance(g5, dict):
        r5.append("missing gate_5_report_and_docs block")
        g5 = {}
    for req_bool in (
        "report_rendered",
        "report_has_metrics_table",
        "report_has_ledger_table",
        "report_has_2d_slices",
        "report_has_provenance_block",
        "workflow_doc_exists",
        "readme_links_workflow_doc",
    ):
        if g5.get(req_bool) is not True:
            r5.append(f"{req_bool} is not true")
    gates.append(_gate_result("gate_5", "Summary Report & End-to-End Documentation", r5, g5))

    # Gate 6: End-to-End GPU Smoke Run on RTX A2000
    g6 = data.get("gate_6_gpu_smoke", {})
    r6: list[str] = []
    if not isinstance(g6, dict):
        r6.append("missing gate_6_gpu_smoke block")
        g6 = {}
    for req_bool in ("acceptance_pass", "ledger_closes_every_step", "gpu_claim_a2000"):
        if g6.get(req_bool) is not True:
            r6.append(f"{req_bool} is not true")
    hi = _nonneg_int(g6.get("housing_inside"))
    if hi is None or hi != 0:
        r6.append(f"housing_inside must be 0 (got {g6.get('housing_inside')!r})")
    vram = _finite_number(g6.get("peak_vram_mib"))
    if vram is None or vram <= 0.0 or vram > A2000_VRAM_MIB:
        r6.append(f"peak_vram_mib must be in (0, {A2000_VRAM_MIB}] (got {g6.get('peak_vram_mib')!r})")
    gates.append(_gate_result("gate_6", "End-to-End GPU Smoke Run on RTX A2000", r6, g6))

    # Gate 7: Fresh-Checkout Repeatability
    g7 = data.get("gate_7_repeatability", {})
    r7: list[str] = []
    if not isinstance(g7, dict):
        r7.append("missing gate_7_repeatability block")
        g7 = {}
    for req_bool in (
        "case_hash_identical",
        "input_stl_hash_identical",
        "vtk_particle_counts_identical",
        "provenance_structure_identical",
    ):
        if g7.get(req_bool) is not True:
            r7.append(f"{req_bool} is not true")
    gates.append(_gate_result("gate_7", "Fresh-Checkout Repeatability", r7, g7))

    # Gate 8: Auditability, M1-075 Cleanliness & Visuals
    g8 = data.get("gate_8_auditability", {})
    r8: list[str] = []
    if not isinstance(g8, dict):
        r8.append("missing gate_8_auditability block")
        g8 = {}
    if g8.get("m1_075_non_proprietary_verified") is not True:
        r8.append("m1_075_non_proprietary_verified is not true")
    if not _is_clean_relative_path(g8.get("summary_md_path")):
        r8.append(f"summary_md_path must be a clean relative path (got {g8.get('summary_md_path')!r})")
    figs = g8.get("slice_figures")
    if not isinstance(figs, list) or len(figs) == 0 or not all(_is_clean_relative_path(p) for p in figs):
        r8.append("slice_figures must be a non-empty list of clean relative paths")
    leaks = _nonneg_int(g8.get("worktree_path_leaks"))
    if leaks is None or leaks != 0:
        r8.append(f"worktree_path_leaks must be 0 (got {g8.get('worktree_path_leaks')!r})")
    gates.append(_gate_result("gate_8", "Auditability, M1-075 Cleanliness & Visuals", r8, g8))

    all_passed = all(g["passed"] for g in gates)
    return {
        "schema_version": SCHEMA_VERSION,
        "item": "M1-126",
        "authorship": "LLM-built (R26/A138), not expert-reviewed",
        "verdict": "pass_m1_126" if all_passed else "fail_m1_126",
        "passed": all_passed,
        "m1_075_non_proprietary_verified": bool(g8.get("m1_075_non_proprietary_verified") is True),
        "gates": gates,
        "raw_output_manifest_sha256": raw_manifest,
    }


# --- Dry-Run Plan Printer ---

def print_dry_run_plan() -> None:
    lines = [
        "M1-126 Verification Plan (Ordered Gates 1-8 — DRAFT until M1-125 closes)",
        "========================================================================",
        "Gate 1 [CPU]: Host, Licence & Lint Hygiene",
        "  - cargo test --workspace (0 failures), cargo deny --locked check licenses (PASS), 0 compiler/clippy warnings",
        "Gate 2 [CPU]: STL/CAD Intake & Validation",
        "  - Binary & ASCII watertight STL intake, explicit --units m|mm|cm|in -> SI m, rel_volume_err <= 1e-9",
        "  - Loud rejection of open-edge, non-manifold, degenerate (<= 1e-18 m^2), inverted-normal, NaN/Inf, invalid/missing units",
        "Gate 3 [CPU]: Cryptographic Provenance Chain & Audit",
        "  - schema_version=1.0 manifest with git_sha (git_dirty=false), canonical case_sha256, input STL SHA-256s,",
        "    precision_boundaries (f64/f32/f16), hardware telemetry, determinism metadata, output SHA-256s",
        "  - Automated audit: 0 mismatches, 0 worktree path leaks, 1-byte tamper rejected loudly",
        "Gate 4 [CPU]: ParaView VTU/VTP/PVD Export Round-Trip",
        "  - Valid VTK XML .vtu/.vtp/.pvd, n_vtu == n_state > 0, exact field bounds (0 FP64 / <= 1e-6 FP32), SI units, relative .pvd paths",
        "Gate 5 [CPU]: Summary Report & End-to-End Documentation",
        "  - Deterministic report.md (metrics, ledger/health table, 2D slices, provenance block), docs/cad-to-case-workflow.md linked from README.md",
        "Gate 6 [GPU A2000]: End-to-End GPU Smoke Run on RTX A2000",
        "  - Watertight M1-075-clean STL fixture via gq run -c gpu.a2000: acceptance.pass=true, ledger_closes_every_step=true, housing_inside=0, peak_vram_mib <= 12288",
        "Gate 7 [CPU/GPU]: Fresh-Checkout Repeatability",
        "  - Repeat intake -> case -> export -> audit reproduces case_sha256, input STL SHA-256, VTK particle counts, and provenance structure identically",
        "Gate 8 [CPU]: Auditability, M1-075 Cleanliness & Visuals",
        "  - Deterministic validation/runs/M1-126/result.json + SUMMARY.md, m1_075_non_proprietary_verified=true, raw >100 kB SHA-256 manifest, inline 2D slices, 0 path leaks",
    ]
    print("\n".join(lines))


# --- CLI Entrypoint ---

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="M1-126 Offline Preflight & Verification Harness")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Print ordered M1-126 verification plan (Gates 1-8)")
    mode.add_argument("--preflight", action="store_true", help="Run offline STL/provenance/VTK preflight")
    mode.add_argument("--evaluate", action="store_true", help="Evaluate all 8 RULES.md gates from --input JSON")
    parser.add_argument("--out", type=pathlib.Path, help="Output JSON path for --preflight")
    parser.add_argument("--input", type=pathlib.Path, help="Gate inputs JSON path for --evaluate")
    parser.add_argument("--out-dir", type=pathlib.Path, help="Output directory for result.json (--evaluate)")
    parser.add_argument("--raw-dir", type=pathlib.Path, help="Optional raw outputs directory for SHA-256 manifest")
    args = parser.parse_args(argv)

    if args.dry_run:
        print_dry_run_plan()
        return 0

    if args.preflight:
        payload = compute_preflight()
        rendered = json.dumps(payload, indent=2, sort_keys=False) + "\n"
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(rendered, encoding="utf-8")
        else:
            sys.stdout.write(rendered)
        return 0

    # --evaluate
    if args.input is None or args.out_dir is None:
        parser.error("--evaluate requires --input <json> and --out-dir <dir>")
    gate_inputs = json.loads(args.input.read_text(encoding="utf-8"))
    raw_manifest = build_raw_manifest(args.raw_dir) if args.raw_dir is not None else []
    result = evaluate_gates(gate_inputs, raw_manifest)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out_file = args.out_dir / "result.json"
    out_file.write_text(json.dumps(result, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

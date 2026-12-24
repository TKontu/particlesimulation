#!/usr/bin/env python3
"""M1-123 Verification Harness (R26/A134).

Authorship: LLM-built (R26/A134), not expert-reviewed.

Modes:
  --dry-run
      Print the complete ordered M1-123 verification plan (Gates 1-8) and exit 0.
  --check-ptx-spill <path> [--run-ptxas] [--out <json>]
      Parse `ptxas -v --gpu-name=sm_86` log output (or run `ptxas -v --gpu-name=sm_86`
      across every `.ptx` file under `<path>` when `--run-ptxas` is set), report
      per-kernel registers/stack/spill, and exit non-zero if any kernel has > 0 B
      stack frame, spill stores, or spill loads.
  --evaluate --input <json> --out-dir <dir> [--raw-dir <dir>]
      Deterministically evaluate all RULES.md Gates 1-8, emit `result.json` with
      SHA-256 manifest of raw outputs > 100 kB, and exit 0 on `pass_m1_123` or 1 on
      `fail_m1_123`.
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import math
import os
import pathlib
import re
import shutil
import subprocess
import sys
from typing import Any

# Pre-committed thresholds from validation/runs/M1-123/RULES.md
MAX_MIXED_2MM_GPU_H_PER_S = 0.2500
MAX_REPEAT_NOISE_PCT = 2.0
MAX_TORQUE_DRIFT_PCT = 0.10
MAX_MIXED_2MM_VRAM_MIB = 1200.0
MIN_SMALL_SET_PASSING_CHECKS = 39
MAX_M1_036_GUARD_IMPULSE_RATIO = 0.05
MAX_M1_036_POWER_DRIFT_PCT = 2.0
M1_122_OP11_2MM_POWER_W = 52.22
M1_122_OP11_15MM_POWER_W = 68.89
RAW_MANIFEST_MIN_BYTES = 100 * 1024  # 100 kB policy threshold

_RE_ENTRY = re.compile(r"Compiling entry function '([^']+)' for '([^']+)'")
_RE_STACK = re.compile(
    r"(\d+)\s+bytes\s+stack\s+frame,\s+(\d+)\s+bytes\s+spill\s+stores,\s+(\d+)\s+bytes\s+spill\s+loads"
)
_RE_REGS = re.compile(r"Used\s+(\d+)\s+registers")
_RE_CMEM = re.compile(r"(\d+)\s+bytes\s+cmem\[0\]")
_RE_PTX_MARKER = re.compile(r"^###\s*PTX_FILE:\s*(\S+)")


@dataclasses.dataclass(frozen=True)
class KernelPtxStats:
    ptx_file: str
    kernel: str
    arch: str
    registers: int
    stack_frame_bytes: int
    spill_stores_bytes: int
    spill_loads_bytes: int
    cmem0_bytes: int = 0

    @property
    def has_spill_or_stack(self) -> bool:
        return (
            self.stack_frame_bytes > 0
            or self.spill_stores_bytes > 0
            or self.spill_loads_bytes > 0
        )

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


def parse_ptxas_output(text: str, default_ptx_file: str = "unknown.ptx") -> list[KernelPtxStats]:
    """Parse `ptxas -v` verbose stderr/stdout into structured per-kernel stats."""
    entries: list[KernelPtxStats] = []
    cur_ptx = default_ptx_file
    cur_kernel: str | None = None
    cur_arch: str = "sm_86"
    stack_b = 0
    spill_st = 0
    spill_ld = 0
    regs: int | None = None
    cmem0 = 0

    def flush() -> None:
        nonlocal cur_kernel, stack_b, spill_st, spill_ld, regs, cmem0
        if cur_kernel is not None:
            if regs is None:
                raise ValueError(
                    f"Malformed ptxas output: kernel '{cur_kernel}' in '{cur_ptx}' missing register count"
                )
            entries.append(
                KernelPtxStats(
                    ptx_file=cur_ptx,
                    kernel=cur_kernel,
                    arch=cur_arch,
                    registers=regs,
                    stack_frame_bytes=stack_b,
                    spill_stores_bytes=spill_st,
                    spill_loads_bytes=spill_ld,
                    cmem0_bytes=cmem0,
                )
            )
        cur_kernel = None
        stack_b = 0
        spill_st = 0
        spill_ld = 0
        regs = None
        cmem0 = 0

    for raw_line in text.splitlines():
        line = raw_line.strip()
        pm = _RE_PTX_MARKER.match(line)
        if pm:
            flush()
            cur_ptx = pm.group(1)
            continue
        em = _RE_ENTRY.search(line)
        if em:
            flush()
            cur_kernel = em.group(1)
            cur_arch = em.group(2)
            continue
        if cur_kernel is None:
            continue
        sm = _RE_STACK.search(line)
        if sm:
            stack_b = int(sm.group(1))
            spill_st = int(sm.group(2))
            spill_ld = int(sm.group(3))
        rm = _RE_REGS.search(line)
        if rm:
            regs = int(rm.group(1))
        cm = _RE_CMEM.search(line)
        if cm:
            cmem0 = int(cm.group(1))

    flush()
    return entries


def run_ptxas_on_dir(ptx_dir: pathlib.Path, gpu_name: str = "sm_86") -> list[KernelPtxStats]:
    """Run `ptxas -v --gpu-name=<gpu_name>` on all `.ptx` files under `ptx_dir`."""
    ptxas = shutil.which("ptxas") or "/usr/local/cuda/bin/ptxas"
    if not pathlib.Path(ptxas).is_file():
        raise FileNotFoundError(f"ptxas binary not found (tried PATH and {ptxas})")
    ptx_files = sorted(ptx_dir.rglob("*.ptx"))
    if not ptx_files:
        raise FileNotFoundError(f"No .ptx files found under {ptx_dir}")

    all_stats: list[KernelPtxStats] = []
    for ptx in ptx_files:
        proc = subprocess.run(
            [ptxas, "-v", f"--gpu-name={gpu_name}", str(ptx), "-o", os.devnull],
            capture_output=True,
            text=True,
            check=False,
        )
        combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
        if proc.returncode != 0:
            raise RuntimeError(
                f"ptxas failed on {ptx.name} (rc={proc.returncode}): {combined.strip()[-400:]}"
            )
        parsed = parse_ptxas_output(combined, default_ptx_file=ptx.name)
        if not parsed:
            raise RuntimeError(f"ptxas produced 0 kernel entries for {ptx.name}")
        all_stats.extend(parsed)
    return all_stats


def check_ptx_spill(
    target: pathlib.Path,
    run_ptxas: bool = False,
    gpu_name: str = "sm_86",
) -> dict[str, Any]:
    """Evaluate zero-spill and zero-stack-frame gate from logs or compiled `.ptx` files."""
    if run_ptxas:
        stats = run_ptxas_on_dir(target, gpu_name=gpu_name)
    else:
        if target.is_file():
            stats = parse_ptxas_output(target.read_text(encoding="utf-8"), default_ptx_file=target.name)
        elif target.is_dir():
            log_files = sorted(
                p for p in target.rglob("*") if p.is_file() and p.suffix in {".log", ".txt"}
            )
            if not log_files:
                raise FileNotFoundError(
                    f"No .log/.txt ptxas output files found in {target} (pass --run-ptxas for .ptx dirs)"
                )
            stats = []
            for lf in log_files:
                stats.extend(parse_ptxas_output(lf.read_text(encoding="utf-8"), default_ptx_file=lf.name))
        else:
            raise FileNotFoundError(f"Path does not exist: {target}")

    if not stats:
        raise RuntimeError(f"Parsed 0 kernel entries from {target}")

    offenders = [s.to_dict() for s in stats if s.has_spill_or_stack]
    max_regs = max(s.registers for s in stats)
    return {
        "gpu_name": gpu_name,
        "total_kernels": len(stats),
        "max_registers": max_regs,
        "offending_count": len(offenders),
        "passed": len(offenders) == 0,
        "offenders": offenders,
        "kernels": [s.to_dict() for s in stats],
    }


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def build_raw_sha256_manifest(
    raw_dir: pathlib.Path, min_bytes: int = RAW_MANIFEST_MIN_BYTES
) -> list[dict[str, Any]]:
    """Build deterministic SHA-256 manifest for all files > min_bytes under raw_dir."""
    if not raw_dir.is_dir():
        return []
    entries: list[dict[str, Any]] = []
    for p in sorted(raw_dir.rglob("*")):
        if not p.is_file():
            continue
        size = p.stat().st_size
        if size > min_bytes:
            entries.append(
                {
                    "relative_path": p.relative_to(raw_dir).as_posix(),
                    "size_bytes": size,
                    "sha256": sha256_file(p),
                }
            )
    return entries


def _finite_number(val: Any) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    f = float(val)
    return f if math.isfinite(f) else None


def evaluate_gates(
    payload: dict[str, Any],
    raw_manifest: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Deterministically evaluate all 8 RULES.md gates."""
    gates: dict[str, dict[str, Any]] = {}

    # Gate 1: Host, Licence & Lint Hygiene
    g1 = payload.get("gate1_host_lint") or {}
    g1_reasons: list[str] = []
    if g1.get("cargo_test_workspace_passed") is not True:
        g1_reasons.append("cargo_test_workspace_passed != true")
    clippy_w = g1.get("clippy_warnings")
    if not isinstance(clippy_w, int) or isinstance(clippy_w, bool) or clippy_w != 0:
        g1_reasons.append(f"clippy_warnings={clippy_w!r} (required 0)")
    if g1.get("cargo_deny_licenses_passed") is not True:
        g1_reasons.append("cargo_deny_licenses_passed != true")
    if g1.get("flag_audit_check_passed") is not True:
        g1_reasons.append("flag_audit_check_passed != true")
    gates["gate1_host_lint"] = {"passed": not g1_reasons, "reasons": g1_reasons, "observed": g1}

    # Gate 2: CUDA sm_86 Register & Spill
    g2 = payload.get("gate2_ptx_spill") or {}
    g2_reasons: list[str] = []
    total_k = g2.get("total_kernels")
    offenders = g2.get("offending_count")
    if not isinstance(total_k, int) or total_k <= 0:
        g2_reasons.append(f"total_kernels={total_k!r} (required > 0)")
    if not isinstance(offenders, int) or isinstance(offenders, bool) or offenders != 0:
        g2_reasons.append(f"offending_count={offenders!r} (required 0 B stack/spill)")
    gates["gate2_ptx_spill"] = {"passed": not g2_reasons, "reasons": g2_reasons, "observed": g2}

    # Gate 3: Full GPU Test Suite
    g3 = payload.get("gate3_gpu_tests") or {}
    g3_reasons: list[str] = []
    if g3.get("cargo_test_gpu_passed") is not True:
        g3_reasons.append("cargo_test_gpu_passed != true")
    skipped = g3.get("skipped_regressions")
    if not isinstance(skipped, int) or isinstance(skipped, bool) or skipped != 0:
        g3_reasons.append(f"skipped_regressions={skipped!r} (required 0)")
    gates["gate3_gpu_tests"] = {"passed": not g3_reasons, "reasons": g3_reasons, "observed": g3}

    # Gate 4: Warm-Card Speed on mixed_2mm
    g4 = payload.get("gate4_mixed_2mm") or {}
    g4_reasons: list[str] = []
    gpuh = _finite_number(g4.get("gpu_h_per_s"))
    noise = _finite_number(g4.get("repeat_noise_pct"))
    dtorque = _finite_number(g4.get("delta_torque_pct"))
    vram = _finite_number(g4.get("peak_vram_mib"))
    if gpuh is None or gpuh > MAX_MIXED_2MM_GPU_H_PER_S:
        g4_reasons.append(f"gpu_h_per_s={gpuh!r} > {MAX_MIXED_2MM_GPU_H_PER_S}")
    if noise is None or noise > MAX_REPEAT_NOISE_PCT:
        g4_reasons.append(f"repeat_noise_pct={noise!r} > {MAX_REPEAT_NOISE_PCT}")
    if dtorque is None or abs(dtorque) > MAX_TORQUE_DRIFT_PCT:
        g4_reasons.append(f"|delta_torque_pct|={dtorque!r} > {MAX_TORQUE_DRIFT_PCT}")
    if vram is None or vram > MAX_MIXED_2MM_VRAM_MIB:
        g4_reasons.append(f"peak_vram_mib={vram!r} > {MAX_MIXED_2MM_VRAM_MIB}")
    if g4.get("ledger_closes") is not True:
        g4_reasons.append("ledger_closes != true")
    if g4.get("zero_with_overrides") is not True:
        g4_reasons.append("zero_with_overrides != true (default stack required)")
    gates["gate4_mixed_2mm"] = {"passed": not g4_reasons, "reasons": g4_reasons, "observed": g4}

    # Gate 5: Small-Case Set run.py full
    g5 = payload.get("gate5_small_set_full") or {}
    g5_reasons: list[str] = []
    passing = g5.get("passing_checks")
    fails_new = g5.get("fails_new")
    early_stops = g5.get("new_early_stops")
    if not isinstance(passing, int) or isinstance(passing, bool) or passing < MIN_SMALL_SET_PASSING_CHECKS:
        g5_reasons.append(f"passing_checks={passing!r} < {MIN_SMALL_SET_PASSING_CHECKS}")
    if not isinstance(fails_new, int) or isinstance(fails_new, bool) or fails_new != 0:
        g5_reasons.append(f"fails_new={fails_new!r} (required 0)")
    if not isinstance(early_stops, int) or isinstance(early_stops, bool) or early_stops != 0:
        g5_reasons.append(f"new_early_stops={early_stops!r} (required 0)")
    if g5.get("ring_2mm") != "3/3":
        g5_reasons.append(f"ring_2mm={g5.get('ring_2mm')!r} (required '3/3')")
    if g5.get("tank_h40") != "3/3":
        g5_reasons.append(f"tank_h40={g5.get('tank_h40')!r} (required '3/3')")
    if g5.get("rest_edges_4mm_passed") is not True:
        g5_reasons.append("rest_edges_4mm_passed != true")
    gates["gate5_small_set_full"] = {"passed": not g5_reasons, "reasons": g5_reasons, "observed": g5}

    # Gate 6: M1-036 FZG C-PT Parity
    g6 = payload.get("gate6_m1_036_parity") or {}
    g6_reasons: list[str] = []
    for case_key, ref_w in (
        ("op11_2mm", M1_122_OP11_2MM_POWER_W),
        ("op11_15mm", M1_122_OP11_15MM_POWER_W),
    ):
        rec = g6.get(case_key) or {}
        if rec.get("health_pass") is not True:
            g6_reasons.append(f"{case_key}.health_pass != true")
        if rec.get("deep_inside") != 0:
            g6_reasons.append(f"{case_key}.deep_inside={rec.get('deep_inside')!r} (required 0)")
        gir = _finite_number(rec.get("guard_impulse_ratio"))
        if gir is None or gir > MAX_M1_036_GUARD_IMPULSE_RATIO:
            g6_reasons.append(
                f"{case_key}.guard_impulse_ratio={gir!r} > {MAX_M1_036_GUARD_IMPULSE_RATIO}"
            )
        p_tot = _finite_number(rec.get("p_total_w"))
        if p_tot is None:
            g6_reasons.append(f"{case_key}.p_total_w missing/non-finite")
        else:
            drift_pct = 100.0 * abs(p_tot - ref_w) / ref_w
            if drift_pct > MAX_M1_036_POWER_DRIFT_PCT:
                g6_reasons.append(
                    f"{case_key}.p_total_w={p_tot:.2f} W drifts {drift_pct:.2f}% from {ref_w:.2f} W (> {MAX_M1_036_POWER_DRIFT_PCT}%)"
                )
    gates["gate6_m1_036_parity"] = {"passed": not g6_reasons, "reasons": g6_reasons, "observed": g6}

    # Gate 7: M1-035 Splash-Collector Parity
    g7 = payload.get("gate7_m1_035_parity") or {}
    g7_reasons: list[str] = []
    if g7.get("baseline_locked") is not True:
        g7_reasons.append("baseline_locked != true (must lock from R26/A133 M1-035 summary.json)")
    if g7.get("parity_passed") is not True:
        g7_reasons.append("parity_passed != true")
    if g7.get("ledger_closes") is not True:
        g7_reasons.append("ledger_closes != true")
    if g7.get("deep_inside") != 0:
        g7_reasons.append(f"deep_inside={g7.get('deep_inside')!r} (required 0)")
    gates["gate7_m1_035_parity"] = {"passed": not g7_reasons, "reasons": g7_reasons, "observed": g7}

    # Gate 8: Auditability & Visuals
    g8 = payload.get("gate8_audit_visuals") or {}
    manifest = raw_manifest if raw_manifest is not None else g8.get("raw_sha256_manifest")
    g8_reasons: list[str] = []
    if not isinstance(manifest, list) or len(manifest) == 0:
        g8_reasons.append("raw_sha256_manifest missing or empty (required for raw outputs > 100 kB)")
    else:
        for idx, item in enumerate(manifest):
            sha = item.get("sha256") if isinstance(item, dict) else None
            if not (isinstance(sha, str) and len(sha) == 64 and all(c in "0123456789abcdef" for c in sha)):
                g8_reasons.append(f"raw_sha256_manifest[{idx}] invalid sha256")
    slices = g8.get("inline_2d_slices")
    if not isinstance(slices, list) or len(slices) == 0:
        g8_reasons.append("inline_2d_slices missing or empty")
    if g8.get("decision_0038_recorded") is not True:
        g8_reasons.append("decision_0038_recorded != true")
    gates["gate8_audit_visuals"] = {
        "passed": not g8_reasons,
        "reasons": g8_reasons,
        "manifest_count": len(manifest) if isinstance(manifest, list) else 0,
    }

    failing_gates = [gid for gid, g in gates.items() if not g["passed"]]
    verdict = "pass_m1_123" if not failing_gates else "fail_m1_123"

    return {
        "schema_version": "1.0",
        "authorship": "LLM-built (R26/A134), not expert-reviewed",
        "code_revision": payload.get("code_revision", "unknown"),
        "verdict": verdict,
        "failing_gates": failing_gates,
        "gates": gates,
        "raw_sha256_manifest": manifest if isinstance(manifest, list) else [],
    }


def format_dry_run_plan() -> str:
    return "\n".join(
        [
            "=== M1-123 Ordered Verification Plan (DRY-RUN, zero GPU executed) ===",
            "1. [Gate 1 - CPU] Host, Licence & Lint Hygiene (gq run -c cpu:4):",
            "   - cargo test --workspace",
            "   - cargo clippy --workspace --all-targets -- -D warnings",
            "   - cargo deny --locked check licenses",
            "   - python3 -I validation/runs/M1-123/audit_flags.py --check",
            "2. [Gate 2 - CPU] CUDA sm_86 Register & Spill Gate (gq run -c cpu:4):",
            "   - ptxas -v --gpu-name=sm_86 on all active compiled .ptx kernels (0 B stack, 0 B spill stores/loads)",
            "3. [Gate 3 - GPU] Full GPU Test Suite (gq run -c gpu.a2000):",
            "   - cargo test --workspace --features gpu (0 failures, 0 skipped regressions)",
            "4. [Gate 4 - GPU] Warm-Card Speed Gate on mixed_2mm (gq run -c gpu.a2000):",
            "   - Default stack (zero --with overrides): <= 0.2500 GPU-h/s, noise <= 2.0%, |dTorque| <= 0.10%, VRAM <= 1200 MiB, ledger closes",
            "5. [Gate 5 - GPU] Official Small-Case Set run.py full (gq run -c gpu.a2000):",
            "   - Default stack: >= 39 passing checks, 0 fails_new, 0 new early stops, ring_2mm 3/3, tank_h40 3/3, rest_edges_4mm PASS",
            "6. [Gate 6 - GPU] M1-036 FZG C-PT Parity (gq run -c gpu.a2000):",
            "   - Default stack op11_2mm (52.22 W +/- 2.0%) & op11_15mm (68.89 W +/- 2.0%), 9/9 M1-036 health gates",
            "7. [Gate 7 - GPU] M1-035 Splash-Collector Parity (gq run -c gpu.a2000):",
            "   - base_2mm paired parity against frozen R26/A133 M1-035 baseline slot",
            "8. [Gate 8 - CPU] Auditability, 2D Particle Slices & SHA-256 Manifest:",
            "   - scripts/render_2d_slices.py -> inline 2D slices",
            "   - verify_m1_123.py --evaluate -> deterministic result.json + SHA-256 manifest (> 100 kB raw outputs)",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="M1-123 pre-committed verification harness.")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Print full ordered M1-123 verification plan and exit 0")
    mode.add_argument("--check-ptx-spill", type=pathlib.Path, help="Check ptxas -v sm_86 output file/dir or .ptx dir")
    mode.add_argument("--evaluate", action="store_true", help="Evaluate all RULES.md gates from --input JSON")

    ap.add_argument("--run-ptxas", action="store_true", help="Invoke ptxas -v on .ptx files under --check-ptx-spill")
    ap.add_argument("--gpu-name", default="sm_86", help="Target GPU architecture for ptxas (default: sm_86)")
    ap.add_argument("--input", type=pathlib.Path, help="Input JSON metrics file for --evaluate")
    ap.add_argument("--out-dir", type=pathlib.Path, help="Output directory for --evaluate result.json")
    ap.add_argument("--raw-dir", type=pathlib.Path, help="Optional raw outputs directory to hash (> 100 kB)")
    ap.add_argument("--out", type=pathlib.Path, help="Optional JSON output path for --check-ptx-spill")
    args = ap.parse_args(argv)

    if args.dry_run:
        print(format_dry_run_plan())
        return 0

    if args.check_ptx_spill is not None:
        report = check_ptx_spill(args.check_ptx_spill, run_ptxas=args.run_ptxas, gpu_name=args.gpu_name)
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        if report["passed"]:
            print(
                f"PASS: {report['total_kernels']} kernels checked for {report['gpu_name']}; "
                f"0 B stack frame, 0 B spill stores/loads (max {report['max_registers']} regs)."
            )
            return 0
        print(
            f"FAIL: {report['offending_count']}/{report['total_kernels']} kernels have stack frame or register spill:",
            file=sys.stderr,
        )
        for off in report["offenders"]:
            print(
                f"  - {off['ptx_file']}::{off['kernel']} "
                f"(regs={off['registers']}, stack={off['stack_frame_bytes']} B, "
                f"spill_stores={off['spill_stores_bytes']} B, spill_loads={off['spill_loads_bytes']} B)",
                file=sys.stderr,
            )
        return 1

    # --evaluate
    if args.input is None or args.out_dir is None:
        ap.error("--evaluate requires --input <json> and --out-dir <dir>")
    payload = json.loads(args.input.read_text(encoding="utf-8"))
    manifest = build_raw_sha256_manifest(args.raw_dir) if args.raw_dir is not None else None
    result = evaluate_gates(payload, raw_manifest=manifest)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out_path = args.out_dir / "result.json"
    out_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Verdict: {result['verdict']} (wrote {out_path})")
    if result["failing_gates"]:
        for gid in result["failing_gates"]:
            print(f"  FAIL {gid}: {'; '.join(result['gates'][gid]['reasons'])}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

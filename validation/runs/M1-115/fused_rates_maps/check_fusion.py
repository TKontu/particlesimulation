#!/usr/bin/env python3
"""Card check of fused fluid-rates and multi-body wall-map passes (M1-115, R26/A82). LLM-built, not expert-reviewed.

  check_fusion.py prepare OUT           no card: copy program, write A/B case files, state_shift.bin, verify ptxas & CLI parsing
  check_fusion.py gate OUT              no card: check ptxas target and GPU test log; 0 = ready for timed card lease
  check_fusion.py runs OUT [--dry-run]  in a whole-A2000 gq lease: mixed_2mm, fresh_2mm, splash_4mm (A-B-A-B) + rest_4mm, ring_2mm (A, B)
  check_fusion.py judge OUT             no card: write OUT/result.json and OUT/table.md

Exit: 0 kept, 1 rejected, 3 cannot be told; 2 wrong call, 4 wrong program/case/state, 7 no lease/wrong card; 70 fault."""
import copy, json, os, pathlib, re, shutil, signal, struct, subprocess, sys, traceback

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(ROOT / "validation" / p) for p in ("metrics/small_set", "runs/M1-115/order_test", "runs/M1-115/stage_marks", "runs/M1-118/full_set_options")]
import run
from run import need
import full_set
from compare_stage_check import gpu_tests
from reorder_state import checksum

OPTION, REACH, SHIFT, EVERY = "fused_rates_maps", "wall_map_reach_test", "shift_single_precision", 1000
GAIN = 1.10
MAX_STACK_BYTES, MAX_REGISTERS = 0, 64
PTXAS_KERNEL = "ps_wcsph_rates_f32_fast"
SPEED = ("mixed_2mm", "fresh_2mm", "splash_4mm")
PARITY = ("rest_4mm", "ring_2mm")
OWN_TESTS = (
    "gpu_fused_rates_maps_ring_morris_and_central",
    "gpu_fused_rates_maps_splash_shift_f32_and_f64",
    "gpu_fused_rates_maps_tank",
    "gpu_fused_rates_maps_tilted_bodies_all_modes",
)
OWN_PLACES = re.compile(rf"/case/wcsph/{OPTION}|/couette/params/{OPTION}")
CASE_HASH = "/case_fnv1a64"
KEPT, REJECTED, OPEN, FAULT = 0, 1, 3, 70
WORDS = {KEPT: "kept", REJECTED: "rejected", OPEN: "cannot be told", FAULT: "no word: fault"}


def load_set():
    return run.load_set()


def in_order(name):
    return ["--reorder-every", str(EVERY)] if name in SPEED else []


def legs(s, out):
    """Yield (group, case, folder, side, case_file, start_state, save_every_s)."""
    def leg(group, n, d, side, save):
        resume = s["cases"][n].get("resume")
        state = (out / "state_shift.bin") if resume else None
        return group, n, out / d, side, out / f"cases_{side}" / f"{n}.json", state, save

    for n in SPEED:
        for q in ("A1", "B1", "A2", "B2"):
            yield leg(f"speed/{n}", n, f"speed/{n}/{q}", q[0], 10)
    for n in PARITY:
        save = 10 if s["cases"][n]["block"] == "scene" else None
        for q in ("A", "B"):
            yield leg(f"parity/{n}/{q}", n, f"parity/{n}/{q}", q, save)


def for_side(s, name, text, side):
    case = json.loads(text)
    w = run.solver_options(case, s["cases"][name]["block"])
    need(OPTION not in w and REACH not in w and SHIFT not in w, 4,
         f"{name} already sets {OPTION}, {REACH}, or {SHIFT}")
    w[REACH] = True
    w[SHIFT] = True
    if side == "B":
        w[OPTION] = True
    return json.dumps(case, indent=1) + "\n"


def state_with_shift(old):
    """Add shift_single_precision: true to base_2mm_3s.bin header (both A and B resume from it)."""
    need(old[:8] == b"PSSTATE\0" and struct.unpack("<I", old[8:12])[0] == 2, 4, "the start state has another format")
    need(struct.unpack("<Q", old[-8:])[0] == checksum(old[:-8]), 4, "the start state is damaged")
    n = struct.unpack("<Q", old[12:20])[0]
    head, rest = old[20:20 + n], old[20 + n:-8]
    hash_ = json.loads(head)["case_fnv1a64"].encode()
    at = head.index(b'"case":') + 7
    case = head[at:at + len(head[at:].decode()[:json.JSONDecoder().raw_decode(head[at:].decode())[1]].encode())]
    need(f"{checksum(case):016x}".encode() == hash_, 4, "the hash in the start state is not that of its case")
    before = b'"shift_wall_tangent_exact_normal":true,'
    need(case.count(before) == 1 and SHIFT.encode() not in case, 4,
         "the start state does not have shift_wall_tangent_exact_normal without shift_single_precision")
    new = case.replace(before, b'"%s":true,' % SHIFT.encode() + before)
    need(head.count(hash_) == 1, 4, "the hash stands more than once in the header")
    head = (head[:at] + new + head[at + len(case):]).replace(hash_, f"{checksum(new):016x}".encode())
    out = old[:12] + struct.pack("<Q", len(head)) + head + rest
    return out + struct.pack("<Q", checksum(out))


def parse_ptxas(text, kernel=PTXAS_KERNEL):
    """Extract stack_bytes, spill_stores, spill_loads, registers for `kernel` from `ptxas -v` stderr."""
    m = re.search(
        rf"Compiling entry function '{re.escape(kernel)}' for '([^']+)'\s*"
        rf"ptxas info\s*:\s*Function properties for {re.escape(kernel)}\s*"
        rf"(\d+) bytes stack frame,\s*(\d+) bytes spill stores,\s*(\d+) bytes spill loads\s*"
        rf"ptxas info\s*:\s*Used (\d+) registers",
        text,
    )
    if not m:
        return None
    return {
        "kernel": kernel,
        "arch": m.group(1),
        "stack_bytes": int(m.group(2)),
        "spill_stores": int(m.group(3)),
        "spill_loads": int(m.group(4)),
        "registers": int(m.group(5)),
    }


def check_ptxas(out):
    """Return (code, why, info) for build/ptxas.json."""
    p = out / "build/ptxas.json"
    if not p.is_file():
        return OPEN, "ptxas report missing (build/ptxas.json)", None
    try:
        info = json.loads(p.read_text())
    except Exception as e:  # noqa: BLE001
        return FAULT, f"cannot read ptxas.json: {e}", None
    if not isinstance(info, dict) or "stack_bytes" not in info or "registers" not in info:
        return FAULT, f"malformed ptxas.json: {info}", info
    if info["stack_bytes"] > MAX_STACK_BYTES:
        return REJECTED, f"{info.get('kernel', PTXAS_KERNEL)} stack frame {info['stack_bytes']} B > {MAX_STACK_BYTES} B", info
    if info["registers"] > MAX_REGISTERS:
        return REJECTED, f"{info.get('kernel', PTXAS_KERNEL)} registers {info['registers']} > {MAX_REGISTERS}", info
    return KEPT, "", info


def without_card(cmd):
    return subprocess.run([str(a) for a in cmd], env={**os.environ, "CUDA_VISIBLE_DEVICES": ""}, capture_output=True, text=True, timeout=300)


def files_of(out):
    return (
        sorted(p for p in out.glob("*") if p.is_file() and p.name in ("program", "state_shift.bin"))
        + sorted(out.glob("cases_[AB]/*.json"))
    )


def prepare(out):
    s = load_set()
    need(not (out / "run.json").exists(), 2, f"{out} is prepared already")
    state = pathlib.Path(s["state"]["path"])
    run.check_state(s, state)
    tree = out / "build/head"
    shutil.copy(tree / "target/release/particlesimulation", out / "program")
    wanted = list(dict.fromkeys([n for _, n, *_ in legs(s, out)]))
    paths, revisions = run.write_cases(s, wanted, out / "cases_of_the_set"), set()
    for side in "AB":
        (out / f"cases_{side}").mkdir()
        mine = {}
        for n, p in paths.items():
            mine[n] = out / f"cases_{side}" / p.name
            mine[n].write_text(for_side(s, n, p.read_text(), side))
        revisions.add(run.identify(out / "program", mine, s))
    (out / "state_shift.bin").write_bytes(state_with_shift(state.read_bytes()))
    for _, n, d, side, case, start, save in legs(s, out):
        r = without_card(run.command(s, n, out / "program", case, d, start, save, in_order(n)))
        need(r.returncode != 0 and run.NO_CARD in r.stderr, 4,
             f"the program does not start {case} {start or ''}: {r.stderr.strip()[-400:]}")
    head = subprocess.run(["git", "-C", str(tree), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    need(revisions == {head}, 4, f"the program was built from {sorted(revisions)}, the head is {head}")
    meta = {
        "revision": head,
        "sha256": {p.relative_to(out).as_posix(): run.sha256(p) for p in files_of(out)},
        "both_sides": [f"wcsph.{REACH}", f"wcsph.{SHIFT}", f"--reorder-every {EVERY} ({', '.join(SPEED)})"],
        "option": f"wcsph.{OPTION}",
        "scheme_sha256": s["scheme"]["sha256"],
        "state_sha256": s["state"]["sha256"],
    }
    part = out / "run.json.part"
    part.write_text(json.dumps(meta, indent=1) + "\n")
    part.replace(out / "run.json")
    print(f"ready for the card: {head}")
    return 0


def tests(out):
    log, ended = out / "gpu_tests.log", out / "gpu_tests.exit"
    if not log.is_file() or not ended.is_file():
        return OPEN, "the GPU tests did not run", None
    text, code = log.read_text(errors="replace"), ended.read_text().strip()
    n = gpu_tests(log) | {"exit": code}
    failed = re.findall(r"(?m)^test (\S+) \.\.\. FAILED", text)
    own = [t for t in failed if t.rsplit("::", 1)[-1] in OWN_TESTS]
    absent = [t for t in OWN_TESTS if not re.search(rf"(?m)^test (\S+::)?{t} \.\.\. ok", text)]
    said = [re.search(rf"(?ms)^---- {re.escape(t)} stdout ----$(.*?)(?=^---- |^failures:|\Z)", text) for t in failed]
    if code == "124":
        return OPEN, "the GPU tests ran into their time limit", n
    if any(q and re.search(r"CUDA_ERROR|DriverError|NVML|cudaError|CUDA error|no CUDA-capable device", q[1]) for q in said):
        return FAULT, f"GPU tests ended with an error of the driver or the card: {', '.join(failed)}", n
    if (code == "0") != (n["failed"] == 0) or n["failed"] != len(failed) or (failed and code != "101"):
        return FAULT, f"the GPU tests ended with {code}, count {n['failed']} failures and name {len(failed)}", n
    if own:
        return REJECTED, f"GPU tests of the option failed: {', '.join(own)}", n
    if failed:
        return OPEN, f"other GPU tests failed, run them at the parent first: {', '.join(failed)}", n
    if absent:
        return OPEN, f"GPU tests of the option did not run: {', '.join(absent)}", n
    return KEPT, "", n


def gate(out):
    pcode, pwhy, pinfo = check_ptxas(out)
    if pcode != KEPT:
        print(f"ptxas gate failed: {pwhy}")
        return pcode
    code, why, n = tests(out)
    print(f"ptxas ok ({pinfo}); every GPU test passed: {n}" if code == KEPT else f"no run is started: {why}")
    return code


def had(rec, block):
    return rec[block]["params"] if block == "couette" else rec["case"]["wcsph"]


def case_without_option(case):
    q = copy.deepcopy(case)
    if isinstance(q, dict):
        w = q.get("wcsph")
        if isinstance(w, dict):
            w.pop(OPTION, None)
        for k in list(q):
            if k.endswith("_path") or k in ("output_dir", "out"):
                q.pop(k, None)
    return q


def params_without_option(params):
    q = copy.deepcopy(params)
    if isinstance(q, dict):
        q.pop(OPTION, None)
    return q


def fnv1a64(data):
    h = 0xCBF29CE484222325
    for b in data:
        h = (h ^ b) * 0x100000001B3 & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


def hash_follows(s, out, name, a_dir, b_dir):
    old, new = out / "cases_A" / f"{name}.json", out / "cases_B" / f"{name}.json"
    if not (old.is_file() and new.is_file()):
        return False
    if [json.loads((d / "record.json").read_text()).get("case_fnv1a64") for d in (a_dir, b_dir)] != [fnv1a64(p.read_bytes()) for p in (old, new)]:
        return False
    case = json.loads(new.read_text())
    return run.solver_options(case, s["cases"][name]["block"]).pop(OPTION, None) is True and json.dumps(case, indent=1) + "\n" == old.read_text()


def read(s, out, meta, leg):
    _, n, d, side, *_ = leg
    q = {"at": d.relative_to(out).as_posix(), "case": n, "side": side, "is": "missing", "why": "not run", "unfit": [], "leg": None}
    if not (d / "leg.json").exists():
        return q
    try:
        raw, v = json.loads((d / "leg.json").read_text()), run.read_leg(s, n, d)
        q |= {"why": v["why"], "leg": v}
        if v["status"] == "stopped":
            own = full_set.stop_of(v["why"])[0] is not None
            return q | {"is": "late" if raw["timed_out"] else "own stop" if own else "fault"}
        if v["status"] != "done":
            return q | {"is": "fault"}
        rec, block = v["record"], s["cases"][n]["block"]
        save_errors = (rec[block].get("saved_states") or {}).get("errors")
        if save_errors:
            detail = f"({len(save_errors)}): {save_errors[0]}" if isinstance(save_errors, list) else f": {save_errors}"
            return q | {"is": "fault", "why": f"states could not be saved {detail}"}
        w, every = had(rec, block), ((rec.get("scene") or {}).get("cell_order") or {}).get("intervals") or []
        q["recorded_case"] = rec.get("case")
        if block == "couette":
            q["recorded_params"] = (rec.get("couette") or {}).get("params")
        q["unfit"] = [t for t, bad in (
            ("another process was on the card, or that is not known", v["alone"] is not True),
            (f"ran on {v['device']}", v["device"] != s["device"]),
            (f"made by {v['revision']}, not {meta['revision']}", v["revision"] != meta["revision"]),
            (f"its record says {'no ' if side == 'B' else ''}{OPTION}", w.get(OPTION, False) is not (side == "B")),
            (f"its record says no {REACH}", w.get(REACH, False) is not True),
            (f"its record says no {SHIFT}", w.get(SHIFT, False) is not True),
            (f"its record does not say reorder_every {EVERY}: {every}", bool(in_order(n)) and (not every or every[-1].get("every") != EVERY)),
        ) if bad]
        return q | {"is": "whole"}
    except Exception as e:  # noqa: BLE001
        return q | {"is": "fault", "why": f"cannot be read: {type(e).__name__} {e}"}


def counts(q):
    return q["is"] == "whole" and not q["unfit"]


def pairs(s, out, name, rows):
    mine = [rows[f"speed/{name}/{q}"] for q in ("A1", "B1", "A2", "B2")]
    if not all(map(counts, mine)):
        return None, []
    c = run.judge_speed_case(s, name, out / "speed" / name)
    return c, [p["ratio"] for p in c["pairs"]] if c["word"] == "told" else []


def gain(ratios):
    return None if len(ratios) != 2 or min(ratios) < GAIN <= max(ratios) else min(ratios) >= GAIN


def speed_rows(s, out, meta, name):
    return {q["at"]: q for leg in legs(s, out) if leg[0] == f"speed/{name}" for q in [read(s, out, meta, leg)]}


def settled(s, out, meta, group):
    if not group.startswith("speed/"):
        (leg,) = [g for g in legs(s, out) if g[0] == group]
        q = read(s, out, meta, leg)
        return counts(q) or q["is"] == "own stop"
    name = group.split("/")[1]
    rows = speed_rows(s, out, meta, name)
    if any(q["is"] == "own stop" for q in rows.values()):
        return all(counts(q) or q["is"] == "own stop" for q in rows.values())
    return len(pairs(s, out, name, rows)[1]) == 2


def put_aside(out, at):
    if (out / at).exists():
        k = 1
        while (out / "attempts" / str(k) / at).exists():
            k += 1
        to = out / "attempts" / str(k) / at
        to.parent.mkdir(parents=True, exist_ok=True)
        (out / at).rename(to)
        print(f"repeated: {at}; the earlier attempt is in {to}", flush=True)


def runs(out, dry):
    s = load_set()
    if dry:
        print(f"# case files: {out}/cases_A ({REACH} + {SHIFT}) and {out}/cases_B (+ {OPTION})")
        for _, n, d, _, case, state, save in legs(s, out):
            print(*run.command(s, n, out / "program", case, d, state, save, in_order(n)), ">", d / "run.log", "2>&1")
        return 0
    meta = json.loads((out / "run.json").read_text())
    need(gate(out) == KEPT, 4, "ptxas or GPU tests did not pass")
    need(meta["sha256"] == {p.relative_to(out).as_posix(): run.sha256(p) for p in files_of(out)}, 4,
         "program, case or state changed since prepare")
    run.check_state(s, pathlib.Path(s["state"]["path"]))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    card = run.check_card(s)
    groups = {}
    for leg in legs(s, out):
        groups.setdefault(leg[0], []).append(leg)
    for group, mine in groups.items():
        if settled(s, out, meta, group):
            print(f"has its answer: {group}", flush=True)
        else:
            put_aside(out, group)
            for _, n, d, _, case, state, save in mine:
                run.run_leg(s, n, out / "program", case, d, card, state, save, in_order(n))
        if group == "speed/mixed_2mm" and gain(pairs(s, out, "mixed_2mm", speed_rows(s, out, meta, "mixed_2mm"))[1]) is False:
            print(f"both pairs of mixed_2mm are below {GAIN}: the rest is not run", flush=True)
            return 0
    return 0


def exact_parity(s, out, name, a_dir, b_dir):
    """Compare A and B for bit-exact particle state and <= 1e-12 loads/guard parity."""
    diff = run.same_run(s, a_dir, b_dir)
    own = [p for p in diff if OWN_PLACES.fullmatch(p) or (p == CASE_HASH and hash_follows(s, out, name, a_dir, b_dir))]
    left = [p for p in diff if p not in own]
    a_rec = json.loads((a_dir / "record.json").read_text())
    b_rec = json.loads((b_dir / "record.json").read_text())
    block = s["cases"][name]["block"]
    hashes = [r[block].get("final_state_fnv1a64") for r in (a_rec, b_rec)]
    state_match = (hashes[0] == hashes[1]) if (hashes[0] is not None or hashes[1] is not None) else None
    return {
        "identical": not left and (state_match is not False),
        "differences": left,
        "final_state_fnv1a64": hashes,
        "state_match": state_match,
    }


def judge(out):
    for p in ("result.json", "table.md"):
        (out / p).unlink(missing_ok=True)
    s, faults, broken, open_ = load_set(), [], [], []

    def rule(ok, what):
        if ok is not True:
            (open_ if ok is None else broken).append(what)

    pcode, pwhy, pinfo = check_ptxas(out)
    tcode, twhy, tinfo = tests(out)
    result = {
        "note": f"{run.NOTE}; rules: validation/runs/M1-115/fused_rates_maps/RULES.md",
        "option": f"wcsph.{OPTION}",
        "both_sides": [f"wcsph.{REACH}", f"wcsph.{SHIFT}", f"--reorder-every {EVERY} in {', '.join(SPEED)}"],
        "ptxas": pinfo,
        "gpu_tests": tinfo,
    }
    tables = []
    if pcode != KEPT:
        {REJECTED: broken, OPEN: open_, FAULT: faults}[pcode].append(pwhy)
    if tcode != KEPT:
        {REJECTED: broken, OPEN: open_, FAULT: faults}[tcode].append(twhy)
    if pcode == KEPT and tcode == KEPT:
        tables = judge_runs(s, out, json.loads((out / "run.json").read_text()), result, rule, faults)

    code = FAULT if faults else REJECTED if broken else OPEN if open_ else KEPT
    result |= {"word": WORDS[code], "exit": code, "faults": faults, "rules_broken": broken, "cannot_be_told": open_}
    text = "\n".join([
        f"# Fused fluid-rates and multi-body wall-map passes: {WORDS[code]}\n\n"
        f"{run.NOTE}. Rules: validation/runs/M1-115/fused_rates_maps/RULES.md. "
        f"A: {REACH} + {SHIFT}. B: + {OPTION}.\n",
        *[f"- fault: {w}" for w in faults],
        *[f"- broken: {w}" for w in broken],
        *[f"- cannot be told: {w}" for w in open_],
        f"\nptxas (`{PTXAS_KERNEL}`): {pinfo}\n",
        f"GPU tests: {tinfo}\n",
        *tables,
    ])
    (out / "table.md").write_text(text)
    part = out / "result.json.part"
    part.write_text(json.dumps(result, indent=1, allow_nan=False, default=str) + "\n")
    part.replace(out / "result.json")
    print(text)
    return code


def judge_runs(s, out, meta, result, rule, faults):
    result["revision"] = meta["revision"]
    every = list(legs(s, out))
    rows = {q["at"]: q for leg in every for q in [read(s, out, meta, leg)]}

    speed = {}
    for n in SPEED:
        speed[n] = pairs(s, out, n, rows)
        c = speed[n][0]
        if c:
            faults += [w for w in c["why"] if "the judge failed" in w]
            rule(True if c["word"] == "told" else None, f"speed of {n}: {'; '.join(c['why'])}")
    won = gain(speed["mixed_2mm"][1])
    if len(speed["mixed_2mm"][1]) == 2:
        rule(won, f"mixed_2mm gained {speed['mixed_2mm'][1][0]:.3f} and {speed['mixed_2mm'][1][1]:.3f}, {GAIN} is asked in both pairs")
    for n in SPEED[1:]:
        if len(speed[n][1]) == 2:
            ratio = sum(speed[n][1]) / 2
            rule(ratio >= s["speed_rule"]["loss_on_any_case"], f"{n} lost speed: {ratio:.3f}")

    partner = lambda at: at.replace("/B", "/A", 1)
    for at, q in rows.items():
        if q["is"] == "fault":
            faults.append(f"{at}: {q['why']}")
        elif q["is"] == "own stop":
            rule(False if q["side"] == "B" and counts(rows[partner(at)]) else None, f"{at} was stopped by the program: {q['why']}")
        elif q["is"] == "late" or (q["is"] == "missing" and won is not False):
            rule(None, f"{at} {q['is']}: {q['why']}")
        for w in q["unfit"]:
            rule(None, f"{at}: {w}")

    # Recorded cases of A and B must match apart from fused_rates_maps.
    for at, q in rows.items():
        if q["side"] == "B":
            a = rows[partner(at)]
            if counts(a) and counts(q):
                diff = run.differences(case_without_option(a.get("recorded_case")), case_without_option(q.get("recorded_case")))
                if "recorded_params" in a or "recorded_params" in q:
                    diff += [f"/params{p}" for p in run.differences(params_without_option(a.get("recorded_params")), params_without_option(q.get("recorded_params")))]
                if diff:
                    rule(None, f"{at} and {partner(at)}: recorded cases differ apart from {OPTION}: {', '.join(diff)}")

    # Exact bit-parity check across all speed pairs and parity cases.
    result["parity"] = {}
    for n in SPEED:
        for k in "12":
            a, b = rows[f"speed/{n}/A{k}"], rows[f"speed/{n}/B{k}"]
            if counts(a) and counts(b):
                p = result["parity"][f"{n} pair {k}"] = exact_parity(s, out, n, out / a["at"], out / b["at"])
                rule(p["identical"], f"{n} pair {k} parity mismatch: diffs={p['differences']} hashes={p['final_state_fnv1a64']}")
    for n in PARITY:
        a, b = rows[f"parity/{n}/A"], rows[f"parity/{n}/B"]
        if counts(a) and counts(b):
            p = result["parity"][n] = exact_parity(s, out, n, out / a["at"], out / b["at"])
            rule(p["identical"], f"{n} parity mismatch: diffs={p['differences']} hashes={p['final_state_fnv1a64']}")

    stage = lambda q, k: ((q["leg"]["speed"]["stages"].get(k) or {}).get("seconds") if counts(q) else None)
    result["speed"] = {
        n: {
            "pairs": p,
            "psps": (c or {}).get("psps"),
            "why": (c or {}).get("why"),
            "repeats_differ_by": (c or {}).get("repeats_differ_by"),
            "fluid_rates_s": {q: stage(rows[f"speed/{n}/{q}"], "fluid_rates") for q in ("A1", "B1", "A2", "B2")},
            "map_total_s": {
                q: sum(stage(rows[f"speed/{n}/{q}"], k) or 0.0 for k in ("map_rates", "map_sums", "shift_projection", "map_guard"))
                if counts(rows[f"speed/{n}/{q}"]) else None
                for q in ("A1", "B1", "A2", "B2")
            },
        }
        for n, (c, p) in speed.items()
    }
    return [
        "## Speed\n",
        run.table(
            ["case", "A, million", "B, million", "B1/A1", "B2/A2", "rates A1, s", "rates B1, s", "maps A1, s", "maps B1, s"],
            [
                [
                    f"`{n}`",
                    run.million((v["psps"] or {}).get("A")),
                    run.million((v["psps"] or {}).get("B")),
                    *([f"{p:.3f}" for p in v["pairs"]] or ["-", "-"]),
                    run.show(v["fluid_rates_s"]["A1"]),
                    run.show(v["fluid_rates_s"]["B1"]),
                    run.show(v["map_total_s"]["A1"]),
                    run.show(v["map_total_s"]["B1"]),
                ]
                for n, v in result["speed"].items()
            ],
        ),
        "Million fluid-particle-steps per second.\n",
        "## Exact Parity\n",
        run.table(
            ["case", "identical", "A state hash", "B state hash", "differences"],
            [
                [
                    f"`{k}`",
                    "yes" if v["identical"] else "**NO**",
                    str(v["final_state_fnv1a64"][0] or "-"),
                    str(v["final_state_fnv1a64"][1] or "-"),
                    ", ".join(v["differences"]) or "-",
                ]
                for k, v in result["parity"].items()
            ],
        ),
    ]


def main(argv):
    if not (len(argv) == 2 and argv[0] in ("prepare", "gate", "runs", "judge") or len(argv) == 3 and argv[0] == "runs" and argv[2] == "--dry-run"):
        print(__doc__, file=sys.stderr)
        return 2
    out = pathlib.Path(argv[1]).absolute()
    try:
        return {"prepare": prepare, "gate": gate, "runs": lambda o: runs(o, len(argv) == 3), "judge": judge}[argv[0]](out)
    except run.Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return e.code
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return FAULT


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

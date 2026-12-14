#!/usr/bin/env python3
"""Raw run outputs kept outside git, listed in raw-outputs.csv (see RAW_OUTPUTS.md). LLM-built.

usage: raw_outputs.py check [SOURCE]           every file in SOURCE and in git history against its SHA-256
       raw_outputs.py restore PREFIX [SOURCE]  put the files whose path starts with PREFIX back at their old places
SOURCE is the data folder or its address; the default is the review hub."""
import csv, hashlib, pathlib, subprocess, sys, urllib.parse, urllib.request

HUB = "https://particlesimulation-data.review.lan.tuomovendelin.fi/"
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent


def fetch(source, path):
    if "://" not in source:
        return (pathlib.Path(source) / path).read_bytes()
    with urllib.request.urlopen(source.rstrip("/") + "/" + urllib.parse.quote(path), timeout=60) as r:
        return r.read()


def same(data, row):
    return len(data) == int(row["bytes"]) and hashlib.sha256(data).hexdigest() == row["sha256"]


def attempt(read):
    try:
        return read()
    except (OSError, subprocess.CalledProcessError) as e:
        print(e, file=sys.stderr)
        return b""


def main(mode, prefix, source):
    rows = [r for r in csv.DictReader(open(HERE / "raw-outputs.csv")) if r["path"].startswith(prefix)]
    if not rows:
        sys.exit(f"no listed file under {prefix}")
    bad = 0
    for r in rows:
        data = attempt(lambda: fetch(source, r["path"]))
        ok = same(data, r)
        if mode == "check":
            ok &= same(attempt(lambda: subprocess.check_output(["git", "show", f"{r['commit']}:{r['path']}"], cwd=ROOT)), r)
        elif ok:
            target = ROOT / r["path"]
            if target.exists() and not same(target.read_bytes(), r):
                ok = False                      # never overwrite a file that differs
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        if not ok:
            bad += 1
            print("FAILED", r["path"])
    print(f"{mode}: {len(rows)} files, {len(rows) - bad} equal to the list, {bad} failed")
    return bad > 0


if __name__ == "__main__":
    mode, *rest = sys.argv[1:] or [""]
    if mode == "check" and len(rest) <= 1:
        sys.exit(main(mode, "", *(rest or [HUB])))
    if mode == "restore" and len(rest) in (1, 2):
        sys.exit(main(mode, rest[0], *(rest[1:] or [HUB])))
    sys.exit(__doc__)

#!/usr/bin/env python3
"""Splash cases of step 2 (LLM-built, prepared and not run): geometry, oil, times and sampling of the M1-064 cases, with the profile instead of their scheme options.
usage: python3 -I make_splash.py REPO_ROOT   -> splash/profile_4mm.json, splash/profile_2mm.json"""
import json
import pathlib
import subprocess
import sys
import tempfile

root, here = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as t:
    subprocess.run([sys.executable, "-I", str(root / "validation/runs/M1-051/make_cases.py"), str(root), t], check=True)
    for size in ("4mm", "2mm"):
        c = json.loads(pathlib.Path(t, f"splash/default_{size}.json").read_text())     # no scheme option set
        c["scene"]["wcsph"].update(precision="f32", scheme_profile="dualsphysics_like")
        (here / "splash").mkdir(exist_ok=True)
        (here / f"splash/profile_{size}.json").write_text(json.dumps(c, indent=1) + "\n")

"""Lint of the vector tile with the switches of the repository.   python lint.py [demo]"""
import subprocess
import sys

import build

src, inc = build.sources()
par = build.DEMO if "demo" in sys.argv else {}
p = subprocess.run([str(a) for a in ["verilator", "--lint-only", *build.LINT, *[f"-G{k}={v}" for k, v in par.items()], *inc, build.ROOT / "third_party/lint.vlt", *src, "--top-module", "vec_tile"]], capture_output=True, text=True)
print(p.stdout + p.stderr)
print("lint of", "the small die" if par else "the chip", "clean" if not p.returncode and "%Warning" not in p.stderr else f"NOT clean ({p.returncode})")
sys.exit(p.returncode)

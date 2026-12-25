#!/usr/bin/env python3
"""lintrun.py <run.py> <arguments>: the same sources, top, parameters and switches as the bench's own build, but only read and checked by Verilator (--lint-only), nothing compiled or simulated.
Prints errors and the warnings about our own files. For benches that build with the runner of cocotb."""
import os, re, runpy, subprocess, sys
from pathlib import Path
import cocotb_tools.runner as cr
def build(self, *a, sources=(), verilog_sources=(), hdl_toplevel=None, parameters=None, defines=None, build_args=(), includes=(), **k):
    src = [str(s) for s in [*sources, *verilog_sources]]; missing = [s for s in src if not Path(s).exists()]
    if missing: print("no such file:", *missing); sys.exit(3)
    if os.environ.get("LIST"): print("FILES", *src, sep="\n"); sys.exit(0)            # only the list of files, for runs.py
    twice = {s for s in src if src.count(s) > 1}
    if twice: print("twice in the list:", *sorted(twice))
    drop = {"--output-split", "--output-split-cfuncs", "-CFLAGS", "-MAKEFLAGS", "--threads", "-j"}; args, skip = [], False
    for x in map(str, build_args):
        if skip: skip = False; continue
        if x in drop: skip = True; continue
        args.append(x)
    cmd = ["verilator", "--lint-only", "--timing", "-Wno-fatal", "--top-module", hdl_toplevel, *[x for x in args if x != "--hierarchical"],
           *[f"-D{d}={v}" for d, v in (defines or {}).items()], *[f"-G{p}={v}" for p, v in (parameters or {}).items()], *[f"+incdir+{i}" for i in includes], *src]
    p = subprocess.run(cmd, capture_output=True, text=True); out = p.stdout + p.stderr
    heads = re.findall(r"^%(Error|Warning)(-\w+)?: ([^\n]*)", out, re.M)
    kinds = {}
    for a, b, t in heads: kinds[(a + b)] = kinds.get(a + b, 0) + 1
    print(f"{hdl_toplevel}: {len(src)} files, rc {p.returncode}, {kinds or 'no message'}")
    for a, b, t in [h for h in heads if h[0] == "Error"][:12] + [h for h in heads if h[0] == "Warning"][:12]: print(f"  {a}{b}: {t[:230]}")
    sys.exit(p.returncode)
cr.Verilator.build = build
run = Path(sys.argv[1]).resolve(); sys.argv = sys.argv[1:]; sys.path.insert(0, str(run.parent)); os.environ.setdefault("BUILD_ROOT", str(Path(__file__).resolve().parent / "work/lint"))
runpy.run_path(str(run), run_name="__main__")

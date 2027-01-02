#!/usr/bin/env python3
"""Do parameters of hbf_rd_core reach its inner blocks when the macro SYNTHESIS is defined (Vivado defines it by itself)?

  python fpga/kv260_glm/tb/patches/sizes.py      elaborates with Verilator, PL_LG = 4 (16 planes); product size is 7

The original must lose the size (otherwise this test shows nothing), the patched copy must keep it, and with HARD_MACROS defined the patched copy must
behave as the original does with SYNTHESIS: the layouts have macros of one size."""
import json
import subprocess
from pathlib import Path

from tree import ROOT, finish, prep, workdir


def planes(at, files, tmp, *more):
    """{block: PL_LG} after elaboration"""
    cmd = ["verilator", "--json-only", "--json-only-output", f"{tmp}/o.json", "--json-only-meta-output", f"{tmp}/m.json", "--Mdir", f"{tmp}/obj",
           "-Wno-fatal", "-Wno-lint", "--top-module", "hbf_rd_core", "-GPL_LG=4", *more, *files]
    done = subprocess.run(cmd, cwd=at, capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(done.stderr[-2000:])
    out = {}
    for m in json.loads((tmp / "o.json").read_text())["modulesp"]:
        for s in m.get("stmtsp", []):
            if s.get("varType") == "GPARAM" and s["name"] == "PL_LG" and s.get("valuep"):
                out.setdefault(m["origName"], set()).add(int(s["valuep"][0]["name"].split("'")[1].lstrip("sh"), 16))
    return out


work = workdir("sizes")
prep.prepare(work / "copy", ["f_read"])
files = [ln for ln in prep.read_list("f_read") if not ln.startswith("+")]
want = {"hbf_rd_port": {4}, "hbf_rd_dir": {4}}
lost = {"hbf_rd_port": {7}, "hbf_rd_dir": {7}}
bad = []
for name, at, more, due in (
        ("original", ROOT, [], want),
        ("original, SYNTHESIS", ROOT, ["-DSYNTHESIS"], lost),
        ("patched, SYNTHESIS", work / "copy", ["-GDEC_GAP=96", "-DSYNTHESIS"], want),
        ("patched, HARD_MACROS", work / "copy", ["-DHARD_MACROS", "rtl/hbf_ecc/bch_dec.sv"], lost)):
    if at == ROOT:
        more = [*more, "rtl/hbf_ecc/bch_dec.sv"]
    elif "-DHARD_MACROS" in more:
        (at / more[-1]).write_bytes(Path(ROOT / more[-1]).read_bytes())
    got = planes(at, [*files, *[m for m in more if not m.startswith("-")]], work, *[m for m in more if m.startswith("-")])
    got = {k: got.get(k) for k in due}
    print(f"{name}: " + ", ".join(f"{k} PL_LG {sorted(v or [])}" for k, v in got.items()))
    if got != due:
        bad.append(f"{name}: expected {due}")
finish(bad, work)

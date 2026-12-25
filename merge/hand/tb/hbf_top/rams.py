#!/usr/bin/env python3
"""Every memory and every larger unit of one channel, counted in the elaborated design -> results/hbf_top_rams.json.

  python tb/hbf_top/rams.py            full size: 128 planes, 1024 pages per block, 64 + 4 blocks per plane
  python tb/hbf_top/rams.py PL_LG=8    other parameters of hbf_channel; printed only
"""
import json
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FULL = dict(PL_LG=7, BLK_LG=10, LB_W=6)
PKG  = ["hbf_pkg", "hbf_mgt_pkg", "hbf_csr_pkg", "hbf_boot_pkg", "hbf_wr_pkg"]
RAMS = {"ram_1r1w": False, "hbf_ram_bw": True}                  # wrapper: has write enables per bit
UNITS = ["hbf_route", "hbf_mgt", "hbf_csr", "hbf_log", "hbf_therm", "hbf_boot", "hbf_blk", "hbf_dat", "hbf_cmd", "hbf_boot_dat", "hbf_pins",
         "hbf_rd_core", "hbf_rd_port", "hbf_rd_dir", "hbf_rd_xbar", "hbf_rd_sense", "hbf_rd_fill", "bch_dec", "bch_dec_seq", "bch_enc", "hbf_scr",
         "hbf_wr_ctl", "hbf_wr_dat",
         "hbf_wr_in", "hbf_wr_dir", "hbf_wr_pln", "hbf_wr_ld", "hbf_wr_ans", "hbf_wr_fw"]


def tree(params):
    """The design after elaboration, as Verilator sees it."""
    hbf = ROOT / "rtl/hbf"
    out = {"hbf_base_die", "hbf_base_die_ch", "hbf_base_die_fdi", "hbf_base_die_gate", "hbf_aon", "hbf_rst", "hbf_sbreg"}
    files = [ROOT / "rtl/hbf_ecc/bch_code_pkg.sv", *(hbf / f"{p}.sv" for p in PKG), ROOT / "rtl/ram_1r1w.sv"]
    files += [ROOT / f"rtl/hbf_ecc/{f}.sv" for f in ("bch_root", "bch_dec", "bch_dec_seq", "bch_enc")]
    files += [f for f in sorted(hbf.glob("*.sv")) if f.stem not in out and not f.stem.startswith(("hbf_base_die", "hbf_die_")) and f not in files]
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["verilator", "--json-only", "--json-only-output", f"{d}/t.json", "--json-only-meta-output", f"{d}/m.json",
                        "-Wno-fatal", "-Wno-lint",
                        *(f"-G{k}={v}" for k, v in params.items()), *map(str, files), "--top-module", "hbf_channel"], check=True, capture_output=True)
        return json.loads(Path(f"{d}/t.json").read_text())


def walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            if isinstance(v, (list, dict)):
                yield from walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk(v)


def number(text):
    base = {"d": 10, "h": 16, "b": 2}
    m = re.match(r"\d+'s?([dhb])([0-9a-fA-F_]+)", text)
    return int(m[2].replace("_", ""), base[m[1]]) if m else int(text)


def modules(net):
    """address -> (name in the source, parameters, [(instance, address of its module)])"""
    out = {}
    for m in net["modulesp"]:
        if m["type"] != "MODULE":
            continue
        par, cells = {}, []
        for n in walk(m.get("stmtsp", [])):
            if n.get("type") == "VAR" and n.get("isParam") and n.get("valuep"):
                v = n["valuep"][0]
                if v.get("type") == "CONST":
                    par.setdefault(n["name"], number(v["name"]) if "'" in v["name"] else 0)
            if n.get("type") == "CELL":
                cells.append((n["name"], n["modp"]))
        out[m["addr"]] = (m.get("origName") or m["name"].split("__")[0], par, cells)
    return out


def main():
    params = {**FULL, **{k: int(v) for k, v in (a.split("=") for a in sys.argv[1:])}}
    mods = modules(tree(params))
    top = next(a for a, m in mods.items() if m[0] == "hbf_channel")
    rams, units = Counter(), Counter()

    def down(at, path, owner):
        name, par, cells = mods[at]
        if name in RAMS:
            rams[owner, re.sub(r"__BRA__\d+__KET__|\[\d+\]", "", path[-1]), 1 << par["AW"], par["DW"], RAMS[name]] += 1
            return
        if name in UNITS:
            units[name] += 1
        for inst, a in cells:
            down(a, path + [inst], name if name.startswith("hbf") else owner)
    down(top, [], "hbf_channel")
    rows = [dict(block=b, name=n, words=w, bits=d, ports="1 read, 1 write", bit_enables=e, count=c) for (b, n, w, d, e), c in sorted(rams.items())]
    kbit = sum(r["words"] * r["bits"] * r["count"] for r in rows) / 1024
    for r in rows:
        print(f"{r['count']:3d} x {r['words']:5d} x {r['bits']:4d}  {'bit enables' if r['bit_enables'] else '           '}  {r['block']}.{r['name']}")
    print(f"{len(rows)} kinds, {sum(r['count'] for r in rows)} memories, {kbit:.0f} Kibit per channel")
    print("units:", ", ".join(f"{u} x{units[u]}" for u in UNITS if units[u]))
    if params == FULL:
        (ROOT / "results/hbf_top_rams.json").write_text(
            '{\n "command": "python tb/hbf_top/rams.py",\n "parameters": ' + json.dumps(params)
            + f',\n "memories": {sum(r["count"] for r in rows)},\n "kibit_per_channel": {kbit:.0f},\n'
            ' "rams": [\n' + ",\n".join("  " + json.dumps(r) for r in rows)
            + '\n ],\n "units": ' + json.dumps({u: units[u] for u in UNITS if units[u]}) + "\n}\n")


if __name__ == "__main__":
    main()

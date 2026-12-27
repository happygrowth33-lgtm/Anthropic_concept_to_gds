#!/usr/bin/env python3
"""Writes the sizes of a die of dies.toml as a package for the circuits, so that table, reference and RTL take them from one place.
  python tools/soc/mkpkg.py [demo]            writes rtl/soc/soc_small_pkg.sv
  python tools/soc/mkpkg.py [demo] --check    only compares, ends with 1 if the file is old"""
import sys
import tomllib
from math import log2
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "rtl/soc/soc_small_pkg.sv"


def lg(n):
    assert n > 0 and n & n - 1 == 0, f"{n} is no power of two"
    return int(log2(n))


def text(name):
    z = tomllib.loads((ROOT / "tools/soc/dies.toml").read_text())[name]
    assert z["half"] == 0 and z["die"] == 0 and len(z["tile_y"]) == 1 and len(z["engine"]) == 1, "soc_small is one half of one die with one engine"
    ty, ey, cy, vy, py = z["tile_y"][0], z["engine"][0][1], z["ctl"][1], z["vec_y"], z["port_y"][0]
    assert z["engine"][0][0] == 0 and z["ctl"][0] == 0, "the nodes of the edge stand at x = 0"
    assert ty == list(range(ty[0], ty[0] + len(ty))) and len(py) == 1 and z["cols"] == 1 << z["port_lg"] == 1 << z["vt"], "one row of ports and one of vector tiles, one tile per column"
    # name, value, what it is
    rows = [
        ("LOW", z["low"], "bits of a token number T below its set, lowest first (soc.md, section 7)"), ("HALF_LG", z["half"], ""), ("VT_LG", z["vt"], "vector tile"), ("DIE_LG", z["die"], ""),
        ("SET_LG", lg(z["sets"]), "sets of tokens"), ("REQ_LG", lg(z["requests"]), "requests of a half"),
        ("COL_LG", lg(z["cols"]), "columns with tiles, x = 1 upwards"), ("ROW_LG", lg(len(ty)), "rows of attention tiles"), ("PORT_LG", z["port_lg"], "ports of HBM"),
        ("PORT_Y", py[0], "row of the ports"), ("TILE_Y", ty[0], "first row of attention tiles"), ("VEC_Y", vy, "row of the vector tiles; writes change the column here"),
        ("ENG_Y", ey, "engine adapter, x = 0"), ("CTL_Y", cy, "controller, x = 0"),
        ("NCH", z["nch"], "channels of the flash stack; channel c has its ring in port NCH - 1 - c"), ("ENG_ROWS", z["eng_rows"], "rows of an FP4 tile"),
        ("XA_W", lg(4 * z["act_lines"]), "activation RAM beside a row, in words of 16 inputs"), ("HA_W", lg(z["ring_words"]), "ring of a channel, in words of 256 bytes"),
        ("ACT_WORDS", z["act_words"], "activation store of the engine, 128 numbers each"), ("PLACES_LG", lg(z["places"]), "4 KiB places of a port"),
        ("CLUSTERS", z["clusters"], "of a vector tile")]
    out = ["// soc_small_pkg: the sizes of the small compute die (soc.md, section 18). Written by tools/soc/mkpkg.py from tools/soc/dies.toml, do not edit.",
           "/* verilator lint_off UNUSEDPARAM */", "`default_nettype none", "package soc_small_pkg;"]
    for n, v, c in rows:
        out.append(f"    localparam int {n:<9} = {v};" + (" " * max(1, 24 - len(f'{n:<9} = {v};')) + f"// {c}" if c else ""))
    att = sum(1 << y for y in ty)
    out += ["    // what follows from them",
            "    localparam int NX = (1 << COL_LG) + 1, NY = CTL_Y + 1;             // nodes: x = 0 .. NX-1, y = 0 .. NY-1; at x = 0 only the engine and the controller",
            "    localparam int NP = 1 << PORT_LG;",
            "    localparam int ROWS = 1 << (LOW + HALF_LG + VT_LG + DIE_LG);       // rows of an attention tile",
            "    // masks of the nodes that take records",
            f"    localparam logic [9:0]  COLS_X = 10'h{sum(1 << c + 1 for c in range(z['cols'])):03X};",
            f"    localparam logic [16:0] ATT_YM = 17'h{att:05X}, VEC_YM = 17'h{1 << vy:05X}, ENG_YM = 17'h{1 << ey:05X};",
            "endpackage", "`default_nettype wire", "/* verilator lint_on UNUSEDPARAM */"]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    names = [a for a in sys.argv[1:] if not a.startswith("-")]
    t = text(names[0] if names else "demo")
    if "--check" in sys.argv:
        good = OUT.exists() and OUT.read_text() == t
        print("soc_small_pkg.sv", "is up to date" if good else "is old: run tools/soc/mkpkg.py")
        sys.exit(0 if good else 1)
    OUT.write_text(t)
    print(OUT.relative_to(ROOT))

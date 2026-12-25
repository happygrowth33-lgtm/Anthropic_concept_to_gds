"""One source for every packet and record of the chip: checks that fields fit and do not overlap, writes a SystemVerilog package,
a C header and the tables of the brief.   python records.py        -> out/soc_rec_pkg.sv, out/soc_rec.h, out/records.md
A field is (name, lowest bit, width, meaning). Records are 16 words of 32 bits, bit 0 of word 0 is bit 0 of the packet's data."""
from pathlib import Path
OUT = Path(__file__).resolve().parent / "out"

HEADER = [("xm", 0, 10, "columns that get a copy, bit x"), ("ym", 10, 17, "rows that get a copy, bit y"), ("kind", 27, 4, ""), ("addr", 31, 25, "by kind"),
          ("bad", 56, 1, "data are known to be wrong"), ("src", 57, 6, "memory plane only: {x-1, row in the half 0-5, 7 = vector tile}")]

ADDR = {                                                                # the 25 address bits by kind
    "BLK group": [("word", 0, 4, ""), ("seq", 4, 4, ""), ("ch", 8, 2, ""), ("gid", 10, 6, ""), ("g", 16, 1, "= 1")],
    "BLK single": [("word", 0, 4, ""), ("slot", 4, 3, ""), ("z7", 7, 1, "0"), ("ch", 8, 2, ""), ("lst", 10, 1, "list buffer"), ("g", 16, 1, "= 0")],
    "OPR": [("word", 0, 7, "64-byte word of the row"), ("row", 7, 7, ""), ("bank", 14, 1, ""), ("layout", 15, 3, "")],
    "HWR": [("word", 0, 25, "256-byte word of the port")],
    "VEC memory plane": [("word", 0, 9, "256 bytes"), ("unit", 9, 2, "")],
    "VEC second plane": [("word", 0, 11, "64 bytes"), ("unit", 11, 2, "")],
    "REC": [("queue", 0, 3, "")],
    "ADD": [("value", 0, 8, ""), ("counter", 8, 6, "")],
    "ACT": [("pair", 0, 7, "128 numbers"), ("token", 7, 11, "")],
    "SUM": [("index", 0, 9, "32 outputs"), ("token", 9, 11, "")],
    "HWQ": [("word", 0, 25, "256-byte word of the port")],
    "HRD": [("quarter", 0, 2, ""), ("word", 2, 4, ""), ("tag", 6, 8, "")],
    "REG": [("offset", 0, 18, "bytes"), ("tag", 18, 5, ""), ("op", 23, 2, "0 read, 1 write, 2 answer")],
    "ACK": [("y", 0, 5, ""), ("x", 5, 4, ""), ("far", 9, 1, ""), ("queue", 10, 3, ""), ("count", 13, 4, ""), ("what", 17, 3, "0 HWR, 1 HWQ, 2 FAR, 3 REC, 4 SUM")],
}
EXTRA = {                                                               # the 64 bits beside the data of the second plane
    "REQ": [("rxm", 0, 10, ""), ("rym", 10, 17, ""), ("rkind", 27, 2, "0 BLK, 1 OPR, 2 VEC, 3 HRD"), ("conv", 29, 2, "0 none, 1 FP4 with a scale per 16, 2 per 32, to E4M3"), ("members", 31, 6, "of the group, 0: no group")],
    "HWQ": [("quarter", 0, 2, ""), ("collector", 2, 3, ""), ("x", 5, 4, ""), ("y", 9, 5, "")],
    "REG": [("x", 0, 4, "answer to"), ("y", 4, 5, ""), ("far", 9, 1, "")],
    "FAR": [("header", 0, 57, "for the other die")],
}
FIELD64 = {
    "REQ field, one per port column": [("word", 0, 25, "first 256-byte word"), ("words", 25, 4, "less one"), ("place", 29, 18, "address of the first answer packet"), ("valid", 63, 1, "")],
    "CHO choice": [("gate", 0, 16, "BF16"), ("expert", 16, 11, ""), ("slot", 27, 5, ""), ("token", 32, 11, ""), ("noweight", 43, 1, "expert without weights"), ("last", 44, 1, "of the layer"), ("valid", 45, 1, "")],
}
W = lambda w, *f: [(n, 32 * w + b, k, m) for n, b, k, m in f]
COMMON = W(1, ("wait_cnt", 0, 6, ""), ("wait_val", 6, 16, "")) + W(2, ("opn", 0, 15, ""), ("add_cnt", 15, 6, ""), ("add_val", 21, 8, ""), ("add_scope", 29, 2, ""))
OUTF = W(13, ("tstep", 0, 16, ""), ("wstep", 16, 8, ""), ("kind", 24, 4, ""), ("sel", 28, 2, "")) + W(14, ("dest", 0, 30, "")) + W(15, ("xm", 0, 10, ""), ("ym", 10, 17, ""))
T0 = W(0, ("op", 0, 2, ""), ("bank", 2, 1, ""), ("arr", 3, 2, ""), ("lists", 5, 2, ""), ("rows", 7, 7, ""), ("infmt", 14, 2, ""), ("keep", 16, 1, ""), ("sink", 17, 1, ""), ("bias", 18, 1, ""), ("causal", 19, 1, ""),
       ("group", 20, 1, ""), ("far", 21, 1, ""), ("outfmt", 22, 2, ""), ("tag", 24, 8, "")) + W(1, ("heads", 22, 7, ""), ("unit", 29, 3, ""))
V0 = W(0, ("op", 0, 2, ""), ("unit", 2, 2, ""), ("tag", 24, 8, "")) + W(3, ("wait2_cnt", 0, 6, ""), ("wait2_val", 6, 16, ""))
E0 = W(0, ("op", 0, 2, ""), ("set", 2, 1, ""), ("tag", 24, 8, ""))
REC = {
    "tile_mat": COMMON + T0 + OUTF + W(3, ("base", 0, 25, "")) + W(4, ("beats", 0, 8, ""), ("stride", 8, 16, "")) + W(5, ("outs", 0, 16, "")) + W(6, ("total", 0, 11, "")) + W(7, ("rexp", 22, 6, "")),
    "tile_att": COMMON + T0 + OUTF + W(3, ("base", 0, 32, "")) + W(4, ("beats", 0, 8, ""), ("ustride", 8, 16, "")) + W(5, ("outs", 0, 16, ""), ("lstep", 16, 16, "")) + W(6, ("esize", 0, 8, ""), ("voff", 8, 8, ""), ("hstride", 16, 16, ""))
                + W(7, ("c", 0, 16, ""), ("k", 16, 6, ""), ("rexp", 22, 6, "")) + W(8, ("list", 0, 32, "")) + W(9, ("valid", 0, 21, ""), ("src_list", 21, 1, ""), ("src_win", 22, 1, "")) + W(10, ("wbase", 0, 32, ""))
                + W(11, ("first", 0, 21, "")) + W(12, ("count", 0, 21, ""), ("jstep", 21, 8, "")),
    "tile_scan": COMMON + T0 + OUTF + W(3, ("base", 0, 32, "")) + W(4, ("beats", 0, 8, ""), ("queries", 8, 6, "")) + W(8, ("signs", 0, 32, "")) + W(9, ("valid", 0, 21, "")) + W(10, ("qbase", 0, 32, ""))
                + W(11, ("first", 0, 21, ""), ("k1", 21, 11, "")) + W(12, ("count", 0, 21, "")),
    "vec_run": COMMON + V0 + W(4, ("prog", 0, 32, "")) + [("args", 160, 256, "")],
    "vec_norm": COMMON + V0 + [("cmd", 128, 80, "")] + W(7, ("src", 0, 11, ""), ("dst8", 16, 11, "")) + W(8, ("dst4", 0, 11, "")),
    "vec_move": COMMON + V0 + W(4, ("addr", 0, 32, "")) + W(5, ("len", 0, 11, ""), ("lines", 11, 12, "")) + W(6, ("stride", 0, 24, "")) + W(7, ("place", 0, 30, "")) + W(8, ("pstep", 0, 24, "")) + W(9, ("xm", 0, 10, ""), ("ym", 10, 17, ""))
                + W(10, ("kind", 0, 4, ""), ("conv", 4, 2, ""), ("far", 6, 1, "")),
    "eng_layer": COMMON + E0 + W(3, ("page", 0, 22, "")) + W(4, ("res", 0, 24, "")) + W(5, ("layer", 0, 10, ""), ("step", 10, 16, "")),
    "eng_copy": COMMON + E0 + W(3, ("page", 0, 22, ""), ("lane", 22, 2, ""), ("channel", 24, 4, "")) + W(4, ("word", 0, 25, "")) + W(5, ("count", 0, 16, "")),
}
CONST = [("nf", 10), ("nr", 10), ("first", 11), ("ktop", 5), ("s32", 1), ("grps", 12), ("units", 14), ("pad", 12), ("pages", 32), ("exp", 18), ("ring", 21), ("rwords", 24), ("rdown", 24), ("qmask", 16), ("smask", 8), ("lead", 2), ("qa", 80), ("sa", 40),
         ("digits", 1), ("joined", 1), ("nogate", 1), ("rnorm", 1), ("table", 1)]
b, c = 96, []
for n, k in CONST:
    c.append((n, b, k, ""))
    b += k
REC["eng_const"] = COMMON + E0 + c
OPER = W(16, ("queue", 0, 3, ""), ("target", 3, 3, ""), ("loop_a", 6, 3, ""), ("loop_b", 9, 3, ""), ("last", 12, 1, "")) + W(17, ("start", 0, 16, ""), ("limit", 16, 16, "")) + W(18, ("nodes_x", 0, 10, ""), ("nodes_y", 10, 17, ""))
for p in range(8):
    OPER += W(20 + p, (f"p{p}_word", 0, 4, ""), (f"p{p}_src", 4, 4, ""), (f"p{p}_shift", 8, 5, ""), (f"p{p}_mul", 16, 16, "signed"))
OPER = [("template", 0, 512, "")] + OPER


def check(name, fields, bits):
    used = [None] * bits
    for n, b, k, _ in fields:
        assert b + k <= bits, (name, n, "too long")
        for i in range(b, b + k):
            assert used[i] is None, (name, n, "overlaps", used[i], "at", i)
            used[i] = n
    return sum(u is not None for u in used)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    print("header", check("header", HEADER, 63), "of 63 bits, second plane", check("h2", HEADER[:-1], 57), "of 57")
    for k, f in ADDR.items():
        print("addr", k, check(k, f, 25), "of 25, highest bit", max(b + n for _, b, n, _ in f) - 1)
    for k, f in EXTRA.items():
        print("extra", k, check(k, f, 64), "of 64")
    for k, f in FIELD64.items():
        print("field", k, check(k, f, 64), "of 64")
    for k, f in REC.items():
        print("record", k, check(k, f, 512), "of 512")
    print("operator", check("operator", OPER, 1024), "of 1024")
    print("constants without the common words and modes:", sum(k for _, k in CONST[:-5]))
    # place of a request must hold every answer address except SUM, HWR
    assert max(b + n for k in ("BLK group", "BLK single", "OPR", "VEC memory plane", "HRD") for _, b, n, _ in ADDR[k]) <= 18
    sv = ["// soc_rec_pkg: positions of the fields of every packet and record. Written by records.py, do not edit.", "`default_nettype none", "package soc_rec_pkg;"]
    h = ["// Positions of the fields of every packet and record. Written by records.py, do not edit.", "#pragma once"]
    clean = lambda s: "".join(ch if ch.isalnum() else "_" for ch in s.split(",")[0]).upper()
    def emit(pre, fields):
        for n, b, k, _ in fields:
            sv.append(f"    localparam int {pre}_{n.upper()}_LSB = {b}, {pre}_{n.upper()}_W = {k};")
            h.append(f"#define {pre}_{n.upper()}_LSB {b}\n#define {pre}_{n.upper()}_W {k}")
    emit("HDR", HEADER)
    for k, f in ADDR.items(): emit("A_" + clean(k), f)
    for k, f in EXTRA.items(): emit("X_" + clean(k), f)
    for k, f in FIELD64.items(): emit("F_" + clean(k), f)
    for k, f in REC.items(): emit("R_" + clean(k), sorted(f, key=lambda x: x[1]))
    emit("OP", [f for f in OPER if not f[0].startswith("p") or f[0].startswith("p0")])
    sv += ["endpackage", "`default_nettype wire"]
    (OUT / "soc_rec_pkg.sv").write_text("\n".join(sv) + "\n")
    (OUT / "soc_rec.h").write_text("\n".join(h) + "\n")
    md = []
    for k, f in REC.items():
        line = {}
        for n, b, w, _ in sorted(f, key=lambda x: x[1]):
            line.setdefault(b // 32, []).append(f"{n} {b % 32}+{w}")
        md.append(f"{k}: " + "; ".join(f"w{w} " + ", ".join(v) for w, v in line.items()))
    (OUT / "records.md").write_text("\n".join(md) + "\n")

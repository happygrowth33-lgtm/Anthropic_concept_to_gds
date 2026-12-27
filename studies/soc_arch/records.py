"""One source for every packet and record of the chip: checks that fields fit and do not overlap, writes a SystemVerilog package,
a C header and the tables of the brief.   python records.py        -> out/soc_rec_pkg.sv, out/soc_rec.h, out/records.md
A field is (name, lowest bit, width, meaning). Records are 16 words of 32 bits, bit 0 of word 0 is bit 0 of the packet's data."""
from pathlib import Path
OUT = Path(__file__).resolve().parent / "out"

HEADER = [("xm", 0, 10, "columns that get a copy, bit x"), ("ym", 10, 17, "rows that get a copy, bit y"), ("far", 27, 1, "through the bridge; xm, ym then name nodes of the other die"), ("bad", 28, 1, "reserved, 0"),
          ("addr", 29, 25, "by kind"), ("kind", 54, 4, ""), ("place", 58, 10, "memory plane only, HWR")]

ADDR = {                                                                # the 25 address bits by kind
    "BLK": [("word", 0, 4, "256 bytes in the block"), ("seq", 4, 7, "g = 0: place in the buffer (5 bits), g = 1: number of the block"), ("chm", 11, 2, "chains that store it"), ("lst", 13, 1, "for the list reader"), ("g", 14, 1, "")],
    "OPR": [("word", 0, 7, "64-byte word of the row"), ("row", 7, 7, "row code"), ("bank", 14, 1, ""), ("lay", 15, 2, "0: 4 rows x 64 bytes, 1: 2 x 128, 2: 1 x 256")],
    "HWR": [("word", 0, 25, "256-byte word of the port")],
    "VEC": [("word", 0, 9, "256 bytes"), ("unit", 9, 2, "RAM of a cluster")],
    "REQ": [],
    "ADD": [("value", 0, 8, ""), ("counter", 8, 6, "")],
    "ACK": [("place", 0, 8, ""), ("what", 8, 2, "0 word stored here, 1 word stored in the other die, 2 record or event taken"), ("y", 10, 5, "sender"), ("x", 15, 4, "sender"), ("queue", 19, 3, "")],
    "REC": [("queue", 0, 3, "")],
    "REG": [("offset", 0, 18, "32-bit word"), ("op", 18, 2, "0 read, 1 write, 2 answer"), ("tag", 20, 5, "")],
    "HWQ": [("word", 0, 25, "256-byte word of the port")],
    "HRD": [("quarter", 0, 2, ""), ("word", 2, 4, ""), ("tag", 6, 8, "")],
    "ACT": [("word", 0, 17, "of the activation store, 128 inputs")],
    "CHO": [("set", 0, 1, "")],
}
MEM = {"BLK": 0, "OPR": 1, "HWR": 2, "VEC": 3}
SEC = {"REQ": 0, "ADD": 1, "ACK": 2, "REC": 3, "REG": 4, "HWQ": 5, "HRD": 6, "ACT": 7, "CHO": 8}
EXTRA = {                                                               # the 64 bits beside the 512 bits of data
    "REQ": [("rxm", 0, 10, "answer to"), ("rym", 10, 17, ""), ("rkind", 27, 2, "0 BLK, 1 OPR, 2 VEC, 3 HRD"), ("conv", 29, 2, "0 none, 1 FP4 with a scale per 16, 2 per 32, to E4M3"), ("members", 31, 7, "of the group, 0: no group"), ("rfar", 38, 1, "the asker sits on the other die, HRD only")],
    "HWQ": [("quarter", 0, 2, ""), ("coll", 2, 3, "collector"), ("single", 5, 1, "change only this quarter"), ("x", 6, 4, "sender"), ("y", 10, 5, ""), ("far", 15, 1, ""), ("cplace", 16, 4, "word of the collector")],
    "REG": [("x", 0, 4, "answer to"), ("y", 4, 5, ""), ("far", 9, 1, ""), ("strobe", 10, 4, "bytes")],
}
FIELD64 = {
    "REQ field, one per port column": [("word", 0, 25, "first 256-byte word"), ("words", 25, 4, "less one, inside one block"), ("place", 29, 17, "address of the first answer packet"), ("gidx", 46, 15, "group counter"), ("valid", 63, 1, "")],
    "CHO choice": [("gate", 0, 16, "BF16"), ("expert", 16, 11, ""), ("slot", 27, 5, ""), ("token", 32, 11, ""), ("noweight", 43, 1, ""), ("last", 44, 1, "of the layer"), ("valid", 45, 1, "")],
    "copy item": [("page", 0, 22, ""), ("lane", 22, 2, ""), ("channel", 24, 4, ""), ("word", 32, 25, "")],
    "list item": [("unit", 0, 21, ""), ("zero", 21, 11, ""), ("score", 32, 16, "BF16"), ("zero2", 48, 16, "")],
}
W = lambda w, *f: [(n, 32 * w + b, k, m) for n, b, k, m in f]
F = lambda s: [(a.split(":")[0], int(a.split(":")[1]), int(a.split(":")[2]), "") for a in s.split()]
def words(**k):                                                         # w3="name:bit:width ..."
    out = []
    for w, s in k.items():
        out += W(int(w[1:]), *F(s))
    return out
COMMON = words(w1="wait_cnt:0:6 wait_val:6:16", w2="add_cnt:0:6 add_val:6:8 add_far:14:2", w15="add_xm:0:10 add_ym:10:17")
TILE = COMMON + words(w0="op:0:2 bank:2:1 keep:3:1 gx:4:2 gy:6:2 e4:8:1 both:9:1 tag:24:8", w13="tstep:0:16 lstep:16:16", w14="dest:0:31")
SLOTS = words(w1="q1:22:4 glg:26:3", w2="tg1:16:4 p1:20:4 hg1:24:7", w3="koff:0:20 kevery:20:4 kconv:24:2", w7="qbase:0:31")
VEC = COMMON + words(w0="op:0:2 unit:2:2 tag:24:8", w3="wait2_cnt:0:6 wait2_val:6:16")
ENG = COMMON + words(w0="op:0:2 set:2:1 tag:24:8")
REC = {
    "tile_mat": TILE + words(w0="own:10:1", w1="sfirst:22:8", w2="slast:16:4", w3="base:0:31", w4="beats1:0:7 bstep:8:16 wconv:24:2", w5="outs:0:16", w6="rexp:0:6 xshare:8:16", w7="xbase:0:31", w8="xstep:0:16"),
    "tile_att": TILE + SLOTS + words(w0="chains:10:2 srca:12:1 chosen:13:1 srcb:14:1 causal:15:1 sink:16:1 bias:17:1 shared:18:1 chunk:19:1 pool:20:1", w4="beats1:0:7 kesize:8:8 voff:16:8 lgstep:24:8",
                                     w5="outs:0:11 nfirst:16:16", w6="c:0:16 k:16:6 rexp:22:6", w8="qstep:0:16 listep:16:16", w9="list:0:31", w10="top:0:13 unit:16:3 kstep:20:10", w11="foff:0:25", w12="win:0:13 wring:13:4 wesize:17:8"),
    "tile_scan": TILE + SLOTS + words(w0="max:10:1 merge:11:1 first:12:1", w4="beats1:0:7", w5="k1:0:12 nfirst:16:16", w6="win:0:16 limlg:16:5", w8="qstep:0:16 sstep:16:16", w9="signs:0:31", w10="unit:16:3", w11="gstep:0:16"),
    "tile_state": TILE + words(w0="adiag:10:1 cor:11:1", w1="q1:22:4", w2="hg1:24:7", w4="beats1:0:7", w5="outs:0:11 nfirst:16:16", w6="rexp:22:6", w7="qbase:0:31", w8="qstep:0:16 hstep:16:16", w9="pbase:0:31", w10="sstep:0:16", w11="foff:0:25 flip:31:1"),
    "vec_run": VEC + words(w4="prog:0:32") + [("args", 160, 256, "")],
    "vec_norm": VEC + [("cmd", 128, 80, "")] + words(w6="long:16:1 fset:17:2 ghalf:19:1", w7="src:0:11 dst8:16:11", w8="dst4:0:11"),
    "vec_move": VEC + words(w0="dir:4:2 where:6:2 conv:8:2", w4="addr:0:31 half:31:1", w5="words1:0:10 lines1:16:12", w6="stride:0:24", w7="ram:0:11 rstep:16:11"),
    "eng_layer": ENG + words(w3="page:0:22", w4="res:0:24", w5="layer:0:10 step:10:16", w6="sbase:0:31", w7="sstep:0:16 kstep:16:16", w8="abase:0:17 lasts:24:8", w9="climg:0:16 climu:16:16"),
    "eng_copy": ENG + words(w0="write:3:1 list:4:1", w3="page:0:22 lane:22:2 channel:24:4", w4="word:0:25", w5="count:0:16", w6="items:0:31"),
}
CONST = [("nf", 10), ("nr", 10), ("first", 11), ("ktop", 5), ("s32", 1), ("grps", 12), ("units", 14), ("pad", 12), ("pages", 32), ("exp", 18), ("ring", 21), ("rwords", 24), ("rdown", 24), ("qmask", 16), ("smask", 8), ("lead", 2), ("qa", 80), ("sa", 40),
         ("digits", 1), ("joined", 1), ("nogate", 1), ("single", 1), ("table", 1), ("wdig", 1)]
b, c = 96, []
for n, k in CONST:
    c.append((n, b, k, ""))
    b += k
REC["eng_const"] = ENG + c
ENTRY = [("record", 0, 512, "")] + words(w16="queue:0:3 last:8:1", w17="xm:0:10 ym:10:17")
for p in range(4):
    ENTRY += words(**{f"w{18 + p}": f"p{p}_word:0:4 p{p}_bit:4:5 p{p}_mul:16:16"})
EVENT = words(w0="type:0:4 x:4:4 y:8:5 die:13:1 tag:24:8", w1="page:0:22 lane:22:2 channel:24:4 code:28:4", w2="layer:0:10 step:10:16")
EV_TOKEN = [("token", 0, 20, "number in the vocabulary, all ones: word not used"), ("slot", 20, 11, "T of the step"), ("accepted", 31, 1, "the drafted token holds")]     # words w3 to w15 of an event of type 2
HOST_CMD = words(w0="opcode:0:8 flags:8:8 tag:16:16", w1="request:0:32", w2="host_lo:0:32", w3="host_hi:0:32", w4="length:0:32", w5="token_limit:0:32", w6="model:0:16 priority:16:8 sampling:24:8", w7="temperature:0:16 top_p:16:16")
HOST_ANS = words(w0="opcode:0:8 status:8:8 tag:16:16", w1="request:0:32", w2="count:0:32", w3="step:0:32") + [("tokens", 128, 384, "12 numbers of 32 bits")]
REGS = dict(COUNTERS=0x000, ID=0x100, ERRORS=0x104, HOLD=0x108, ERR_ADD=0x10C, PERF=0x110, ROUTER=0x180, NODE=0x200, REQTAB=0x400, REQTAB1=0x800, WINDOW=0x20000, TABLES=0x30000, RAM=0x40000)      # byte offsets in the registers of a node
PKT = dict(DATA=0x000, EXTRA=0x040, XM=0x048, YM=0x04C, SEND=0x050, RX_DATA=0x080, RX_EXTRA=0x0C0, RX_HEAD=0x0C8, RX_COUNT=0x0CC, WINDOW=0x0D0, PLACES=0x800)                            # packet interface of the controller, from 0x2000_0000
# What a program of a vector cluster sees, byte addresses. MOVE, NORM: the words of a vec_move or vec_norm record, the last one starts it. EVENT: the 16 words of an event, the last one sends it to the controller of the die.
CLU = dict(RAM=0x000000, MOVE=0x100000, NORM=0x100040, EVENT=0x100080, OPEN_MOVE=0x1000C0, OPEN_NORM=0x1000C4, OPEN_EVENT=0x1000C8, END=0x1000CC, RECORD=0x100100, REQTAB=0x100400, REQTAB1=0x100800)
REQTAB = [("base", 0, 25, "first block of the lists"), ("len", 32, 21, "tokens before this step"), ("live", 63, 1, ""), ("fbase", 64, 25, "first block of windows and states"), ("cap", 96, 11, "room, in 1,024 tokens"), ("acc", 112, 5, "tokens accepted in the step before")]


def check(name, fields, bits):
    used = [None] * bits
    for n, b, k, _ in fields:
        assert b + k <= bits, (name, n, "too long")
        for i in range(b, b + k):
            assert used[i] is None, (name, n, "overlaps", used[i], "at", i)
            used[i] = n
    return sum(u is not None for u in used)


def pack(rec, **v):                                                     # a record as an integer of 512 bits
    f, x = {n: (b, k) for n, b, k, _ in REC[rec]}, 0
    for n, a in v.items():
        b, k = f[n]
        assert 0 <= a < 1 << k, (rec, n, a)
        x |= a << b
    return x


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    print("header", check("header", HEADER, 68), "bits, second plane", check("h2", HEADER[:-1], 58))
    for k, f in ADDR.items():
        if f:
            print("addr", k, check(k, f, 25), "of 25, highest bit", max(b + n for _, b, n, _ in f) - 1)
    for k, f in EXTRA.items():
        print("extra", k, check(k, f, 64), "of 64")
    for k, f in FIELD64.items():
        print("field", k, check(k, f, 64), "of 64")
    for k, f in REC.items():
        print("record", k, check(k, f, 512), "of 512")
    print("table entry", check("entry", ENTRY, 1024), "of 1024; request table", check("request", REQTAB, 128), "of 128")
    for k, f in (("event", EVENT), ("token of an event", EV_TOKEN), ("host_cmd", HOST_CMD), ("host_ans", HOST_ANS)):
        print(k, check(k, f, 512), "of 512")
    print("constants without the modes:", sum(k for _, k in CONST[:-6]))
    assert max(b + n for k in ("BLK", "OPR", "VEC", "HRD") for _, b, n, _ in ADDR[k]) <= 17
    sv = ["// soc_rec_pkg: positions of the fields of every packet and record. Written by records.py, do not edit.", "`default_nettype none", "/* verilator lint_off UNUSEDPARAM */", "package soc_rec_pkg;"]
    h = ["// Positions of the fields of every packet and record. Written by records.py, do not edit.", "#pragma once"]
    clean = lambda s: "".join(ch if ch.isalnum() else "_" for ch in s.split(",")[0]).upper()
    def emit(pre, fields):
        for n, b, k, _ in fields:
            sv.append(f"    localparam int {pre}_{n.upper()}_LSB = {b}, {pre}_{n.upper()}_W = {k};")
            h.append(f"#define {pre}_{n.upper()}_LSB {b}\n#define {pre}_{n.upper()}_W {k}")
    for k, v in {**MEM, **SEC}.items():
        sv.append(f"    localparam int KIND_{k} = {v};")
        h.append(f"#define KIND_{k} {v}")
    emit("HDR", HEADER)
    for k, f in ADDR.items(): emit("A_" + clean(k), f)
    for k, f in EXTRA.items(): emit("X_" + clean(k), f)
    for k, f in FIELD64.items(): emit("F_" + clean(k), f)
    for k, f in REC.items(): emit("R_" + clean(k), sorted(f, key=lambda x: x[1]))
    for k, f in (("EV", EVENT), ("ET", EV_TOKEN), ("HC", HOST_CMD), ("HA", HOST_ANS)): emit(k, f)
    for pre, d in (("REG", REGS), ("PKT", PKT), ("CLU", CLU)):
        for n, v in d.items():
            sv.append(f"    localparam int {pre}_{n} = 'h{v:X};")
            h.append(f"#define {pre}_{n} 0x{v:X}")
    emit("TE", ENTRY)
    emit("RT", REQTAB)
    sv += ["endpackage", "/* verilator lint_on UNUSEDPARAM */", "`default_nettype wire"]
    (OUT / "soc_rec_pkg.sv").write_text("\n".join(sv) + "\n")
    (OUT / "soc_rec.h").write_text("\n".join(h) + "\n")
    md = []
    for k, f in {**REC, "table entry": ENTRY[1:], "request table": REQTAB, "event": EVENT, "host_cmd": HOST_CMD, "host_ans": HOST_ANS}.items():
        line = {}
        for n, b, w, _ in sorted(f, key=lambda x: x[1]):
            line.setdefault(b // 32, []).append(f"{n} {b % 32}+{w}")
        md.append(f"{k}: " + "; ".join(f"w{w} " + ", ".join(v) for w, v in line.items()))
    (OUT / "records.md").write_text("\n".join(md) + "\n")

#!/usr/bin/env python3
"""Checks the interface contract of the KV260 test, IF.md and if_ports.sv, against the image tool, the circuits, the shell, the reference and itself.

  python fpga/kv260_glm/if_check.py [--wp FOLDER] [--no-rtl] [--emit-c FILE] [--emit-sv FILE]      exit code 0: everything agrees, 1: not. Half a minute
  python fpga/kv260_glm/if_check.py --selftest [--wp FOLDER]                                       plants mistakes, one at a time; 1 if one is not found. Some minutes

  numbers     every number followed by <!--name--> equals compute()[name]; a number with a thousands comma must have such a tag; no name of compute() is unused
  formulas    the python block of the page gives the places, sizes, rows, labels, token records and orders of the image tool's class Layout and of this file
  commands    the option parser of mkimage.py takes the command lines of the page, and they give the layout that the page means
  cites       `name` file:line stands for a port or signal of that name in rtl/, at that line
  registers   offsets aligned, unique and inside their block; bits of ERR unique; fields of ORDER, POINTS, CHUNK, ID as the formulas and circuits have them
  memory      the areas of the memory plan do not overlap and begin at 4 KiB borders
  tables      every port of the tables of section 5 has the name, direction and width of if_ports.sv, and none is missing; parameters and settings of section 1 as there
  steps       section 6 runs on a model of registers and memory: nothing is used before it is there, nothing that a reset takes away is missed
  rules       small models of stop, shared reading and a stopped Ibex end in every case with the rules R1 to R8 that the page has
  reference   section 7 names everything that compare() of the reference asks of the object that mkcase.py gives it
  join        Verilator elaborates if_top_n and if_top_f with the patched circuits of package K and the modules of package S, without a word about if_ports.sv
--wp: folder with the worktrees image, kit, shell and ref, as long as they are not merged; default: the sibling folders image/, tools/, rtl/shell/, ref/. --no-rtl leaves `join` out and says so.
--emit-c and --emit-sv write register offsets, ERR bits and memory plan for the other packages. Needs numpy, and Verilator for `join`.
"""
import argparse
import random
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MIB = 1 << 20
HIDDEN, WIDTH, EXPERTS, LAYERS, CHOICES, NCH = 4096, 2048, 288, range(3, 45), 8, 16      # GLM-5.3-Flash and the 16 channels that were decided
PLACES, RAW_SLOTS, MAX_TOK, CHUNK, CHUNKS = 24, 128, 64, 2 * MIB, 256                    # chosen in the page, section 3
SERIAL = 96                                                                             # DEC_GAP: cycles from word pair to word pair of a flash channel
bad, KIND, MEANING = [], {}, {}


def check(ok, text):
    if not ok: bad.append(text)
    return ok


def compute(pages):
    """Every number of the page, from the shape of the model and the image tool's class"""
    lay = lambda layers, per: pages.Layout(HIDDEN, WIDTH, EXPERTS, layers, nch=NCH, stacks=1, per_window=per, pl_lg=4, blk_lg=10, lb_lg=9)
    one, all_ = lay([3], 1), lay(LAYERS, 42)
    gu, d = one.lane_pages
    piece, token = one.pages, one.pages * NCH * CHOICES
    c = dict(grps_gu=one.grps[0], grps_d=one.grps[1], units_gu=one.units[0], units_d=one.units[1], lane_gu=gu, lane_d=d, lane_both=gu + d, pages_gu=4 * gu, pages_d=4 * d,
             pad=sum(64 * p - b for p, b in zip(one.lane_pages, one.beats)), piece_pages=piece, piece_plain=piece * pages.DATA, piece_raw=piece * pages.RAW,
             expert_pages=piece * NCH, layer_pages=piece * EXPERTS, token_pages=token, token_plain=token * pages.DATA, token_raw=token * pages.RAW,
             raw=pages.RAW, data=pages.DATA, page_beats=pages.RAW // 16, plain_beats=pages.DATA // 16, queue=16, uart=50_000_000 // 115200, last_tok=MAX_TOK - 1, img1_bytes=one.size, img1_stride=one.stride, img42_bytes=all_.size, img42_stride=all_.stride,
             blk_pages=1 << one.blk_lg, row_w=23 - one.pl_lg, crc_zero=zlib.crc32(bytes(pages.DATA)), reg_limit=4096, timeout=50_000_000 // 10,
             chunks=CHUNKS, max_tok=MAX_TOK, tok_rec=pages.DATA + 256, hidden=HIDDEN, width=WIDTH, out_rec=4 * HIDDEN, x_words=HIDDEN // 16, h_words=WIDTH // 16, xa_words=1 << 9,
             beats_grp_gu=one.units[0] * 9, beats_grp_d=one.units[1] * 9, store_words=CHOICES * NCH * one.grps[1], store_bytes=CHOICES * NCH * one.grps[1] * 64,
             parts_tok=2 * CHOICES * NCH, orders_tok=2 * CHOICES * NCH + 2, piece_cycles=piece // 2 * 32 * SERIAL,
             places=PLACES, raw_slots=RAW_SLOTS, expert_plain=piece * NCH * pages.DATA, tok_per_load=PLACES // CHOICES)
    check(c["piece_raw"] <= MIB, "a raw piece does not fit into its slot of 1 MiB")
    check(c["x_words"] + 2 * c["h_words"] <= c["xa_words"], "activation RAM too small")
    # memory plan: areas in the order of the page
    c.update(sz_prog=65536, sz_tok=MAX_TOK * c["tok_rec"], sz_crcx=524288, sz_out=MAX_TOK * c["out_rec"], sz_plain=PLACES * c["expert_plain"], sz_raw=RAW_SLOTS * MIB)
    c["off_labcrc"] = 0x100000 + 4 * PLACES * c["expert_pages"]
    check(c["off_labcrc"] + 4 * NCH <= 0x100000 + c["sz_crcx"] and NCH * pages.DATA <= c["sz_out"], "no room for the label pages")
    plan = [("prog", 0, "sz_prog"), ("tok", 0x10000, "sz_tok"), ("crcx", 0x80000, "sz_crcx"), ("crcf", 0x100000, "sz_crcx"), ("out", CHUNK, "sz_out"), ("plain", 2 * CHUNK, "sz_plain")]
    plan.append(("raw", -(-(plan[-1][1] + c["sz_plain"]) // CHUNK) * CHUNK, "sz_raw"))
    end = 0
    for name, at, size in plan:
        check(at >= end and at % 4096 == 0, f"memory plan: {name} overlaps the area before it or is not aligned")
        c["off_" + name], end = at, at + c[size]
    c["plan_chunks"] = -(-end // CHUNK)
    c["plan_mib"] = c["plan_chunks"] * 2
    check(c["plan_chunks"] <= CHUNKS, "the chunk table is too short")
    c["max_places"] = min(c["sz_crcx"] // (4 * c["expert_pages"]), ((CHUNKS - 2) * CHUNK - c["sz_raw"]) // c["expert_plain"])
    check(PLACES <= min(c["max_places"], 256), "more places than the CRC area or place[7:0] can name")
    return c, one, all_


def numbers(text, c):
    used = set()
    for m in re.finditer(r"(0x[0-9A-Fa-f]+|\d[\d,]*)<!--(\w+)-->", text):
        used.add(m[2])
        got = int(m[1].replace(",", ""), 0)
        check(m[2] in c and c[m[2]] == got, f"{m[1]} is tagged {m[2]}, computed is {c.get(m[2])} (hex {c.get(m[2], 0):x})")
    prose = re.sub(r"```.*?```", "", text, flags=re.S)
    for m in re.finditer(r"(?<![\w,])\d{1,3}(?:,\d{3})+(?![\d,]*<!--)(?!\d)", prose): check(False, f"{m[0]} has no tag")
    for k in sorted(set(c) - used): check(False, f"{k} is computed but does not stand in the page")
    return len(used)


def formulas(text, c, one, all_, pages):
    blocks = re.findall(r"```python\n(.*?)```", text, re.S)
    if not check(len(blocks) == 1, "the page must have exactly one python block"): return
    f = {}
    exec(blocks[0], f)
    eq = lambda a, b, what: check(a == b, f"formula {what}: the page gives {a}, right is {b}")
    for name, want in (("RAW", pages.RAW), ("DATA", pages.DATA), ("PIECE", one.pages), ("LANE", sum(one.lane_pages)), ("NCH", NCH), ("EXPERTS", EXPERTS)): eq(f[name], want, name)
    rng = random.Random(1)
    for lay, per in ((one, 1), (all_, 42)):
        eq(f["stride"](per), lay.stride, "stride")
        eq(f["label_page"](per), lay.window_info(0)["pages"], "label_page")
        for _ in range(300):
            l, e, ch, q = rng.choice(lay.layers), rng.randrange(EXPERTS), rng.randrange(NCH), rng.randrange(one.pages)
            w, first = lay.window(l, e, ch)
            eq(f["place_in_image"](l, e, ch, q, 3, per), (w, first + q), "place_in_image")
            eq(f["file_offset"](w, first + q, per), lay.offset(w, first + q), "file_offset")
            check(lay.offset(w, first) % 4096 == 0, "a piece does not begin at a sector")
            plane, row = f["plane_row"](first + q)
            eq((plane, row & 1023), ((first + q) & 15, (first + q) >> 4 & 1023), "plane_row")
            eq(row << 4 | plane, first + q, "plane_row")
    img = "0123456789abcdef" * 4
    for w in range(NCH):
        info = one.window_info(w)
        eq(f["label_head"](w, info["layers"][0], img), bytes(one.label(w, img)[0][:32]), "label_head")
    # pages of PLAIN: page = {lane page, lane}; parts in the order of the image
    seen = set()
    for place in (0, 1, PLACES - 1):
        for ch in range(NCH):
            for q in range(one.pages): seen.add(f["plain_page"](place, ch, q))
            for part in (0, 1): eq(4 * f["lane_page"](place, ch, part), f["plain_page"](place, ch, 4 * one.lane_pages[0] * part), "lane_page")
    eq(len(seen), 3 * NCH * one.pages, "plain_page (one page for two places)")
    eq(f["plain_page"](1, 0, 0), one.pages * NCH, "plain_page (an expert)")
    eq(f["lane_page"](255, NCH - 1, 1) < 1 << 22, True, "lane_page (22 bits)")
    # results: the rows of the matrices that the image tool put into a group are the numbers that the page promises
    for ch in range(NCH):
        gu, d = (r.reshape(-1, 4, 8) for r in one.rows[ch])
        for g in range(one.grps[0]):
            w = f["hidden_word"](ch, g)
            for p in range(4):
                eq([16 * w + 4 * p + i for i in range(4)] + [WIDTH + 16 * w + 4 * p + i for i in range(4)], gu[g, p].tolist(), "hidden_word")
        for g in range(one.grps[1]):
            for p in range(4): eq([f["output"](ch, g, p, n) for n in range(8)], d[g, p].tolist(), "output")
    page = rng.randbytes(4096)
    eq(f["crc"](page), slow_crc(page), "crc")
    eq(f["crc"](bytes(4096)), c["crc_zero"], "crc")
    want = []                                                           # written again here from the table of ORDER, not copied from the block
    for t in range(6, 9):
        want.append(0x10000000 + t)
        for n in range(c["parts_tok"]): want.append(0x20000000 + (n // 16 % 2) * 256 + (n // 32) * 16 + n % 16)
        want.append(0x30000000 + t)
    eq(f["orders"](6, 3), want, "orders")
    eq(len(f["orders"](0, 1)), c["orders_tok"], "orders")
    # places: every token of a case has places that exist, and no two experts of a group share one
    for g in range(0, MAX_TOK, c["tok_per_load"]):
        p = [f["place"](t, k) for t in range(g, min(g + c["tok_per_load"], MAX_TOK)) for k in range(CHOICES)]
        check(len(set(p)) == len(p) and 0 <= min(p) and max(p) < PLACES, f"formula place: group of token {g} gets places {min(p)} to {max(p)}, there are {PLACES}")
    token, codes, scales = 47, [[rng.randrange(16) for _ in range(16)] for _ in range(c["x_words"])], [rng.randrange(256) for _ in range(c["x_words"])]
    gate, expert = [rng.randrange(1 << 16) for _ in range(8)], rng.sample(range(EXPERTS), 8)
    want = bytearray(c["tok_rec"])
    for i, (w, s) in enumerate(zip(codes, scales)):
        for n in range(8): want[16 * i + n] = w[2 * n] | w[2 * n + 1] << 4
        want[16 * i + 8] = s
    for k in range(8):
        for at, v in ((0, gate[k]), (16, token % 3 * 8 + k), (32, expert[k])): want[4096 + at + 2 * k:4098 + at + 2 * k] = v.to_bytes(2, "little")
    want[4144:4148] = token.to_bytes(4, "little")
    want[-4:] = slow_crc(want[:-4]).to_bytes(4, "little")
    eq(f["token_record"](token, [f["x_word"](*v) for v in zip(codes, scales)], gate, expert), bytes(want), "token_record")
    print(f"order list of one token: {c['orders_tok']} words, CRC-32 as u32 little endian {zlib.crc32(struct.pack(f'<{c['orders_tok']}I', *f['orders'](0, 1))):08x}")


def slow_crc(b):
    """bit by bit, as the circuit: polynomial 0x04C11DB7 reflected"""
    r = 0xFFFFFFFF
    for x in b:
        r ^= x
        for _ in range(8): r = r >> 1 ^ (0xEDB88320 if r & 1 else 0)
    return r ^ 0xFFFFFFFF


def commands(text, c, pages, mkimage):
    lines = [l for l in text.splitlines() if l.startswith("mkimage.py make")]
    if not check(len(lines) == 2, "the page must have two command lines of mkimage.py"): return
    for l, key in zip(lines, ("img1", "img42")):
        try: a = mkimage.options().parse_args(shlex.split(l)[1:])
        except SystemExit:
            check(False, f"mkimage.py does not take: {l}")
            continue
        check(a.scale == "round", f"{key}: --scale {a.scale}")
        try: lay = pages.Layout(HIDDEN, WIDTH, EXPERTS, mkimage.numbers(a.layers), a.channels, a.stacks, a.layers_per_window, a.plane_bits, a.page_bits, a.block_bits, a.stride)
        except ValueError as e:
            check(False, f"{key}: {e}")
            continue
        check((lay.size, lay.stride) == (c[key + "_bytes"], c[key + "_stride"]), f"{key}: the command line gives {lay.size} bytes, stride {lay.stride}")
        check((lay.nch, lay.pl_lg, lay.blk_lg, lay.lb_lg, lay.layers[0], lay.windows) == (NCH, 4, 10, 9, 3, NCH), f"{key}: the command line gives another layout")


def cites_of(text):
    cites = re.findall(r"`(\w+)` ([a-z][\w/]*):(\d+)", text)
    for name, path, line in cites:
        src = ROOT / "rtl" / f"{path}.sv"
        if not check(src.is_file(), f"{path}.sv is not there"): continue
        rows = src.read_text().splitlines()
        code = rows[int(line) - 1].split("//")[0] if int(line) <= len(rows) else ""
        kind = r"^\s*(input|output|localparam|parameter|logic)\b" if name not in ("st", "eo") else r"^\s*assign\b"
        check(re.search(kind, code) and re.search(rf"\b{name}\b", code), f"{name} is not declared at {path}.sv line {line}: {code.strip()[:80]}")
    check(len(cites) > 60, f"only {len(cites)} ports are cited: has the form of the citations changed?")
    return len(cites)


def registers(text):
    """-> {block: [(offset, name, count)]}, [(bit, name)]"""
    out, blocks = {}, {"4.1": ("KV", 0, 0x100), "4.2": ("KF", 0x100, 0x200), "4.3": ("KN", 0x100, 0x200)}
    parts = dict(re.findall(r"^### (4\.\d) [^\n]*\n(.*?)(?=^##)", text, re.S | re.M))
    if not check(set(parts) == {"4.1", "4.2", "4.3", "4.4"}, f"sections of the registers: {sorted(parts)}"): return out, []
    for sec, (pre, lo, hi) in blocks.items():
        regs, taken = [], {}
        for a, b, name, rw, what in re.findall(r"^\| (0x\w+)(?:-(0x\w+))? \| (\w+) \| (\w+) \| (.*) \|$", parts[sec], re.M):
            a, b = int(a, 16), int(b or a, 16)
            check(a % 4 == 0 and b % 4 == 0 and a <= b, f"{name}: offset 0x{a:x}")
            check(lo <= a and b < hi or name == "CHUNK" and (a, b) == (0x400, 0x400 + 4 * CHUNKS - 4), f"{name}: 0x{a:x} lies outside its block")
            check(rw in ("rw", "r", "w", "c"), f"{name}: kind {rw}")
            for o in range(a, b + 4, 4):
                check(o not in taken, f"{name} and {taken.get(o)} share 0x{o:x}")
                taken[o] = name
            for m in re.finditer(r"\[(\d+)(?::(\d+))?\]", what): check(int(m[2] or 0) <= int(m[1]) <= 31, f"{name}: field {m[0]}")
            regs.append((a, name, (b - a) // 4 + 1))
            KIND[name], MEANING[name] = rw, what
        rows = len(re.findall(r"^\| 0x", parts[sec], re.M))
        check(rows == len(regs) and len({n for _, n, _ in regs}) == rows, f"section {sec}: {rows} rows, {len(regs)} could be read")
        out[pre] = regs
    bits = [(int(b), n) for b, n in re.findall(r"^\| (\d+) \| (\w+) \| (?:both|N|F) \|", parts["4.4"], re.M)]
    check(len(bits) > 10 and len({b for b, _ in bits}) == len(bits) == len({n for _, n in bits}) and max(b for b, _ in bits) < 32, "bits of ERR")
    for v, s in re.findall(r"(0x\w+) \"(\w{4})\"", MEANING.get("ID", "")): check(int(v, 16).to_bytes(4, "big") == s.encode(), f"ID: {v} is not {s}")
    return out, bits


def fields(text, rtl):
    """Fields that no tag covers: as the formulas and the circuits have them"""
    f = {}
    exec(re.findall(r"```python\n(.*?)```", text, re.S)[0], f)
    o = MEANING.get("ORDER", "")
    bit = {n: (int(h), int(l or h)) for h, l, n in re.findall(r"\[(\d+)(?::(\d+))?\] (code|token|kind|k|channel)\b", o)}
    code = {n: int(v) for v, n in re.findall(r"(\d) (LOADX|PART|SUM)", o)}
    get = lambda w, n: w >> bit[n][1] & (1 << bit[n][0] - bit[n][1] + 1) - 1
    if check(set(bit) == {"code", "token", "kind", "k", "channel"} and len(code) == 3 and "0 gate+up, 1 down" in o, "ORDER: fields not readable"):
        w = f["orders"](5, 1)
        n = lambda i: 2 + i - 1
        check((get(w[0], "code"), get(w[0], "token")) == (code["LOADX"], 5) and (get(w[-1], "code"), get(w[-1], "token")) == (code["SUM"], 5), "ORDER: LOADX or SUM is not what orders() makes")
        for i, x in enumerate(w[1:-1]):
            check((get(x, "code"), get(x, "kind"), get(x, "k"), get(x, "channel")) == (code["PART"], i // 16 % 2, i // 32, i % 16), f"ORDER: part {i} is not what orders() makes")
    chunk = re.search(r"\[31\] valid, \[(\d+):0\] physical address >> (\d+)", text)
    check(chunk and (1 << int(chunk[2])) == CHUNK and int(chunk[1]) == 40 - int(chunk[2]) - 1, "entry of the chunk table")
    pt = [tuple(map(int, m)) for m in re.findall(r"\[(\d+):(\d+)\] exp_[iod]", MEANING.get("POINTS", ""))]
    check(len(pt) == 3 and all(h - l == 5 for h, l in pt), "POINTS: three numbers of six bits")
    top = re.search(r"1 to (\d+)<!--tok_per_load-->", MEANING.get("MB_TOKENS", ""))
    check(top and top[1] and int(top[1]) * CHOICES <= PLACES, "MB_TOKENS allows more tokens than PLAIN has places for")
    line = lambda path, n: (rtl / path).read_text().splitlines()[n - 1]
    st = re.search(r"`r_user\[(\d+:\d+)\]` \(`st` hbf_rd_lane_ctl:(\d+)\)", text)
    check(st and f"[{st[1]}]" in line("hbf_rd_lane_ctl.sv", int(st[2])), "status bits of r_user")
    eo = re.search(r"`eo_i` = exp_o - (\d+) \(`eo` vec/swiglu_q4:(\d+)\)", text)
    check(eo and f"10'd{eo[1]};" in line("vec/swiglu_q4.sv", int(eo[2])), "offset of eo_i")
    page = re.search(r"pages beyond 2\^(\d+)", text)
    check(page and re.search(rf"PAGE_W\s*= {page[1]};", (rtl / "hbf/hbf_pkg.sv").read_text()), "pages of a channel")
    check("beat b asks for words 2b and 2b+1" in text and "[575:0] = word 2b" in text, "words of a beat of nd_*")


def header(sv, module):
    """{port: (direction, widths)} of a module of if_ports.sv"""
    m = re.search(rf"^module {module}\b(.*?)^\);", sv, re.S | re.M)
    return {n: (d, w.replace(" ", "")) for d, w, n in re.findall(r"^\s*(input|output)\s+(?:wire|logic)\s*((?:\[[^\]]*\])*)\s*(\w+)", m[1].split(") (", 1)[-1], re.M)} if m else {}


def tables(text, sv, c):
    """section 5 against the headers of if_ports.sv, section 1 against the instances there"""
    parts = re.findall(r"^### 5\.\d+ (\w+) \([^\n]*\n(.*?)(?=^##)", text, re.S | re.M)
    new = [m for m in re.findall(r"^module (\w+)", sv, re.M) if not m.startswith("if_top")]
    check(sorted(n for n, _ in parts) == sorted(new), f"modules of section 5 {sorted(n for n, _ in parts)}, of if_ports.sv {sorted(new)}")
    count = 0
    for name, body in parts:
        have, want = {}, header(sv, name)
        for cell in re.findall(r"^\| ([^|]*`[^|]*) \|", body.split("| Inside |")[0], re.M):
            waiting = []
            for p, w, d in re.findall(r"`(\w+)((?:\[[^\]]*\])*)`|\b(in|out)\b", cell):
                if p: waiting.append((p, w))
                else:
                    for q, v in waiting: have[q] = ("input" if d == "in" else "output", v)
                    waiting = []
            check(not waiting, f"{name}: no direction for {waiting}")
        for p in sorted(set(have) | set(want) - {"clk", "rst_n"}): check(have.get(p) == want.get(p), f"{name}.{p}: the page says {have.get(p)}, if_ports.sv {want.get(p)}")
        count += len(have)
    num = lambda s: int(re.sub(r"^\d+'[dbh]", "", s), 16 if "'h" in s else 10)
    inst = lambda m: re.search(rf"^    {m} #\((.*?)\) u_\w+ \((.*?)\);", sv, re.S | re.M)
    for m in ("m4_slice", "hbf_rd_core", "ctl_core"):
        row = re.search(rf"^\| `{m}` \| ([^|;]*)", text, re.M)
        page = {a: int(b) for a, b in re.findall(r"`(\w+)` (\d+)", row[1])} if row else {}
        code = {a: int(b) for a, b in re.findall(r"\.(\w+)\((\d+)\)", inst(m)[1])}
        check(page == code, f"parameters of {m}: the page says {page}, if_ports.sv {code}")
    rows = re.findall(r"^\| its settings \| ([^|]*)", text, re.M)
    for m, row in zip(("m4_slice", "hbf_rd_core"), rows):
        for a, b in re.findall(r"`(\w+)` (\d+)(?![\d<])", row):
            x = re.search(rf"\.{a}\(([^()]*)\)", inst(m)[2])
            check(x and num(x[1].replace("'0", "0")) == int(b), f"{m}: {a} is {b} in the page, {x and x[1]} in if_ports.sv")
    cfg = lambda a: [num(v) for v in re.search(rf"\.{a}\(\{{(.*?)\}}\)", inst("m4_slice")[2])[1].split(", ")]
    check([cfg("cfg_grps"), cfg("cfg_units"), cfg("cfg_pages")] == [[c["grps_d"], c["grps_gu"]], [c["units_d"], c["units_gu"]], [c["lane_d"], c["lane_gu"]]], "settings of m4_slice in if_ports.sv")
    check(f".strap(16'd{re.search(r'`strap` (.)', text)[1]})" in sv and all(v in sv for v in re.findall(r"0x(\w{8}) \"", MEANING["ID"])), "strap or ID in if_ports.sv")
    return count


def rules_of(text): return set(re.findall(r"^\| (R\d) \| ", text, re.M))


def steps(text, c, regs):
    """Runs the sequences of section 6. -> list of objections"""
    blocks = re.findall(r"```steps\n(.*?)```", text, re.S)
    if len(blocks) != 1: return ["no block of steps"]
    seqs, name, out = {}, None, []
    for raw in blocks[0].splitlines():
        line = raw.split("#")[0].rstrip()
        if not line: continue
        if not line.startswith(" "): name = line.split()[0].rstrip(":"); seqs[name] = []
        else: seqs[name].append((len(line) - len(line.lstrip()), line.strip()))
    say = lambda t: out.append(t) if t not in out else None
    keep = "R1" in rules_of(text)
    exists = {i: {n for p in ("KV", "K" + i) for _, n, _ in regs.get(p, [])} for i in "NF"}
    bases = dict(PROG_BASE="off_prog", TOK_BASE="off_tok", CRC_BASE="off_crcx", OUT_BASE="off_out", PLAIN_BASE="off_plain")
    s = dict(img=None, reg={}, did=set(), mem={}, quiet=False, group=None)

    def fresh(img): s.update(img=img, reg={"CTRL": "RESET"}, did=set(), quiet=False)

    def ready(what, cpu):
        r = s["reg"]
        if s["img"] != "N": say(f"{what}: image N is not loaded")
        for b, off in bases.items():
            if (b != "PROG_BASE" or cpu) and (r.get(b) is None or int(r[b], 16) != c[off]): say(f"{what}: {b} is {r.get(b)}, not 0x{c[off]:x}")
        for n, v in (("LIMIT", "1"), ("POINTS", "points"), ("CHUNK", "table"), ("TIMEOUT", str(c["timeout"]))):
            if r.get(n) != v: say(f"{what}: {n} is {r.get(n)}, not {v}")
        started(what)
        for m, by in (("PLAIN", ("Linux", "F")), ("CRCX", ("Linux",)), ("TOK", ("Linux",))):
            if s["mem"].get(m, (None, None))[0] not in by or s["mem"][m][1] != s["group"]: say(f"{what}: {m} does not hold this group")
        if "OUT" not in s["mem"]: say(f"{what}: OUT was not filled")

    def started(what):
        for n in ("wait STATUS.READY", "CNT_CLR", "ERR", "read ID", "read VERSION"):
            if n not in s["did"]: say(f"{what} without `{n}` before it")
        if s["reg"].get("CTRL") not in ("0", "CPU_RUN"): say(f"{what} while CTRL is {s['reg'].get('CTRL')}")

    def do(x, img):
        if m := re.fullmatch(r"do (\w+)(?: (N|F))?", x): return run(seqs.get(m[1], []), m[2] or img)
        if m := re.fullmatch(r"kv_image load (\w)", x):
            if s["img"]: say("an image is loaded over another one")
            return fresh(img)
        if x == "kv_image unload":
            if not s["quiet"]: say("unloaded without STOP and QUIET")
            return s.update(img=None, reg={}, did=set())
        if m := re.fullmatch(r"fill (\w+)", x): s["mem"][m[1]] = ("fill", s["group"]); return
        if m := re.fullmatch(r"data (\w+)", x):
            if m[1] == "RAW" and s["img"] != "F": say("RAW is filled without image F")
            if m[1] == "PLAIN" and s["m2"]: say("milestone 2: Linux writes weights")
            s["mem"][m[1]] = ("Linux", s["group"]); return
        if m := re.fullmatch(r"save (\w+)", x):
            s["saved"] = s["mem"].get(m[1], ("", ""))[0] == "N" and s["saw"]; return
        if not s["img"]: return say(f"`{x}`: no image is loaded")
        if m := re.fullmatch(r"read (\w+)", x):
            s["did"].add(x)
            if m[1] == "results": s["saw"] = bool(s["did"] & {"wait ORDER_DONE", "wait MB_STATE 0x33", "wait JOB_DONE"})
            return
        if m := re.fullmatch(r"wait (\w+)(?:\.(\w+)| (\w+))?", x):
            if m[1] not in exists[s["img"]]: say(f"wait {m[1]}: image {s['img']} has no such register")
            r = s["reg"].get("CTRL")
            if x == "wait STATUS.READY" and r not in ("0", "CPU_RUN"): say("READY never comes while RESET or STOP is 1")
            if x == "wait STATUS.QUIET": s["quiet"] = r == "STOP"
            if x == "wait MB_STATE 0x11" and (r != "CPU_RUN" or s["mem"].get("PROG", [""])[0] != "Linux" or s["reg"].get("PROG_BASE") is None): say("the Ibex has no program or does not run")
            if x == "wait MB_STATE 0x33" and "wait MB_CMD 0" not in s["did"]: say("MB_STATE may still be that of the run before")
            if x == "wait MB_STATE 0x33" and "MB_CMD" in s["did"] or x == "wait ORDER_DONE" and "ORDER" in s["did"]: s["mem"]["OUT"] = ("N", s["group"])
            if x == "wait JOB_DONE" and "JOB_PUSH" in s["did"]: s["did"].add("F wrote")
            s["did"].add(x); return
        m = re.fullmatch(r"(\w+) = (.+)", x)
        if not m: return say(f"`{x}` cannot be read")
        n, v = m.groups()
        if n not in exists[s["img"]]: return say(f"{n}: image {s['img']} has no such register")
        if KIND[n] not in ("rw", "w"): return say(f"{n} is of kind {KIND[n]} and cannot be written")
        if n == "CHUNK" and s["reg"].get("CTRL") != "RESET": say("CHUNK is written while RESET is 0")
        if n == "CTRL" and "RESET" == s["reg"].get("CTRL") and not keep: s["reg"] = {}       # without R1 everything written during RESET is lost
        if n in ("CNT_CLR", "ERR") and "wait STATUS.READY" not in s["did"]: say(f"{n} before READY")
        if n == "ORDER": ready("ORDER", False)
        if n == "MB_CMD":
            ready("MB_CMD", True)
            for q in ("wait MB_STATE 0x11", "MB_FIRST", "MB_TOKENS"):
                if q not in s["did"]: say(f"MB_CMD without `{q}` before it")
            s["did"].discard("wait MB_CMD 0")
        if n == "JOB_PUSH":
            started(n)
            for q in ("JOB_PAGE", "JOB_COUNT", "JOB_RAW", "JOB_OUT", "JOB_CRC"):
                if q not in s["did"]: say(f"JOB_PUSH without {q}")
            for q in ("CHUNK", "TIMEOUT"):
                if q not in s["reg"]: say(f"JOB_PUSH without {q}")
            if s["mem"].get("RAW") != ("Linux", s["group"]): say("JOB_PUSH without raw pages")
            if s["mem"].get("PLAIN") != ("fill", s["group"]): say("image F runs over an old PLAIN")
        s["reg"][n] = v
        s["did"].add(n)
        s["quiet"] = False

    def run(body, img):
        i = 0
        while i < len(body):
            ind, x = body[i]
            i += 1
            if x in ("groups:", "jobs:"):
                j = i
                while j < len(body) and body[j][0] > ind: j += 1
                for g in range(2) if x == "groups:" else (0,):
                    if x == "groups:":
                        s["group"] = g
                        s["did"] -= {"ORDER", "wait ORDER_DONE", "MB_CMD", "MB_FIRST", "MB_TOKENS", "wait MB_CMD 0", "wait MB_STATE 0x33"}
                    run(body[i:j], img)
                    if x == "groups:":
                        if s["mem"].get("OUT") != ("N", g): say(f"the results of group {g} are not waited for")
                i = j
                continue
            if m := re.match(r"(N|F): (.*)", x):
                if m[1] != img: continue
                x = m[2]
            if x == "do UNLOAD":
                if not s["did"] & {"read results"}: say("unloaded before the counters were read")
                if s["img"] == "F":
                    for q in ("F wrote", "read JOB_RESULT", "read CRCF"):
                        if q not in s["did"]: say(f"image F is unloaded without `{q}`")
                    s["mem"]["PLAIN"] = ("F", s["group"])
            do(x, img)

    if set(seqs) != {"LOAD", "UNLOAD", "M1A", "M1I", "M2"}: return [f"sequences {sorted(seqs)}"]
    for q in ("M1A", "M1I", "M2"):
        s.update(img=None, reg={}, did=set(), mem={}, quiet=False, group=None, m2=q == "M2", saved=False, saw=False)
        run(seqs[q], None)
        if s["img"]: say(f"{q} ends with an image loaded")
        if not s["saved"]: say(f"{q}: the results are not saved, or before their counters were read")
    return [f"steps: {t}" for t in out]


# ------------------------------------------------------------------------------------------------ rules R2 to R8: what happens without one of them
def stop_f(r2):
    """image F, one page: raw beats come in, plain beats follow, bursts of 16 go out. STOP in every cycle"""
    for at in range(0, 400, 3):
        raw = sent = owed = 0
        for t in range(900):
            plain = max(0, raw - 20) * 8 // 9
            if t < at:
                raw = min(288, raw + 1)
                if not owed and sent < 256 and (plain >= sent + 16 if r2 else plain > sent): owed = 16
            if owed and plain > sent: sent, owed = sent + 1, owed - 1
        if owed: return f"STOP in cycle {at}: a write burst waits for ever for {owed} beats"


def shared(r3, r4):
    """image N: commands of several users over one way, strictly in order. A command blocks all behind it until its taker can take it"""
    page = (["crc", "page"] if r4 else ["page", "crc"])
    asks = ([] if r3 else ["page without a slot"]) + ["loadx"] + page + ["loadx"]
    has = set()
    need = {"page": {"crc"}, "page without a slot": {"loadx"}}          # the last beat needs the CRC; a slot gets free only when the tile goes on, and it waits for x
    for a in asks:
        if need.get(a, set()) - has: return f"`{a}` holds the way and waits for `{(need[a] - has).pop()}` behind it"
        has.add(a)


def reset(r5):
    """RESET while users go on asking: a burst of 40 cycles every 15"""
    way, rst = [], 200
    for t in range(4000):
        way = [b - 1 for b in way if b > 1]
        if t % 15 == 0 and len(way) < 4 and not (r5 and t >= rst): way.append(40)
        if t >= rst and not way: return
    return "RESET waits for ever for QUIET"


def ibex(r6, r7, r8):
    """xu_cpu: the Ibex does a register access (6 cycles) and a PROG read (30 cycles, taken by the memory port after 8) in turn. In cycle `at` CPU_RUN falls, or halt rises, or
    the memory stops answering (halt would come only with TIMEOUT, long after the 4,096 cycles of a bus access); Linux asks one cycle later"""
    for why in ("CPU_RUN", "halt", "no memory"):
        for at in range(1, 90):
            kind, left, taken, linux, n, drop = None, 0, False, None, 0, False
            for t in range(4096):
                run = not (why == "CPU_RUN" and t >= at)
                halt = why == "halt" and t >= at
                if kind is None and run: kind, left, taken, n = ("prog" if n % 2 else "reg"), 30 if n % 2 else 6, False, n + 1
                if kind and not run and not r6: return f"CPU_RUN falls in cycle {t}: the access `{kind}` is cut off"
                if kind == "prog" and not taken:
                    taken = not halt and left <= 22
                    if halt and r8: kind = None
                    elif halt and left <= 22: left += 1                 # nobody takes it any more
                if kind and not (kind == "prog" and why == "no memory" and t >= at):
                    left -= 1
                    if left <= 0: kind = None
                if t > at and linux is None and not (kind == "reg" or kind == "prog" and not r7): linux = t
            if linux is None: return f"{why} in cycle {at}: Linux never gets to the registers"
            if kind == "prog" and why == "halt" and not r8: return f"halt in cycle {at}: the Ibex waits for ever"


def rules(text):
    r = rules_of(text)
    h = lambda n: n in r
    return [f"rules: {t}" for t in (stop_f(h("R2")), shared(h("R3"), h("R4")), reset(h("R5")), ibex(h("R6"), h("R7"), h("R8"))) if t]


def reference(text, ref):
    """what compare() and points ask of `loaded`"""
    src = (ref / "glm_moe_ref.py").read_text()
    body = re.search(r"^def compare\(.*?(?=^def )", src, re.S | re.M)
    asks = set(re.findall(r"\bloaded\.(\w+)", body[0]))
    sec = re.search(r"^## 7\..*?(?=^## 8)", text, re.S | re.M)[0]
    for a in sorted(asks): check(re.search(rf"`{a}(\(e\))?`", sec), f"compare() of the reference asks for loaded.{a}, section 7 does not name it")
    check(len(asks) >= 3, "compare() of the reference cannot be read")
    check(re.search(r"line 1: `image layer", sec) and re.search(r"two images are two sets", text), "nothing ties a case to its image")


def join(sv_file, prep, shell):
    """Verilator puts the ports of the contract together with the circuits"""
    if not shutil.which("verilator"): return ["join: no Verilator in the path (--no-rtl leaves this check out)"]
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        p = subprocess.run([sys.executable, "-B", prep, tmp / "set", "n_slice", "f_read", "ctl"], capture_output=True, text=True)
        if p.returncode: return [f"join: prep.py: {(p.stdout + p.stderr)[-300:]}"]
        files = [f"+incdir+{tmp}/set/{ln[1:]}" if ln[0] == "+" else f"{tmp}/set/{ln}" for ln in (tmp / "set/files.f").read_text().split()]
        for top in ("if_top_n", "if_top_f"):
            p = subprocess.run(["verilator", "--lint-only", "-Wall", "-Wno-fatal", "-Wno-DECLFILENAME", "-Wno-PINCONNECTEMPTY", "-DSYNTHESIS", "--top-module", top, *files,
                                *(shell / f"xs_{n}.sv" for n in ("chunks", "rd", "wr", "axil")), sv_file], capture_output=True, text=True, cwd=tmp)
            said = [ln for ln in p.stderr.splitlines() if ln.startswith("%") and (Path(sv_file).name in ln or ln.startswith("%Error"))]
            if p.returncode or said: out += [f"join {top}: {ln[:260]}" for ln in said[:6] or ["Verilator failed"]]
    return out


def emit(regs, bits, c, path, sv):
    line = (lambda n, v: f"    localparam logic [31:0] {n} = 32'h{v:08X};") if sv else (lambda n, v: f"#define {n} 0x{v:08X}u")
    rows = [line(f"{p}_{n}", a) for p, r in regs.items() for a, n, _ in r] + [line(f"ERR_{n}", 1 << b) for b, n in bits]
    rows += [line(k.upper(), c[k]) for k in sorted(c) if k.startswith(("off_", "sz_")) or k in ("tok_rec", "out_rec", "piece_pages", "piece_raw", "expert_plain", "places", "raw_slots", "max_tok")]
    head = "// Made by if_check.py from IF.md. Do not edit."
    path.write_text("\n".join([head, "package kv_if_pkg;", *rows, "endpackage", ""] if sv else [head, "#pragma once", *rows, ""]))


def examine(text, sv_file, a):
    """-> line that says what was compared; objections are in `bad`"""
    import mkimage
    import pages
    bad.clear(); KIND.clear(); MEANING.clear()
    sv = sv_file.read_text()
    c, one, all_ = compute(pages)
    n = numbers(text, c)
    formulas(text, c, one, all_, pages)
    commands(text, c, pages, mkimage)
    p = cites_of(text)
    regs, bits = registers(text)
    fields(text, ROOT / "rtl")
    q = tables(text, sv, c)
    bad.extend(steps(text, c, regs) + rules(text))
    reference(text, a.ref)
    if not a.no_rtl: bad.extend(join(sv_file, a.prep, a.shell))
    return regs, bits, c, f"{n} different numbers, {p} places in rtl/, {q} ports, {sum(len(r) for r in regs.values())} registers, {len(bits)} bits of ERR, steps, rules" + ("; JOIN WITH THE CIRCUITS NOT CHECKED" if a.no_rtl else ", join")


def selftest(a):
    """One mistake at a time, in copies"""
    text, sv = a.page.read_text(), a.ports.read_text()
    jobs = [("page", x, y) for x, y in MISTAKES]
    block = re.search(r"```steps\n(.*?)```", text, re.S)[1]
    lines = block.splitlines()
    for i, ln in enumerate(lines):
        if ln.startswith(" ") and not ln.split("#")[0].rstrip().endswith(":"): jobs.append(("page", block, "\n".join(lines[:i] + lines[i + 1:]) + "\n"))
    for ln in text.splitlines():
        if re.match(r"\| R\d \| ", ln): jobs.append(("page", ln + "\n", ""))
    jobs += [("sv", x, y) for x, y in PORT_MISTAKES]
    missed = rtl_runs = 0
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "if_ports.sv"
        for where, x, y in [("page", "", "")] + jobs:
            src = text if where == "page" else sv
            if x and src.count(x) < 1:
                print("NOT THERE", x[:80]); missed += 1
                continue
            f.write_text(sv if where == "page" else sv.replace(x, y, 1))
            a2 = argparse.Namespace(**{**vars(a), "no_rtl": where == "page"})
            try: examine(text.replace(x, y, 1) if where == "page" and x else text, f, a2)
            except Exception as e: bad.append(f"{type(e).__name__}: {e}")
            rtl_runs += where == "sv"
            ok = bool(bad) == bool(x)
            missed += not ok
            diff = y if x != block else next(ln.strip() for i, ln in enumerate(lines) if "\n".join(lines[:i] + lines[i + 1:]) + "\n" == y)
            if not ok or a.verbose: print("found " if ok else "MISSED", repr((diff or x)[:70]), "->", (bad or ["nothing"])[0][:150])
    print(f"{'FAIL' if missed else 'PASS'} selftest: {len(jobs)} mistakes planted one at a time, {missed} not found; {rtl_runs} of them in if_ports.sv with Verilator")
    return int(missed > 0)


MISTAKES = [
    # numbers, formulas, commands, places
    ("995,328<!--piece_raw", "995,382<!--piece_raw"), ("0x14800000<!--", "0x14000000<!--"), ("0xC71C0011", "0xC71C0010"), ("There is no gap between", "There are 1,234 gaps between"),
    ("NCH, EXPERTS = 4608", "NCH, EXPERTS = 4609"), ("PIECE + 1) // 8) * 8", "PIECE) // 8) * 8"), ("return page & 15, page >> 4 ", "return page & 15, page >> 5 "),
    ("(36 if part else 0)", "(18 if part else 0)"), ("return group * NCH + channel ", "return channel * 8 + group "), ("8 * lane + n ", "4 * lane + n "),
    ("for kind in (0, 1) for c in range(NCH)]", "for c in range(NCH) for kind in (0, 1)]"), ("--stacks 1 --plane-bits 4", "--stacks 2 --plane-bits 4"), ("--scale round\nmk", "--scale factor\nmk"),
    ("`ar_addr` m4_slice:65", "`ar_addr` m4_slice:64"), ("| 0x128 | PG_GOOD", "| 0x124 | PG_GOOD"), ("| 9 | LANE", "| 8 | LANE"), ("| 0x400-0x7FC", "| 0x400-0x7F8"),
    # the mistakes that the first version of this program did not see
    ("`PL_LG` 4, `BLK_LG` 10", "`PL_LG` 5, `BLK_LG` 10"), ("`DEC_GAP` 96, `FPGA`", "`DEC_GAP` 80, `FPGA`"), ("`TAG_W` 8; the rest", "`TAG_W` 7; the rest"), ("`RAM_LG` 15", "`RAM_LG` 14"),
    ("`ar_addr[3:0][35:0]`", "`ar_addr[3:0][31:0]`"), ("`nq_data[1:0][1151:0]`", "`nq_data[1:0][575:0]`"), ("`tk_x[8:0]`", "`tk_x[7:0]`"), ("`y_data[3:0][7:0][57:0]`", "`y_data[3:0][7:0][47:0]`"),
    ("[18:0] physical address >> 21", "[17:0] physical address >> 21"), ("1 LOADX, 2 PART", "2 LOADX, 1 PART"), ("[6:4] k, [3:0] channel", "[7:5] k, [4:0] channel"),
    ("beat b asks for words 2b and", "beat b asks for words b and"), ("r_user[5:2]", "r_user[8:5]"), ("0x4B564631", "0x4B564632"), ("| LIMIT | rw |", "| LIMIT | r |"), ("<8H8H8HI", "<8I8H8HI"),
    ("exp_o - 254", "exp_o - 127"), ("pages beyond 2^23", "pages beyond 2^22"), ("`cfg_cecc_thr` 7", "`cfg_cecc_thr` 3"),
    # the repaired points
    ("return token % 3 * 8 + k", "return token * 8 + k"), ("1 to 3<!--tok_per_load-->: one group", "1 to 64<!--max_tok-->: one group"), ("for t in range(first, first + tokens)", "for t in range(tokens)"),
    ("N: LIMIT = 1", "N: LIMIT = 0"), ("line 1: `image layer", "line 1: `layer"), ("**The two images are two sets.**", "Layer 3 has the same cells in both."),
    ("`values(e)` = the same", "the same"), ("`sha` = a dict", "a dict"), ("`reg_late` in, `reg_ready`", "`reg_ready`"), ("`rc_ready[NR-1:0]` out |", "`rc_ready[NR-1:0]` in |"),
    ("data CRCX                           # from IMAGE.crc, never from CRCF", "data PLAIN"), ("JOB_RESULT | r |", "JOB_RESULT | q |"),
    ("CTRL = STOP ", "CTRL = RESET"), ("N: OUT_BASE = 0x200000", "N: OUT_BASE = 0x400000"), ("| 0x198 | MB_FIRST | rw |", "| 0x198 | MB_FIRST | r |"),
]
PORT_MISTAKES = [
    ("input  wire  [28:0]             wc_beats", "input  wire  [15:0]             wc_beats"), ("logic [21:0]        pt_page;", "logic [20:0]        pt_page;"), (".ENT_LG(8), .PA_W(40)) u_chunks", ".ENT_LG(10), .PA_W(40)) u_chunks"),
    (".FPGA(1)", ".ID_BRAM(1)"), (".nq_valid, .nq_data, .bq_own", ".nq_valid, .bq_own"), ("logic [1:0][18:0]   nc_row;", "logic [1:0][15:0]   nc_row;"), (".TAG_W(8)) u_slice", ".TAG_W(7)) u_slice"),
]


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--wp", type=Path, help="folder with the worktrees image, kit, shell, ref"); a.add_argument("--page", type=Path, default=HERE / "IF.md"); a.add_argument("--ports", type=Path, default=HERE / "if_ports.sv")
    a.add_argument("--no-rtl", action="store_true"); a.add_argument("--selftest", action="store_true"); a.add_argument("--verbose", action="store_true")
    a.add_argument("--emit-c", type=Path); a.add_argument("--emit-sv", type=Path)
    a = a.parse_args()
    at = lambda name: a.wp.resolve() / name / "fpga/kv260_glm" if a.wp else HERE
    a.image, a.prep, a.shell, a.ref = at("image") / "image", at("kit") / "tools/prep.py", at("shell") / "rtl/shell", at("ref") / "ref"
    need = [a.image / "pages.py", a.ref / "glm_moe_ref.py"] + ([] if a.no_rtl else [a.prep, a.shell / "xs_rd.sv"])
    if miss := [str(f) for f in need if not f.is_file()]:
        print("not there:", ", ".join(miss), "- give the folder of the worktrees with --wp; --no-rtl needs neither kit nor shell")
        return 1
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(a.image))
    if a.selftest: return selftest(a)
    regs, bits, c, said = examine(a.page.read_text(), a.ports, a)
    for b in list(dict.fromkeys(bad))[:20]: print("FAIL ", b)
    if bad:
        print(f"FAIL if_check: {len(bad)} disagreements")
        return 1
    if a.emit_c: emit(regs, bits, c, a.emit_c, False)
    if a.emit_sv: emit(regs, bits, c, a.emit_sv, True)
    print("PASS if_check:", said)
    return 0


if __name__ == "__main__":
    sys.exit(main())

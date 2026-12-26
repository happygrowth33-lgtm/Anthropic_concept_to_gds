#!/usr/bin/env python3
"""List every way from one clock or reset domain of the base die to another, and complain about each one that has no method.

  python tb/hbf_die/cdc.py            the list, kept in results/hbf_die_cdc.json; then the planted holes, which it must find
  PLANT=0                             without the planted holes
  python tb/hbf_die/cdc.py stale      was the kept list made with other circuits than those of today? (exit code 1)
  ADAPTER, BUILD_ROOT, RESULTS        as for run.py; YOSYS (default yowasp-yosys) must know read_slang

The sources are made into a netlist of flip-flops and gates. Adapter, link core, flash channel and the registers on the way to
the core dies are black boxes: each has one clock and one reset, so nothing can cross inside them. From the input of every
flip-flop, every reset and every black box the logic is followed back to the flip-flops it comes from. Rules:
  another clock     only into the first flip-flop of an hbf_sync, straight from a flip-flop or a pin, or from register to
                    register inside an hbf_sync_bus or hbf_sync_req (they say when the number stands still)
  another reset     from a part that can be reset while the reader works on: only through an hbf_sync_iso that the `on` of
                    this part closes; data without such a gate stand in the table PAYLOAD with the valid that has one
  `on` of a part    has the reset of this part
  reset inputs      straight from a flip-flop of the same clock; from another clock or a pin only into an hbf_sync_rst
  reference clock   on the way between hbf_die_aon in the middle of the die and the strips, up to 5 mm: what goes out has to leave with
                    the falling edge, beside its clock. What comes back may take longer than a period, so it is taken like a level of
                    another clock, by an hbf_sync; what stands still until such a level has passed is in the table STILL
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from run import MINE, OUT, PKG, ROOT, UCIE

WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbf_die")) / "cdc"
YOSYS = os.environ.get("YOSYS", "yowasp-yosys")
TOP, NCH = "hbf_base_die", 2
sys.setrecursionlimit(100_000)

BOXES = {"ucie_adapter_wrap": "adp", "hbf_link_dev": "link", "hbf_channel": "ch", "hbf_die_chain": "ch"}       # and the reset domain of each
# How long a part lives: whoever is reset takes everything to its left along. dip: registers that the supplies clear at any moment.
RANK = {"adp": 0, "link": 1, "ch": 2, "sb": 3, "aon": 3, "por": 4, "dip": 4}
ROOTS = {"u_por.rst_n": "por", "u_aon.cmd.lived": "por", "u_rst.aon_rst_n": "aon", "u_aon.o_aon_rst_n": "aon", "u_rst.sb_rst_n": "sb", "u_aon.o_sb_rst_n": "sb",
         "u_rst_sb.rst_n": "sb", "u_rst_ch.rst_n": "ch", "u_rst_way.q": "ch", "u_rst_link.rst_n": "link", "u_rst_adp.rst_n": "adp"}
# Signals that open an hbf_sync_iso, and the part whose reset they announce. `open` of the gate falls a cycle after l_link; the
# assertion a_gate in hbf_base_die_ch says that it is low in time.
ON = {"l_adp": "adp", "l_link": "link", "l_ch": "ch", "open": "link"}
ON_FLOP = r"\.u_on_(adp|link|ch)\.g_bit\[0\]\.u_ff\.(meta|q)$"
# Ports of the die: clock (None: comes at any time) and reset domain of what is outside
PINS = {"por_n": (None, "por"), "resetsb_n": (None, "por"), "resetbd_n": (None, "por"), "strap": (None, "por"), "chipid": (None, "por"),
        "vdd_ok": (None, "dip"), "tj": ("refclk", "por"), "r_pl_cfg": ("lclk", "sb"), "r_pl_cfg_vld": ("lclk", "sb"),
        "r_pl_cfg_crd": ("lclk", "sb"), "r_pl_": ("lclk", "adp"), "n": ("lclk", "por")}
PAYLOAD = [  # from, to, why the numbers may pass without a gate
    (r"u_adapter\.pl_data", r"u_link\.pl_data", "taken only with pl_valid, which passes the gate in hbf_base_die_fdi"),
    (r"u_link\.(ar|aw)_(id|addr|len|user)|u_link\.w_(data|last)", r"u_channel\.", "taken only with ar_valid, aw_valid, w_valid, which pass u_iso_rd, u_iso_wr"),
    (r"u_channel\.sb_(rdata|err)", r"u_sbreg\.(d|ts|sc|merged)$", "looked at only with sb_ack, which passes u_iso_ch"),
    (r"u_channel\.ao_(we|addr|wdata)", r"u_sbreg\.aq_(we|addr|wdata)$|u_sbreg\.aq_valid$", "looked at only with ao_valid, which passes u_iso_ch"),
    (r"u_adapter\.r_lp_cfg", r"u_mux\.(a_mem.*|a_end)$", "taken only with r_lp_cfg_vld, which passes u_iso"),
]
STILL = [  # from a strip, to the middle, why the bits may take their time
    (r"\.u_rq\.g_bit\[[12]\]\.u_ff\.q$", r"^u_aon\.u_rst\.",
     "type of a reset: stands still before rq_valid has passed its hbf_sync, and until the next request"),
    (r"\.u_aq\.d_q$", r"^u_aon\.u_aon\.", "register access: address and data stand still before aq_valid has passed its hbf_sync, and until the answer"),
]
ALONE = [  # registers and pins of several bits that pass an hbf_sync, and why their bits may arrive in different cycles
    (r"\.k_level$", "every bit is a level of its own"),
    (r"\.k_type$", "looked at once, a cycle after its request has been seen: then both bits are there"),
    (r"^pin (strap|chipid)$", "looked at once, when the sideband comes out of its reset; the board holds them still at that time"),
]
HOLES = [  # name, file, text, what stands there instead, and so on: each one a crossing without a method
    # The first hbf_sync of these levels, in the strip, alone is no crossing without a method: the one in the middle of the die is enough.
    ("run of a strip taken without a synchroniser", "hbf_die_aon.sv", "hbf_sync #(.W(14)) u_sync (",
     "logic run_s;\n        assign run[c] = rsp[c].run;\n        hbf_sync #(.W(14)) u_sync (", " run[c], fatal[c], stopped[c]", " run_s, fatal[c], stopped[c]"),
    ("logic before a synchroniser", "hbf_base_die_ch.sv", ".d({k_req, k_type, k_quiet})", ".d({k_req && !k_quiet, k_type, k_quiet})"),
    ("temperature as single bits", "hbf_base_die_ch.sv",
     "hbf_sync_bus #(.W(8)) u_tj (.s_clk(refclk), .s_rst_n(aon_rst_n), .s_d(tj), .d_clk(lclk), .d_rst_n(rst_sb_n), .d_q(c_tj));",
     "hbf_sync #(.W(8)) u_tj (.clk(lclk), .rst_n(rst_sb_n), .d(tj), .q(c_tj));"),
    ("connection signal of the other clock", "hbf_base_die_ch.sv", ".rst_n(rst_sb_n), .adp_on(l_adp), .ch_on(l_ch),",
     ".rst_n(rst_sb_n), .adp_on(adp_on), .ch_on(l_ch),"),
    ("reset of the other clock", "hbf_base_die_ch.sv", "u_link (.clk(lclk), .rst_n(rst_link_n),", "u_link (.clk(lclk), .rst_n(link_rst_n),"),
    ("logic in a reset", "hbf_base_die_ch.sv", "u_adapter (\n        .clk(lclk), .rst_n(rst_adp_n),",
     "u_adapter (\n        .clk(lclk), .rst_n(rst_adp_n && l_adp),"),
    ("answer of the always-on registers past the bridge", "hbf_base_die_ch.sv", ".aq_wdata(s_wdata), .aq_rdata(s_rdata),",
     ".aq_wdata(s_wdata), .aq_rdata(aq_rdata),"),
    ("interrupt of a channel in reset", "hbf_sbreg.sv",
     "hbf_sync_iso #(.W(3)) u_iso_ch (.on(ch_on), .d({sb_ack, ao_valid, irq}), .q({c_sb_ack, c_ao_valid, c_irq}));",
     "hbf_sync_iso #(.W(2)) u_iso_ch (.on(ch_on), .d({sb_ack, ao_valid}), .q({c_sb_ack, c_ao_valid}));\n    assign c_irq = irq;"),
    ("commands of a link in reset", "hbf_base_die_ch.sv", ".on(open[0][p]), .d({l_ar_valid[p], l_r_ready[p]})", ".on(1'b1), .d({l_ar_valid[p], l_r_ready[p]})"),
    ("gate closed by the wrong part", "hbf_base_die_fdi.sv", ".on(adp_on),", ".on(rst_n),"),
    ("gate of the multiplexer always open", "hbf_sbreg_mux.sv", "else        on <= adp_on;", "else        on <= 1'b1;"),
    ("counters of an adapter in reset", "hbf_base_die_ch.sv", "u_iso_lk (.on(l_adp),", "u_iso_lk (.on(l_link),"),
    ("pins without a synchroniser", "hbf_die_aon.sv", "hbf_sync #(.W(7)) u_pins (.clk, .rst_n(s_por_n), .d({strap, chipid}), .q({s_strap, s_chipid}));",
     "assign {s_strap, s_chipid} = {strap, chipid};"),
    ("dip of the supplies without a synchroniser", "hbf_die_aon.sv", "hbf_sync #(.W(1)) u_vdd  (.clk, .rst_n(s_por_n), .d(vdd_held), .q(supplies));",
     "assign supplies = vdd_held;"),
    ("power-on reset that ends at any time", "hbf_die_aon.sv", "hbf_sync_rst      u_por  (.clk, .arst_n(por_n),  .srst_n(1'b1), .rst_n(s_por_n));",
     "assign s_por_n = por_n;"),
    ("connected although the part may be in reset", "hbf_base_die_ch.sv", "u_on_adp  (.clk(lclk), .rst_n(rst_adp_n),",
     "u_on_adp  (.clk(lclk), .rst_n(rst_sb_n),"),
    ("tables flag of the other clock", "hbf_base_die_ch.sv", ".rst_n(rst_chan_n), .cold(c_cold),", ".rst_n(rst_chan_n), .cold(cold),"),
    ("first life told in the other clock", "hbf_base_die_ch.sv", ".first(!c_lived),", ".first(!lived),"),
    ("sent to the strips with the rising edge", "hbf_die_aon.sv", "always_ff @(negedge clk) begin\n        o_tj ",
     "always_ff @(posedge clk) begin\n        o_tj "),
    ("commands sent with the rising edge", "hbf_die_aon.sv", "always_ff @(negedge clk or negedge s_por_n)\n            if",
     "always_ff @(posedge clk or negedge s_por_n)\n            if"),
    ("request of a strip taken without a synchroniser", "hbf_die_aon.sv", "assign aq_valid = asked & ~answered;",
     "for (genvar c = 0; c < NCH; c++) begin : raw\n        assign aq_valid[c] = rsp[c].aq_valid && !answered[c];\n    end"),
]


def texts():
    """(file, what the check reads of it)"""
    boxes = [UCIE / "rtl/ucie/ucie_adapter_wrap.sv", ROOT / "rtl/link/hbf_link_dev.sv", ROOT / "rtl/hbf/hbf_channel.sv", ROOT / "rtl/hbf/hbf_die_chain.sv"]
    files = [UCIE / "rtl/ucie/ucie_adapter_pkg.sv", *PKG, ROOT / "rtl/hbf/hbf_boot_pkg.sv", *boxes]
    files += [f for f in MINE if f.stem not in ("hbf_sbreg_host", "hbf_die_chain", "hbf_die_pins")]
    for f in files:
        text = f.read_text()
        if f in boxes:                                  # ports only
            m = text.index(f"module {f.stem}")
            text = text[:text.index("\n);", m) + 3] + "\nendmodule\n"
        yield f, text


def made_from():
    """Check sum of the circuits without comments and white space, and of this script."""
    return hashlib.sha256("".join([" ".join(re.sub(r"//.*", "", t).split()) for _, t in texts()] + [Path(__file__).read_text()]).encode()).hexdigest()[:8]


def netlist(folder, hole=None):
    """Flat netlist and the type of every instance."""
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    files = []
    for f, text in texts():
        files.append(f)
        if hole and f.name == hole[1]:
            for old, new in zip(hole[2::2], hole[3::2]):
                assert text.count(old) == 1, f"{hole[0]}: pattern found {text.count(old)} times"
                text = text.replace(old, new)
        (folder / f.name).write_text(text)
    read = f"read_slang --threads 1 --top {TOP} -G NCH={NCH} -G PL_LG=4 " + " ".join(f"--blackboxed-module {b}" for b in BOXES)
    names = " ".join(f.name for f in files)
    (folder / "hier.ys").write_text(f"{read} --keep-hierarchy {names}\nwrite_json hier.json\n")
    (folder / "flat.ys").write_text(f"{read} {names}\nproc\nmemory_collect\nmemory_map\nopt_clean\nwrite_json flat.json\n")
    for s in ("hier", "flat"):                          # the local yosys sees only the folder it runs in
        p = subprocess.run([YOSYS, "-q", f"{s}.ys"], cwd=folder, capture_output=True, text=True)
        assert p.returncode == 0, p.stdout + p.stderr
    kinds = dict(m.split(f"${TOP}.", 1)[::-1] for m in json.loads((folder / "hier.json").read_text())["modules"] if f"${TOP}." in m)
    return json.loads((folder / "flat.json").read_text())["modules"][TOP], kinds


class Net:
    BITWISE = {"$and", "$or", "$xor", "$xnor", "$not", "$mux", "$bwmux", "$pos"}
    FLOPS = {"$dff": None, "$aldff": "ALOAD", "$adff": "ARST"}

    def __init__(self, folder, hole=None):
        self.m, self.kinds = netlist(folder, hole)
        self.name = {}                                  # of a bit: the shortest one it has
        for n, w in self.m["netnames"].items():
            if not w.get("hide_name"):
                for i, b in enumerate(w["bits"]):
                    full = n if len(w["bits"]) == 1 else f"{n}[{i}]"
                    if b not in self.name or len(full) < len(self.name[b]):
                        self.name[b] = full
        self.driver, self.flops, self.boxes = {}, [], []
        for n, c in self.m["cells"].items():
            if c["type"] in BOXES:
                self.boxes.append((n, c))
            elif c["type"] in self.FLOPS:
                self.flops.append((n.removeprefix("$driver$"), c))
            else:
                assert c["type"].startswith("$") and "dff" not in c["type"] and "latch" not in c["type"], c["type"]
            for p, d in c["port_directions"].items():
                if d == "output":
                    for i, b in enumerate(c["connections"][p]):
                        self.driver[b] = (n, c, p, i)
        self.ports = {b: (p, i) for p, v in self.m["ports"].items() if v["direction"] == "input" for i, b in enumerate(v["bits"])}
        self.gate = {}                                  # output of an hbf_sync_iso -> its instance and its input
        for path, kind in self.kinds.items():
            if kind == "hbf_sync_iso":
                q, d = (self.m["netnames"][f"{path}.{x}"]["bits"] for x in "qd")
                self.gate.update({b: (path, d[i]) for i, b in enumerate(q)})
        self.memo = {}

    def home(self, flop):
        """Instance in which a register stands, and its type."""
        while "." in flop:
            flop = flop.rsplit(".", 1)[0]
            if flop in self.kinds:
                return flop, self.kinds[flop]
        return "", TOP

    def before(self, bit):
        """Input bits on which an output of a gate depends."""
        _, c, _, i = self.driver[bit]
        con, t = c["connections"], c["type"]
        ins = {p: b for p, b in con.items() if c["port_directions"][p] == "input"}
        w = len(con["Y"])
        if t in self.BITWISE:
            return [b[min(i, len(b) - 1)] for p, b in ins.items() if p in "AB" or t == "$bwmux"] + (con["S"] if t == "$mux" else [])
        if t in ("$pmux", "$bmux", "$demux"):
            return [x for p in "AB" if p in ins for x in (ins[p][i % len(ins[p])::w] if t != "$demux" else [ins[p][i % len(ins[p])]])] + con["S"]
        return [x for b in ins.values() for x in b]

    def sources(self, bit):
        """All (register or pin, gates on the way, straight wire) from which a bit comes."""
        if bit in self.memo:
            return self.memo[bit]
        self.memo[bit] = frozenset()                    # a loop of gates would end here; Verilator finds those
        if isinstance(bit, str):
            out = frozenset()                           # constant
        elif bit in self.gate:
            path, d = self.gate[bit]
            on = self.m["netnames"][f"{path}.on"]["bits"][0]
            out = frozenset((s, g | {path}, w) for s, g, w in self.sources(d)) | frozenset((s, g, False) for s, g, w in self.sources(on))
        elif bit in self.ports:
            out = frozenset({(("pin", *self.ports[bit]), frozenset(), True)})
        else:
            n, c, p, i = self.driver[bit]
            if c["type"] in BOXES:
                out = frozenset({(("box", n, p, i), frozenset(), True)})
            elif c["type"] in self.FLOPS:
                out = frozenset({(("flop", n.removeprefix("$driver$"), c["connections"]["Q"].index(bit)), frozenset(), True)})
            else:
                out = frozenset((s, g, False) for x in self.before(bit) for s, g, _ in self.sources(x))
        self.memo[bit] = out
        return out

    # ------------------------------------------------------------ domains
    def root(self, bit):
        """The only thing a clock or a reset comes from, or None."""
        src = self.sources(bit)
        return next(iter(src)) if len(src) == 1 else None

    def clock(self, bit):
        s = self.root(bit)
        if s and s[0][0] == "box" and s[0][2] == "pins_clk":        # the channel sends its own clock along
            return self.clock(self.m["cells"][s[0][1]]["connections"]["clk"][0])
        assert s and s[0][0] == "pin" and s[2], f"clock that is not a pin: {self.name.get(bit)}"
        return s[0][1] if s[0][1] == "refclk" else f"{s[0][1]}[{s[0][2]}]"

    def reset(self, bit):
        """Domain that a reset net stands for; None if it is not a clean root."""
        s = self.root(bit)
        if not s or not s[2]:
            return None
        if s[0][0] == "pin":
            return {"por_n": "por", "vdd_ok": "dip"}.get(s[0][1])
        if s[0][0] == "box" and s[0][2] == "pins_rst_n":
            return BOXES[self.m["cells"][s[0][1]]["type"]]
        for tail, dom in ROOTS.items():
            if s[0][0] == "flop" and re.sub(r"\[\d+\]", "", s[0][1]).endswith(tail):
                return dom
        return None

    def run(self):
        """All crossings, and what is wrong with them."""
        clk, dom, where, falling = {}, {}, defaultdict(set), set()
        for n, c in self.flops:
            if int(c["parameters"]["CLK_POLARITY"], 2) == 0:
                falling.add(n)
            clk[n] = self.clock(c["connections"]["CLK"][0])
            pin = self.FLOPS[c["type"]]
            if pin:
                dom[n] = self.reset(c["connections"][pin][0])
                where[self.home(n)[0]].add(dom[n])
        for n, c in self.flops:                         # registers without a reset belong to the others of their module
            if n not in dom:
                d = where.get(self.home(n)[0], set()) - {None}
                dom[n] = max(d, key=RANK.get) if d else "sb"
        for n in clk:                                   # these fall when the supplies do
            if dom[n] == "dip":
                clk[n] = None
        box = {n: (self.clock(c["connections"]["clk"][0]), BOXES[c["type"]]) for n, c in self.boxes}
        crossings, faults, copies = defaultdict(set), [], defaultdict(set)

        def origin(s):
            if s[0] == "flop":
                return clk[s[1]], dom[s[1]], f"{s[1]}"
            if s[0] == "box":
                return *box[s[1]], f"{s[1]}.{s[2]}"
            key = next(k for k in sorted(PINS, key=len, reverse=True) if s[1].startswith(k) and (len(k) > 1 or re.match(r"n[a-z]_", s[1])))
            ck, d = PINS[key]
            width = len(self.m["ports"][s[1]]["bits"]) // NCH
            return (f"lclk[{s[2] // width}]" if ck == "lclk" else ck), d, f"pin {s[1]}"

        def short(x):                                   # all channels are alike
            x = re.sub(r"side\[\d+\]\.pair\[\d+\]\.strip\[\d+\]\.ch\.", "strip[*].", x)
            return re.sub(r"\$memory\\(.*)\$\d+", r"\1", re.sub(r"(lclk|cmd|answered|\bin|\bout)\[\d+\]", r"\1[*]", x))

        def strip(name):                                # in a strip, not in the middle of the die
            return ".u_ch." in name

        def note(kind, src, to, method):
            crossings[(kind, method)].add((short(src), short(to)))

        def look(bits, to, ck, d, kind):
            """Everything that a reader in clock ck and reset domain d gets."""
            mod, path = kind
            for i, b in enumerate(bits):
                for s, gates, wire in self.sources(b):
                    c1, d1, name = origin(s)
                    if c1 != ck:
                        if mod == "hbf_sync_ff":
                            if to.endswith(".meta") and wire and len(self.sources(b)) == 1:
                                copies[(path.split(".g_bit[")[0], name)].add(s[2])
                                note("clock", f"{name} ({c1 or 'any time'})", f"{path} ({ck})", "hbf_sync, two flip-flops, each bit alone")
                                continue
                        elif mod in ("hbf_sync_bus", "hbf_sync_req") and s[0] == "flop" and self.home(s[1])[0] == path and wire is not None:
                            note("clock", f"{name} ({c1})", f"{to} ({ck})", f"{mod}, still while it is copied")
                            continue
                        faults.append(f"{short(name)} ({c1 or 'any time'}) -> {short(to)} ({ck}): another clock, no synchroniser")
                        continue
                    if ck == "refclk" and strip(to) and not strip(name):
                        if s[0] == "flop" and s[1] in falling:
                            note("reference clock", name, to, "from the middle to a strip: with the falling edge, beside the clock")
                        else:
                            faults.append(f"{short(name)} -> {short(to)}: on its way to a strip, and leaves with the rising edge")
                    elif ck == "refclk" and strip(name) and not strip(to):
                        if mod == "hbf_sync_ff" and to.endswith(".meta") and wire and len(self.sources(b)) == 1:
                            note("reference clock", name, path, "from a strip to the middle: hbf_sync, whatever time the way takes")
                        elif why := next((w for a, z, w in STILL if re.search(a, name) and re.search(z, to)), None):
                            note("reference clock", name, to, f"from a strip to the middle: {why}")
                        else:
                            faults.append(f"{short(name)} -> {short(to)}: comes from a strip, no synchroniser")
                    if ck == "refclk" and RANK[d1] < RANK[d]:
                        note("reset domain", f"registers reset by RESETSB_n ({d1})", f"{to} ({d})",
                             "the reset comes from a flip-flop of the same slow clock, so the way through it is timed like data")
                    elif RANK[d1] < RANK[d] and re.search(ON_FLOP, name):
                        note("reset domain", f"{name} ({d1})", f"{to} ({d})", "`on` of the part itself: low before its reset, at the latest with it")
                    elif RANK[d1] < RANK[d]:
                        shut = {g for g in gates if any(self.opens(g, k) and RANK[ON[k]] <= RANK[d1] for k in ON)}
                        if shut:
                            note("reset domain", f"{name} ({d1})", f"{to} ({d})", "hbf_sync_iso")
                        elif reason := next((w for a, z, w in PAYLOAD if re.search(a, name) and re.search(z, to)), None):
                            note("reset domain", f"{name} ({d1})", f"{to} ({d})", reason)
                        else:
                            faults.append(f"{short(name)} ({d1}) -> {short(to)} ({d}): can be reset while the reader works, no gate")

        def reset_pin(bit, to, ck, mod, path):
            s = self.root(bit)
            if not s or not s[2]:
                faults.append(f"{short(to)}: its reset does not come straight from a flip-flop")
                return
            c1, _, name = origin(s[0])
            if self.reset(bit) is None:
                faults.append(f"{short(to)}: {short(name)} is no root of a reset domain")
            elif c1 != ck or c1 is None:
                if mod == "hbf_sync_rst" or self.kinds.get(path.rpartition(".")[0]) == "hbf_sync_rst":
                    note("reset", f"{name} ({c1 or 'any time'})", f"{path} ({ck or 'refclk'})", "hbf_sync_rst, begins at once, ends in step with the clock")
                else:
                    faults.append(f"{short(to)} ({ck}): reset by {short(name)} of another clock")
            elif ck == "refclk" and strip(to) and not strip(name) and s[0][1] not in falling:
                faults.append(f"{short(to)}: reset of a strip by {short(name)}, which leaves with the rising edge")

        for n, c in self.flops:
            path, mod = self.home(n)
            if (m := re.search(ON_FLOP, n)) and dom[n] != m[1]:
                faults.append(f"{short(n)}: says that the part {m[1]} is connected, but has the reset of {dom[n]}")
            if self.FLOPS[c["type"]]:
                reset_pin(c["connections"][self.FLOPS[c["type"]]][0], n, clk[n], mod, path)
            look(c["connections"]["D"], n, clk[n], dom[n], (mod, path))
        for n, c in self.boxes:
            ck, d = box[n]
            for p, dr in c["port_directions"].items():
                if p == "rst_n":
                    for b in c["connections"][p]:
                        reset_pin(b, f"{n}.{p}", ck, c["type"], n)
                        if (got := self.reset(b)) != d:
                            faults.append(f"{short(n)}: reset domain {got} instead of {d}")
                elif p == "clk":
                    assert {self.clock(b) for b in c["connections"][p]} == {ck}, f"{n}: more than one clock"
                elif dr == "input":
                    look(c["connections"][p], f"{n}.{p}", ck, d, (c["type"], n))
        for (path, name), bits in copies.items():
            if len(bits) > 1:
                if why := next((w for a, w in ALONE if re.search(a, name)), None):
                    note("several bits", name, path, why)
                else:
                    faults.append(f"{short(name)} -> {short(path)}: {len(bits)} bits of one number, each through its own synchroniser")
        for p, v in self.m["ports"].items():            # what leaves the die in the reference clock comes straight from flip-flops
            if v["direction"] == "output" and p in ("ready", "cattrip", "temp_range", "phy_sb_rst_n", "phy_mb_rst_n"):
                for b in v["bits"]:
                    s = self.root(b)
                    if not s or not s[2] or s[0][0] != "flop":
                        faults.append(f"output {p}: not straight from a flip-flop")
                    else:
                        note("output", f"{s[0][1]} (refclk)", f"pin {p}", "straight from a flip-flop, the reader has its own synchroniser")
        n_flops = sum(len(c["connections"]["Q"]) for _, c in self.flops)
        return crossings, sorted(set(faults)), n_flops

    def opens(self, gate, name):
        """Is this hbf_sync_iso opened by the signal with that name of the same channel, or by a register right behind it? The one cycle more does not
        matter: hbf_rst leaves 16 cycles of the reference clock between that signal and the reset (its assertion a_cut)."""
        ch = next(p for p, k in self.kinds.items() if k == "hbf_base_die_ch" and gate.startswith(f"{p}."))
        on, wants = self.m["netnames"][f"{gate}.on"]["bits"][0], self.m["netnames"][f"{ch}.{name}"]["bits"]
        same = lambda b: any(b == w or (self.sources(b) == self.sources(w) and len(self.sources(b)) == 1) for w in wants)
        behind = self.root(on)
        return same(on) or bool(behind and behind[2] and behind[0][0] == "flop" and same(dict(self.flops)[behind[0][1]]["connections"]["D"][behind[0][2]]))


def main():
    if sys.argv[1:] == ["stale"]:
        old = json.loads((OUT / "hbf_die_cdc.json").read_text()).get("sources")
        print("made with the circuits of today" if old == made_from() else f"to be repeated: made with {old}, today {made_from()}")
        return old != made_from()
    sources = made_from()
    crossings, faults, n = Net(WORK / "good").run()
    table = [{"kind": k, "method": m, "from": a, "to": b} for (k, m), ways in sorted(crossings.items()) for a, b in sorted(ways)]
    for (k, m), ways in sorted(crossings.items()):
        print(f"\n{k}: {m}")
        for a, b in sorted(ways):
            print(f"  {a} -> {b}")
    print(f"\n{n} flip-flops looked at, {len(table)} kinds of crossings, {len(faults)} without a method")
    for f in faults:
        print("  FAULT", f)
    out = {"command": "python tb/hbf_die/cdc.py", "sources": sources, "channels": NCH, "flip_flops": n, "crossings": table, "without_method": faults}
    missed = []
    if os.environ.get("PLANT", "1") != "0":
        out["planted_holes"] = {}
        for h in HOLES:
            found = [f for f in Net(WORK / "hole", h).run()[1] if f not in faults]
            out["planted_holes"][h[0]] = found[0] if found else "NOT FOUND"
            missed += [] if found else [h[0]]
            print(f"hole: {h[0]}: {out['planted_holes'][h[0]]}")
        OUT.mkdir(exist_ok=True)
        (OUT / "hbf_die_cdc.json").write_text(json.dumps(out, indent=1) + "\n")
        print(f"{len(HOLES) - len(missed)} of {len(HOLES)} planted holes found")
    return len(faults) + len(missed)


if __name__ == "__main__":
    sys.exit(main())

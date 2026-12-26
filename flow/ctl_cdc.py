#!/usr/bin/env python3
"""List every way from one clock of the controller tile (rtl/soc/ctl_tile.sv) to another, and complain about each one that has no method.

  python flow/ctl_cdc.py                 the tile as it is; exit code 1 if a way has no method
  python flow/ctl_cdc.py holes           then the planted holes, which it has to find
  BUILD_ROOT                             where the netlists go (30 MB each);  SHAPE="-G NC=2 -G NSTK=1" a smaller tile

yowasp-yosys with read_slang makes a netlist of flip-flops and gates. The input of every flip-flop and of every memory is followed back to the
registers and pins it comes from. A register takes a level of another clock only as the first flip-flop of a synchroniser (ctl_sync, sync),
straight from a register or a pin (an inverter may stand between), or as a word that stands still while a request crosses beside it: those are in the table STILL, with the reason."""
import json
import os
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / "ctl_cdc"
TOP = "ctl_tile"
CLOCKS = {"clk": 1, "s_clk": 2, "tck": 4}
FLOPS = {"$dff": None, "$adff": "ARST", "$aldff": "ALOAD", "$dlatch": None, "$adlatch": "ARST"}
BITWISE = {"$and", "$or", "$xor", "$xnor", "$not", "$mux", "$bwmux", "$pos"}
# clock in which the pins change; every other pin comes at any time
PINS = {**dict.fromkeys(("tms", "tdi"), "tck"), **dict.fromkeys(("si_ready", "so_valid", "so_d"), "clk"),
        **dict.fromkeys(("cp_ready", "dn_valid", "dn_tag", "dn_err", "er_valid", "er_page", "er_lane", "er_code", "ca_v", "ca_i"), "s_clk")}
STILL = [  # from, to, why the bits may take their time
    (r"^pin strap$", r"", "straps are tied on the package"),
    (r"^u_core\.reg_(addr|write|wdata|strb)$", r"^u_cdc\.b_(write|addr|wdata|strb)$", "reg_cdc: held until the answer, taken when the toggle a_go has passed its synchroniser"),
    (r"^u_cdc\.a_rdata$", r"", "reg_cdc: written before the toggle b_back changes, stands still until the next access"),
    (r"i_dmi_cdc\.i_cdc_re(q|sp)\.i_src\.data_src_q", r"\.i_dst\.data_dst_q", "word of the debug module: stands still from its request to the acknowledge"),
    (r"\.i_state_transition_cdc_src\.data_src_q$", r"", "clear sequence of the debug module: looked at only with its request, which has passed a synchroniser"),
]
HOLES = [  # name, file, old text, new text
    ("request of the register bus without a synchroniser", "reg_cdc.sv", "ctl_sync u_go   (.clk(b_clk), .rst_n(b_rst_n), .d(a_go),   .q(b_go));", "assign b_go = a_go;"),
    ("answer of the register bus without a synchroniser", "reg_cdc.sv", "ctl_sync u_back (.clk(a_clk), .rst_n(a_rst_n), .d(b_back), .q(a_back));", "assign a_back = b_back;"),
    ("data of an answer that do not stand still", "reg_cdc.sv", "if (b_valid && b_ready) a_rdata <= b_rdata;             // quiet when a_back changes\n    end",
     "end\n    assign a_rdata = b_rdata;"),
    ("gate before the synchroniser of the interrupt lines", "ctl_tile.sv", ".irq_i({irq_i[14:7], dma_irq, irq_i[5:4], 2'(link_irq), irq_i[1:0]}),",
     ".irq_i(irq_i | {8'd0, dma_irq, 2'd0, 2'(link_irq), 2'd0}),"),
    ("pins of the base dies as they come", "ctl_core.sv", "ctl_sync #(.W(15 + 4 * NSTK)) u_sync (.clk, .rst_n, .d({irq_i, st_ready, st_cattrip, st_temp}), .q({irq_s, s_rdy, s_cat, r_tmp}));",
     "assign {irq_s, s_rdy, s_cat, r_tmp} = {irq_i, st_ready, st_cattrip, st_temp};"),
]


def netlist(folder, hole=None):
    """Flat netlist; and, once, the type of every instance."""
    shutil.rmtree(folder, ignore_errors=True)
    files, inc = [], []
    for line in (ROOT / "rtl/soc/ctl.f").read_text().splitlines():
        line = line.split("#")[0].strip()
        if line: (inc if line[0] == "+" else files).append(line.lstrip("+"))
    for f in files + [str(x.relative_to(ROOT)) for d in inc for x in (ROOT / d).rglob("*.sv*")]:
        (folder / f).parent.mkdir(parents=True, exist_ok=True)
        text = (ROOT / f).read_text()
        if hole and Path(f).name == hole[1]:
            assert text.count(hole[2]) == 1, f"{hole[0]}: text found {text.count(hole[2])} times"
            text = text.replace(hole[2], hole[3])
        (folder / f).write_text(text)
    shutil.copy(ROOT / "sw/ctl/out/rom.hex", folder / "rom.hex")
    read = ("read_slang -D SYNTHESIS -D YOSYS --threads 1 --compat=vcs --ignore-assertions --unroll-limit=200000 --allow-use-before-declare --blackboxed-module ram_1r1w "
            + " ".join(f"-I{d}" for d in inc) + f" --top {TOP} {os.environ.get('SHAPE', '')} " + " ".join(files))
    scripts = {"flat": f"{read}\nproc\nmemory_collect\nmemory_map\nopt_clean\nwrite_json flat.json\n"}
    if not hole: scripts["hier"] = f"{read} --keep-hierarchy\nwrite_json hier.json\n"
    for name, text in scripts.items():
        (folder / f"{name}.ys").write_text(text)
        p = subprocess.run(["yowasp-yosys", "-q", f"{name}.ys"], cwd=folder, capture_output=True, text=True)
        assert p.returncode == 0, p.stdout + p.stderr
    return json.loads((folder / "flat.json").read_text())["modules"][TOP]


def path(cell): return re.sub(r"^\$(driver|memory)\$?\\?", "", cell).split("$")[0]


class Net:
    def __init__(self, module, kinds):
        self.kinds, self.driver, self.flops, self.memories, self.seen = kinds, {}, [], [], {}
        for n, c in module["cells"].items():
            if c["type"] in FLOPS: self.flops.append((n, c))
            elif not c["type"].startswith("$"): self.memories.append((n, c))
            else: assert "ff" not in c["type"] and "latch" not in c["type"], c["type"]
            for p, way in c["port_directions"].items():
                if way == "output": self.driver.update({b: (n, c, p, i) for i, b in enumerate(c["connections"][p])})
        self.pins = {b: p for p, v in module["ports"].items() if v["direction"] == "input" for b in v["bits"]}
        self.dom = {n: self.clock(c["connections"].get("CLK", c["connections"].get("EN"))[0], n) for n, c in self.flops}
        self.dom.update({n: self.clock(c["connections"]["clk"][0], n) for n, c in self.memories})

    def leaf(self, b):
        """(name, clock) of the register, memory or pin that makes a bit; () for a constant; None for a gate."""
        if isinstance(b, str) or (b not in self.pins and b not in self.driver): return ()
        if b in self.pins:
            p = self.pins[b]
            return f"pin {p}", p if p in CLOCKS else PINS.get(p, "any time")
        n, c = self.driver[b][:2]
        return None if c["type"].startswith("$") and c["type"] not in FLOPS else (path(n), self.dom[n])

    def before(self, b):
        """Input bits on which a bit of a gate depends."""
        _, c, _, i = self.driver[b]
        con, t = c["connections"], c["type"]
        ins = {p: v for p, v in con.items() if c["port_directions"][p] == "input"}
        if t in BITWISE: return [v[min(i, len(v) - 1)] for p, v in ins.items() if p in "AB" or t == "$bwmux"] + (con["S"] if t == "$mux" else [])
        if t == "$pmux": return [x for p in "AB" for x in ins[p][i % len(ins[p])::len(con["Y"])]] + con["S"]
        return [x for v in ins.values() for x in v]

    def straight(self, b):
        """Back through inverters: a gate with one input makes no false pulses."""
        while b in self.driver and self.driver[b][1]["type"] in ("$not", "$logic_not") and len(self.before(b)) == 1: b = self.before(b)[0]
        return b

    def clock(self, b, who):
        """The clock pin at the root, through the gates of a clock that can be switched off."""
        todo, seen, roots = [b], set(), set()
        while todo:
            x = todo.pop()
            if x in seen or isinstance(x, str): continue
            seen.add(x)
            if x in self.pins: roots.add(self.pins[x])
            elif x in self.driver and self.driver[x][1]["type"].startswith("$") and self.driver[x][1]["type"] not in FLOPS: todo += self.before(x)
        roots &= set(CLOCKS)
        assert len(roots) == 1, f"{who}: clocks {roots}"
        return roots.pop()

    def mask(self, b):
        """Clocks from which a bit comes, as a set of bits; 8 stands for any time."""
        todo, memo = [b], self.seen
        while todo:
            x = todo[-1]
            if memo.get(x) is not None:
                todo.pop()
                continue
            leaf = self.leaf(x)
            pre = [] if leaf is not None else self.before(x)
            if leaf is None and x not in memo and (miss := [y for y in pre if y not in memo]):
                memo[x] = None
                todo += miss
                continue
            r = CLOCKS.get(leaf[1], 8) if leaf else 0
            for y in pre: r |= memo.get(y) or 0
            memo[x] = r
            todo.pop()
        return memo[b]

    def sources(self, b, own):
        """Everything of other clocks from which a bit comes."""
        out, seen, todo = set(), set(), [b]
        while todo:
            x = todo.pop()
            if x in seen or not self.mask(x) & ~own: continue
            seen.add(x)
            leaf = self.leaf(x)
            if leaf is None: todo += self.before(x)
            elif leaf and CLOCKS.get(leaf[1], 8) != own: out.add(leaf)
        return out

    def home(self, name):
        while "." in name:
            name = name.rsplit(".", 1)[0]
            if name in self.kinds: return self.kinds[name]
        return TOP

    def run(self):
        good, bad = defaultdict(set), set()
        for n, c in self.flops + self.memories:
            ck, to, kind = self.dom[n], path(n), self.home(path(n))
            for p, v in c["connections"].items():
                if c["port_directions"][p] != "input" or p in ("CLK", "ARST", "ALOAD", "clk"): continue
                for b in v:
                    if not self.mask(b) & ~CLOCKS[ck]: continue
                    first = kind in ("ctl_sync", "sync") and re.search(r"(^|\.)(m|reg_q)$", to) and self.leaf(self.straight(b))
                    for name, other in self.sources(b, CLOCKS[ck]):
                        why = next((w for a, z, w in STILL if re.search(a, name) and re.search(z, to)), None)
                        if first: good[other, ck, "first of two flip-flops, no gate before it"].add((name, to))
                        elif why: good[other, ck, why].add((name, to))
                        else: bad.add(f"{name} ({other}) -> {to} ({ck})")
        return good, sorted(bad)


def main():
    module = netlist(WORK / "good")
    kinds = dict(m.split(f"${TOP}.", 1)[::-1] for m in json.loads((WORK / "good/hier.json").read_text())["modules"] if f"${TOP}." in m)
    net = Net(module, kinds)
    good, bad = net.run()
    for (a, z, why), ways in sorted(good.items()):
        print(f"\n{a} -> {z}: {why}")
        for x, y in sorted(ways)[:20]: print(f"  {x} -> {y}")
        if len(ways) > 20: print(f"  and {len(ways) - 20} more")
    bits = defaultdict(int)
    for n, c in net.flops: bits[net.dom[n]] += len(c["connections"]["Q"])
    print(f"\n{sum(bits.values())} flip-flops {dict(bits)}, {len(net.memories)} memories, {sum(map(len, good.values()))} ways from clock to clock, {len(bad)} without a method")
    for b in bad: print("  FAULT", b)
    missed = 0
    for h in HOLES if sys.argv[1:] == ["holes"] else []:
        found = [b for b in Net(netlist(WORK / "hole", h), kinds).run()[1] if b not in bad]
        missed += not found
        print(f"hole: {h[0]}: {found[0] if found else 'NOT FOUND'}", flush=True)
    shutil.rmtree(WORK, ignore_errors=True)
    return bool(bad or missed)


if __name__ == "__main__":
    sys.exit(main())

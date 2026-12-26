"""Finished layouts: is the gate in front of a part that can be reset still a gate, or has the synthesis taken it apart?

The netlist of the layout (gds/views/<block>/<block>_gl.v.gz) names every wire after a pin of a cell; what stands between two such wires is one cell of the kit. For each wire the function of its cell is
rebuilt as a truth table. The signal that opens the gate is 0; constants are carried on from cell to cell. A wire is `loose` if a change of the gated signal can still move it with some value of the other inputs of its
cell: at the end of such a way a register can catch a spike, or half a change. Conservative: values that cannot occur together are not left out.

  python reviews/later_findings/scripts/gates.py          needs yowasp-yosys"""
import gzip, itertools, json, os, re, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
WORK = Path(os.environ.get("BUILD_ROOT", ROOT / "build")).resolve() / "later_findings"
D = WORK / "gl"; D.mkdir(parents=True, exist_ok=True)
OPS = {"$and": lambda a, b: a & b, "$or": lambda a, b: a | b, "$xor": lambda a, b: a ^ b, "$xnor": lambda a, b: 1 - (a ^ b), "$logic_and": lambda a, b: a & b, "$logic_or": lambda a, b: a | b}
ONE = {"$not": lambda a: 1 - a, "$logic_not": lambda a: 1 - a, "$pos": lambda a: a, "$reduce_or": lambda a: a, "$reduce_and": lambda a: a, "$reduce_bool": lambda a: a}
def ys(name, text):
    (D / f"{name}.ys").write_text(text); p = subprocess.run(["yowasp-yosys", "-q", f"{name}.ys"], cwd=D, capture_output=True, text=True)
    if p.returncode: print(p.stdout[-1500:], p.stderr[-2500:]); sys.exit(1)
class Netlist:
    def __init__(s, block):
        s.block, s.top = block, f"{block}_gl"; (D / f"{block}.v").write_bytes(gzip.open(ROOT / f"gds/views/{block}/{block}_gl.v.gz").read())
        ys("a", f"read_verilog -sv {block}.v\nhierarchy -top {s.top}\nproc\nopt_clean\nsplitcells\nwrite_json a.json\n")
        s.m = json.load(open(D / "a.json"))["modules"][s.top]; s.drv, s.ends, s.name = {}, [], {}
        for n, q in s.m["netnames"].items():
            for i, b in enumerate(q["bits"]):
                if isinstance(b, int) and not re.fullmatch(r"_\d+_", n) and not q.get("hide_name"):
                    x = n if len(q["bits"]) == 1 else f"{n}[{i}]"; s.name[b] = min(s.name.get(b, x), x, key=lambda y: (y.startswith("_"), len(y)))
        kinds = {}
        for n, c in s.m["cells"].items():
            t = c["type"]; con = c["connections"]
            if t in OPS or t in ONE:
                assert len(con["Y"]) == 1, (n, t)
                s.drv[con["Y"][0]] = (t, [con["A"][0]] + ([con["B"][0]] if "B" in con else [])); assert all(len(con[p]) == 1 for p in con), (n, t)
            else:
                kinds[t] = kinds.get(t, 0) + 1
                for p, bb in con.items():
                    if p in ("Q", "GCLK", "QN"): continue
                    for b in bb: s.ends.append((b, n, p, t, con.get("Q", con.get("GCLK", ["?"]))[0]))
        s.outs = [(b, f"output {n}" + (f"[{i}]" if len(q["bits"]) > 1 else "")) for n, q in s.m["ports"].items() if q["direction"] == "output" for i, b in enumerate(q["bits"])]
        s.kinds = kinds; s.tab = {}
    def cell(s, b):
        """Wires at the inputs of the cell that drives b, and its truth table."""
        if b in s.tab: return s.tab[b]
        ins = []
        def walk(x, first=False):
            if x in ("0", "1"): return ("c", int(x))
            if not first and (x in s.name or x not in s.drv):
                if x not in ins: ins.append(x)
                return ("i", x)
            t, a = s.drv[x]; return (t, *[walk(y) for y in a])
        e = walk(b, True)
        def ev(e, v): return e[1] if e[0] == "c" else v[e[1]] if e[0] == "i" else OPS[e[0]](ev(e[1], v), ev(e[2], v)) if e[0] in OPS else ONE[e[0]](ev(e[1], v))
        s.tab[b] = (ins, {v: ev(e, dict(zip(ins, v))) for v in itertools.product((0, 1), repeat=len(ins))}); return s.tab[b]
    def order(s):
        seen, out = set(), []
        def go(b):
            st = [(b, iter(s.cell(b)[0]) if b in s.drv else iter(()))]; seen.add(b)
            while st:
                x, it = st[-1]
                for y in it:
                    if y not in seen and isinstance(y, int): seen.add(y); st.append((y, iter(s.cell(y)[0]) if y in s.drv else iter(()))); break
                else: out.append(x); st.pop()
        for b in [e[0] for e in s.ends] + [o[0] for o in s.outs]:
            if isinstance(b, int) and b not in seen: go(b)
        return out
    def loose(s, on, gated, on_value=0):
        const = {s.m["ports"][on]["bits"][0]: on_value} if on else {}; lo = {}
        for g in gated:
            for b in s.m["ports"][g]["bits"]: lo[b] = {g}
        for b in s.order():
            if b not in s.drv or b in const or b in lo and b not in s.drv: continue
            ins, tab = s.cell(b); rows = {v: y for v, y in tab.items() if all(const.get(i, x) == x for i, x in zip(ins, v))}
            if len(set(rows.values())) == 1: const[b] = next(iter(rows.values())); continue
            hit = set()
            bad = [k for k, i in enumerate(ins) if i in lo]
            if bad:                                     # does it move when the loose inputs do and all others stand still?
                groups = {}
                for v, y in rows.items(): groups.setdefault(tuple(x for k, x in enumerate(v) if k not in bad), set()).add(y)
                if any(len(g) > 1 for g in groups.values()): hit = set().union(*[lo[ins[k]] for k in bad])
            if hit: lo[b] = hit
        return const, lo
    def report(s, on, gated):
        n = lambda b: s.name.get(b, str(b))
        for v in (1, 0):
            const, lo = s.loose(on, gated, v); hits = sorted({(t, n(q), p, "/".join(sorted(lo[b]))) for b, _, p, t, q in s.ends if b in lo}); outs = sorted({(o, "/".join(sorted(lo[b]))) for b, o in s.outs if b in lo})
            print(f"{s.block}, {on} = {v}: {len(lo)} wires move with {', '.join(gated)}; inputs of registers: {len(hits)}, outputs: {len(outs)}")
            if v == 0:
                for h in hits: print("   register or clock gate", h)
                for o in outs: print("   ", o)
        return
if __name__ == "__main__":
    a = Netlist("hbf_sbreg"); print(a.kinds); a.report("ch_on", ["irq", "sb_ack", "ao_valid"])
    a = Netlist("hbf_base_die_fdi"); print(a.kinds); a.report("adp_on", ["a_pl_valid", "a_pl_flit_cancel", "a_pl_trdy", "a_pl_stallreq", "a_pl_state_sts", "a_pl_inband_pres", "a_pl_clk_req", "a_pl_wake_ack", "a_pl_rx_active_req"])

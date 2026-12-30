#!/usr/bin/env python3
"""The existing tests of a block on its finished netlist: the module is replaced by the netlist of a layout, the tests stay as they are.

  python3 gate_test.py <run> [<run> ...] [--src <copy of the repository>] [--pair] [--faults <n>] [--tree <folder>] [--json <file>] [--known <tests>] -- <test command> [--- <shorter command for the planted faults>]
  python3 gate_test.py hbf_rd_dir_asap7_900_PL_LG7_cg_hard -- tb/hbf/run.py read PL_LG=7
  python3 gate_test.py <run> --read [--src ..] [--tree ..] [--json <file>] -- <test command>      the design as the synthesis has read it, before the layout

A copy of the sources is made (rtl, tb, third_party, by default from where the run was started) in which <block>.sv becomes a
module with the name, parameters and ports of the layout's RTL that holds only <block>_gl. Each parameter must have the value of the layout, otherwise the build stops. Memories of the netlist (ram2p_*) are the RTL models ram_1r1w and
hbf_ram_bw behind the names of the outlines, clock gates a latch and an AND.
  Settings may stand in front of a command, as in a shell: CASE=mixed tb/hbf/run.py ...
  --known a,b  tests that fail with the RTL alone as well: they are named in the result and do not count
  --inside dut.u_disp   where the block stands in a bench that looks into it (with --read or --pair): what the bench reads there comes from the RTL
               beside the netlist, and what it forces there is forced on both
  --pair       the RTL runs beside the netlist on the same inputs as <block>_rtl u_rtl, for benches that look into the block;
               what leaves the module is the netlist's
  --read       in place of the finished netlist the file that the first step of the synthesis leaves (RTLIL, written by its front end slang), flat, with the
               names of the RTL. lec_rtl.py proves the netlist against this file, not against the text of the RTL: a line that slang reads differently
               from the simulator would be wrong on both sides of that proof. Here the RTL of the run stands beside it, simulated by Verilator; the
               outputs come from the design as read, and every register, every word of an array and every output is compared with the RTL
               at every falling clock. Both start with the same contents, so registers without reset count, too. The result also says
               how many register bits were seen at 0 and at 1: what the tests do not move, they do not check.
  --faults n   proof that the test looks at the netlist: afterwards it runs n times more, each time with another valid, ready or other one-bit
               output inverted in the netlist (switches in the same build, chosen by the number in the file <tree>/fault). All must be seen.
               The other switches, up to 12, invert gates spread over the netlist. How many of those a test sees says how much of the circuit
               the test reaches and nothing about the netlist; that the netlist is right is proved by lec_rtl.py and lec.py.
In the queue: lay.py sim <run>. The result is in <tree>/gate_tests.json or --json: command, passed or failed, hash of the netlist, faults planted and seen.
"""
import argparse, glob, gzip, hashlib, json, os, random, re, shutil, signal, subprocess, sys, time
from pathlib import Path

# the folder that holds lay/: around this script, or, in a container of the queue, the mounted folder with lay/jobs in it
S = Path(os.environ["LAY_HOME"]).parent if "LAY_HOME" in os.environ else next(p for p in (Path(__file__).resolve().parents[1].parent, *(Path(l.split()[1]) for l in open("/proc/mounts"))) if (p / "lay/jobs").is_dir())
RUNS, JOBS = S / "lay/runs", S / "lay/jobs"
OFF = "".join(f"/* verilator lint_off {w} */\n" for w in "WIDTH PINMISSING PINCONNECTEMPTY UNOPTFLAT MULTITOP SYNCASYNCNET UNUSED UNDRIVEN DECLFILENAME LATCH GENUNNAMED VARHIDDEN PROCASSINIT BLKSEQ".split())


def head_of(text, block):
    """Head of the module, up to the ");" that ends its ports, and where the module begins and ends."""
    a = re.search(rf"^module {block}\b", text, re.M).start(); b = text.index("endmodule", a) + 9
    m = re.compile(r"^\s*\);", re.M).search(text, a); return text[a:m.end()], a, b


def lists(head):
    """The parameters and the ports of a module head, each cut at its commas, without comments."""
    t = re.sub(r"//[^\n]*|/\*.*?\*/", "", head, flags=re.S); out, i = [], 0
    for start in (r"#\s*\(", r"\("):
        m = re.compile(start).search(t, i); parts, part, deep = [], "", 0
        if start[0] == "#" and (not m or "(" in t[i:m.start()]): out.append([]); continue
        for i in range(m.end(), len(t)):
            c = t[i]; deep += (c in "([{") - (c in ")]}")
            if deep < 0 or c == "," and not deep: parts.append(part.strip()); part = ""
            else: part += c
            if deep < 0: break
        out.append(parts); i += 1
    return out


def parameters(head):
    """[(name, default)], one per line or all in one."""
    return [(m[1], m[2].strip()) for x in lists(head)[0] if (m := re.search(r"(\w+)\s*=(?!=)(.*)$", x, re.S)) and not re.match(r"localparam\b", x)]


def ports(head):
    """[(input or output, type without wire, name)]; a name alone goes on with the type before it."""
    out, last = [], ("", "")
    for x in lists(head)[1]:
        m = re.fullmatch(r"(?:(input|output|inout)\b)?\s*(.*?)\s*(\w+)", x, re.S); assert m, f"port not understood: {x}"
        if m[1] or m[2]: last = (m[1] or last[0], re.sub(r"\s+", " ", re.sub(r"^(wire|logic|reg|var)\b\s*", "", m[2])).strip())
        out.append((*last, m[3]))
    return out


def cells(netlist, rams):
    """Models of what the netlist only uses: memories and clock gates."""
    out = []
    for name in sorted(set(re.findall(r"^\s*(ram2p_\w+) ", netlist, re.M))):
        head = re.search(rf"module {name}\b.*?\);", rams, re.S)
        assert head, f"{name} is not in rams.sv of the run"
        words, bits = map(int, re.match(r"ram2p_(\d+)x(\d+)", name).groups())
        model = "hbf_ram_bw" if "wmask" in head[0] else "ram_1r1w"
        out.append(f"{head[0]}\n    {model} #(.AW({(words - 1).bit_length()}), .DW({bits})) u (.*);\nendmodule")
    for name in sorted(set(re.findall(r"^\s*(ICG\w+) ", netlist, re.M))):
        out.append(f"module {name} (input wire CLK, input wire ENA, input wire SE, output wire GCLK);\n    logic q;\n    always_latch if (!CLK) q = ENA | SE;\n    assign GCLK = CLK & q;\nendmodule")
    return out


FAULTS = 12                                                           # gates that can be inverted in one build


def switches(netlist, block, tree, outputs, seed=1):
    """Puts switches into the netlist: the drivers of up to three outputs, then gates spread over the netlist. Number k is inverted while the file <tree>/fault holds k."""
    lines = netlist.splitlines(); at = [i for i, l in enumerate(lines) if re.match(r"\s*assign (\\\S+ |\w+) = .*[&|^~].*;$", l)]; rnd = random.Random(seed); where = {}
    port = {m[1]: i for i, l in enumerate(lines) if (m := re.match(r"\s*assign (\w+) = .*;$", l)) and m[1] in outputs}
    shake = [n for n in port if re.search(r"(valid|ready|_v|_req|_gnt|_ack|_go|_en|_we|_re)$", n)] or list(port); first = [port[n] for n in rnd.sample(shake, min(3, len(shake)))]
    for k in range(1, FAULTS + 1):
        i = first[k - 1] if k <= len(first) else rnd.choice([x for x in at[len(at) * (k - 1) // FAULTS: len(at) * k // FAULTS] if x not in first]); a, b = lines[i].split(" = ", 1); lines[i] = f"{a} = ({b.rstrip().rstrip(';')}) ^ (planted == {k});"; where[k] = "output " * (k <= len(first)) + a.split("assign ", 1)[1].strip()
    i = next(i for i, l in enumerate(lines) if l.startswith(f"module {block}_gl")); i = next(k for k in range(i, len(lines)) if lines[k].rstrip().endswith(");"))
    lines.insert(i + 1, f"  integer planted = 0, planted_file, planted_read;\n  initial begin planted_file = $fopen(\"{tree}/fault\", \"r\"); if (planted_file != 0) begin planted_read = $fscanf(planted_file, \"%d\", planted); $fclose(planted_file); end end")
    return "\n".join(lines), where


YOSYS = "/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys"        # the one of the synthesis
KIT = Path("/OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM")          # Liberty files of the kit, in the container


class Missing(Exception): pass


def mark_of_read(run): b = json.loads((JOBS / f"{run}.json").read_text())["block"]; return hashlib.sha256((RUNS / run / f"results/asap7/{b}/base/1_1_yosys_canonicalize.rtlil").read_bytes()).hexdigest()[:12]


def kit(names, folder):
    """Commands for Yosys that give cells of the kit, which the RTL itself names (repeaters of a planned clock, ties), their functions from its Liberty files."""
    out = []
    for f in sorted(KIT.glob("*_RVT_TT_*.lib*")) if names else ():
        t = (gzip.open if f.suffix == ".gz" else open)(f, "rt").read()
        if any(re.search(rf"cell\s*\(\"?{n}\"?\)", t) for n in names): g = folder / f.name.removesuffix(".gz"); g.write_text(t); out.append(f"read_liberty -ignore_miss_func -overwrite {g}; ")
    return "".join(out)


def as_read(work, block, tree):
    """The design as the synthesis has read it: Verilog text, {register: (bits, mask of those that are registers)}, places where it reads x, {array: words}, its mark."""
    f, out = work / f"results/asap7/{block}/base/1_1_yosys_canonicalize.rtlil", tree / "as_read"; own = set(re.findall(r"^\s*cell \\(\w+_ASAP7_\w+) ", f.read_text(errors="replace"), re.M))
    subprocess.run([YOSYS, "-q", "-p", f"read_rtlil {f}; {kit(own, tree)}hierarchy -top {block}; chformal -remove; delete t:$print t:$check; proc; setattr -mod -unset keep_hierarchy *; flatten; write_json {out}.json; bwmuxmap; rename {block} {block}_gl; write_verilog -noattr {out}.v"], check=True)
    m = json.loads(Path(f"{out}.json").read_text())["modules"][block]
    have = set(re.findall(r"^\s*module\s+(\w+)", "\n".join(open(p, errors="replace").read() for d in ("rtl", "tb", "third_party") for p in glob.glob(f"{tree}/{d}/**/*.*v", recursive=True)), re.M)); lost = sorted({c["type"] for c in m["cells"].values() if c["type"][0] != "$" and not re.match(r"ram2p_|ICG", c["type"])} - have)
    if lost: raise Missing("model of " + ", ".join(lost) + " missing")          # without it what stands behind the cell would be 0 or x on one side, and look like a difference
    named = {n: v["bits"] for n, v in m["netnames"].items() if not v.get("hide_name") and "$" not in n}
    q = {b for c in m["cells"].values() if re.fullmatch(r"\$\w*(ff|latch|sr)\w*", c["type"], re.I) for b in c["connections"].get("Q", ()) if isinstance(b, int)}
    # In the behavioral branch of the NPU clock/reset distribution, the Liberty
    # buffers don't exist. Their A and Y are aliases of a register, never extra
    # state. Keep the register itself and every output, including the reset pins.
    if block in ("attn_trunk", "npu_spine"):
        aliases = {n for n in named if re.fullmatch(r"r\[\d+\]\.u_leaf\.[AY]", n)}
        for n in aliases:
            if named[n] != named["q"][1:2]: raise Missing(f"{n} no longer aliases q[1]")
            del named[n]
    regs = {n: (len(v), sum((b in q) << i for i, b in enumerate(v))) for n, v in named.items() if any(b in q for b in v)}; left = q - {b for n in regs for b in named[n]}
    if left: print(f"{block}: {len(left)} register bits without a name of the RTL are not compared")
    # an x is harmless where a multiplexer chooses among values; anywhere else the front end has taken something for "does not exist", as four[-1] in lay/sign/lec/test
    odd = sorted({f"{c['type']}.{p} {c['attributes'].get('src', '').split('/')[-1]}" for c in m["cells"].values() for p, v in c["connections"].items() if "x" in v and not re.match(r"\$(mux|pmux|bmux|shiftx?|mem)", c["type"])} | {f"signal {n}" for n, v in named.items() if "x" in v})
    return Path(f"{out}.v").read_text(), regs, odd, {n: v["size"] for n, v in m.get("memories", {}).items() if "$" not in n}, hashlib.sha256(f.read_bytes()).hexdigest()[:12]


def compare(regs, words, outputs, clock, tree, prefix):
    """SystemVerilog for the wrapper: u_gl against u_rtl at every falling clock, first difference of each name into <tree>/differ; there, too, the
    number of clocks and the bits seen at 0 and at 1. {>>{x}} makes one row of bits of whatever shape x has, element 0 first, as slang does."""
    pairs = [(f"{{>>{{u_rtl.{n}}}}}", f"u_gl.\\{n} ", w, m) for n, (w, m) in regs.items()] + [(f"{{>>{{{prefix}{n}}}}}", f"{{>>{{{n}}}}}", f"$bits({n})", None) for n in outputs]
    decl, body, masks = [], [], []
    for k, (a, b, w, m) in enumerate(pairs):
        part = "" if m is None or m == (1 << w) - 1 else f" & {w}'h{m:x}"
        decl.append(f"    logic [{w}-1:0] rd_a{k}, rd_b{k}, rd_h{k} = '0, rd_l{k} = '0;"); masks.append(f"        $fdisplay(rd_f, \"m {k} %h\", rd_h{k} & rd_l{k}{part});")
        body.append(f"        rd_a{k} = {a}; rd_b{k} = {b}; rd_h{k} |= rd_a{k}; rd_l{k} |= ~rd_a{k}; if (((rd_a{k} ^ rd_b{k}){part}) != 0 && !rd_told[{k}]) begin rd_told[{k}] = 1; $fdisplay(rd_f, \"d %0t %m {k} %h %h\", $time, rd_a{k}, rd_b{k}); $fflush(rd_f); end")
    for k, (n, size) in enumerate(words.items(), len(pairs)):
        body.append(f"        for (int i = 0; i < {size}; i++) if (u_rtl.{n}[i] != u_gl.\\{n} [i] && !rd_told[{k}]) begin rd_told[{k}] = 1; $fdisplay(rd_f, \"d %0t %m {k} %h %h\", $time, u_rtl.{n}[i], u_gl.\\{n} [i]); $fflush(rd_f); end")
    nl = "\n"
    return f"""{nl.join(decl)}
    int rd_f, rd_n = 0; bit rd_told [{len(pairs) + len(words)}];
    initial rd_f = $fopen("{tree}/differ", "a");
    function void rd_say(); $fdisplay(rd_f, "c %0d", rd_n);
{nl.join(masks)}
        $fflush(rd_f); endfunction
    always @(negedge {clock}) begin
        rd_n++;
{nl.join(body)}
        if (rd_n >= 1024 && (rd_n & (rd_n - 1)) == 0) rd_say();      // now and then, should the simulator end without its last word
    end
    final rd_say();
""", [*regs, *(f"output {n}" for n in outputs), *words]


def differences(tree, names, regs, odd, bits=None):
    """What compare() has written, all simulations of the test command together."""
    seen, first, clocks = {} if bits is None else bits, {}, 0
    for l in (tree / "differ").read_text().splitlines() if (tree / "differ").exists() else ():
        w = l.split()
        if w[:1] == ["c"]: clocks = max(clocks, int(w[1]))
        elif w[:1] == ["m"]: seen[int(w[1])] = seen.get(int(w[1]), 0) | int(w[2], 16)
        elif w[:1] == ["d"] and len(w) == 6: first.setdefault(int(w[3]), dict(name=names[int(w[3])], at=int(w[1]), rtl=w[4][-40:], read=w[5][-40:], where=w[2]))
    masks = [m for _, m in regs.values()]; still = [n for k, n in enumerate(regs) if not seen.get(k)]
    return dict(registers=len(regs), bits=sum(m.bit_count() for m in masks), bits_seen_at_0_and_1=sum(seen.get(k, 0).bit_count() for k in range(len(masks))), registers_that_never_moved=still, arrays=len(names) - len(regs) - sum(n.startswith("output ") for n in names),
                x_read_at=odd, clocks=clocks, differences=sorted(first.values(), key=lambda x: x["at"]))


DRIVER = """
// random values for one input. Another habit every 256 clocks: a single bit has another share of ones; a wide input is random, sparse, small, one of four values
// (so that numbers meet again), beside one of them by one bit, a single one, or it stands still
module shake_in #(parameter int W = 1, parameter int K = 1) (input wire clk, output logic [W-1:0] q);
    localparam int N = (W + 31) / 32;
    int n = K * 41, habit = 0, share = 128;
    logic [3:0][W-1:0] few;
    always_ff @(posedge clk) begin
        automatic logic [N*32-1:0] r, s;
        automatic int i = int'($urandom_range(3));
        for (int k = 0; k < N; k++) begin r[32*k +: 32] = $urandom; s[32*k +: 32] = $urandom & $urandom; end
        n <= n + 1;
        if (n % 256 == 0) begin habit <= int'($urandom_range(8)); few[i] <= r[W-1:0]; share <= (int'($urandom_range(6)) * 256 + 5) / 6; end
        if (W == 1) q <= W'(int'($urandom_range(255)) < share);
        else case (habit)
            0, 1, 2: q <= r[W-1:0];
            3:       q <= r[W-1:0] & s[W-1:0];
            4:       q <= r[W-1:0] & W'(7);
            5:       q <= few[i];
            6:       q <= few[i] ^ (W'(1) << $urandom_range(W - 1));
            7:       q <= W'(1) << $urandom_range(W - 1);
            default: q <= few[0];
        endcase
    end
endmodule
"""
MAIN = """// clocks until the number or the seconds are used up
#include "Vshake.h"
#include "verilated.h"
#include <cstdlib>
#include <ctime>
int main(int argc, char **argv) {
    VerilatedContext c; c.commandArgs(argc, argv); Vshake top(&c); long clocks = atol(argv[1]), limit = atol(argv[2]); top.clk = 0; top.eval();
    for (long i = 0; i < clocks && !c.gotFinish() && ((i & 255) || clock() / CLOCKS_PER_SEC < limit); i++) for (int k = 1; k >= 0; k--) { c.timeInc(1); top.clk = k; top.eval(); }
    top.final(); return 0;
}
"""


def module_source(work, block):
    """Find the layout module in the synthesis manifest, even when it shares a file."""
    files = [Path(f) for f in json.loads((work / "sources.json").read_text())]
    for f in sorted(files, key=lambda f: f.stem != block):
        if re.search(rf"^module {re.escape(block)}\b", (work / "src" / f).read_text(), re.M):
            return f
    raise Missing(f"no module {block} in {work.name}/sources.json")


def shake(tree, run, clocks=1000000, limit=120):
    """Random values at every input of the block, no bench needed: what its tests do not reach moves, too. Both sides get the same, so the rules of the inputs do not matter:
    what is broken by them is broken in the same way, unless a number points outside of its range (there everybody may read what he likes: look at it)."""
    job = json.loads((JOBS / f"{run}.json").read_text()); block = job["block"]; path = tree / module_source(RUNS / run, block); text = path.read_text(); head, a, b = head_of(text, block)
    given = dict(zip(*[iter(job["kv"].get("PARAMS", "").split())] * 2)); par, last = [], ("parameter", ""); w = tree / "random"; w.mkdir()
    for x in lists(head)[0]:                                          # (parameter or localparam, type, name, default); a name alone goes on with what stands before it
        if m := re.match(r"(?:(parameter|localparam)\b)?\s*(.*?)\s*(\w+)\s*=(?!=)(.*)$", x, re.S): last = (m[1] or last[0], m[2] if m[1] or m[2] else last[1]); par.append((*last, m[3], m[4].strip()))
    clock = next((n for n in ("clk", job["kv"].get("CLK_PORT", ""), "lclk") if n and re.search(rf"\b{n}\b", head)), None); typed = lambda d: d if re.match(r"(?!signed\b)[a-z]", d) else "logic " + d
    pins = [(way, typed(d), n) for way, d, n in ports(head) if n != clock]; resets = [n for way, d, n in pins if way == "input" and d == "logic " and re.fullmatch(r"\w*rst\w*_n|\w*resetn", n)]
    nl = "\n"; top = f"""
module shake (input wire clk);
    {' '.join(re.findall(r"import\s[^;]*;", re.sub(r"//[^\n]*", "", head)))}
{nl.join(f"    localparam {kind} {n} = {given.get(n, v)};" for _, kind, n, v in par)}
{nl.join(f"    {d} {n};" for _, d, n in pins)}
{nl.join(f"    logic [$bits({n})-1:0] in{k}; shake_in #(.W($bits({n})), .K({k})) u_in{k} (.clk, .q(in{k})); always_comb {{>>{{{n}}}}} = in{k};" for k, (way, _, n) in enumerate(pins, 1) if way == "input" and n not in resets)}
    int n = 0, low = 8;                              // a reset now and then in the first tenth, later the block has the time to come out of its start
    always_ff @(posedge clk) begin n <= n + 1; low <= n < {clocks // 10} && $urandom_range(9999) == 0 ? 5 : low > 0 ? low - 1 : 0; end
{nl.join(f"    initial {n} = 1'b0; always_ff @(posedge clk) {n} <= low == 0;" for n in resets)}
    {block} #({', '.join(f'.{n}({n})' for word, _, n, _ in par if word == "parameter")}) dut (.*{'' if clock in ('clk', None) else f', .{clock}(clk)'});
endmodule
"""
    (w / path.name).write_text(text + "\n" + OFF + top + DRIVER); (w / "main.cpp").write_text(MAIN)
    # Include packages in synthesis order. Verilator's module lookup also needs files such
    # as vec_tables.sv, where none of the module names matches the file name.
    files = []
    for r in [run, *(Path(x).name for x in job["kv"].get("MACROS", "").split())]:
        config = JOBS / f"{r}.json"
        if not config.exists(): continue
        for f in json.loads(config.read_text())["kv"].get("FILES", "").split():
            src = tree / f
            if src == path or src in files or not src.is_file(): continue
            content = src.read_text()
            modules = re.findall(r"^\s*module\s+(\w+)", content, re.M)
            if re.search(r"^\s*package\s", content, re.M) or any(m != src.stem for m in modules):
                files.append(src)
    dirs = sorted({str(p.parent) for p in tree.glob("rtl/**/*.sv")} | {str(p.parent) for p in tree.glob("third_party/**/*.sv")}); (tree / "differ").unlink(missing_ok=True); t = time.time()
    hier = []
    repeated = {"mac_tile_fp4_core": "pe_row_fp4", "attn_tile": "attn_group"}
    if block in repeated:
        # Use the same hierarchy as tb/run.py and tb/attn/run.py. Compiling
        # the full set of repeated groups twice can exhaust memory.
        vlt = w / "rows.vlt"
        vlt.write_text(f'`verilator_config\nhier_block -module "{repeated[block]}"\n')
        hier = ["--hierarchical", "-Wno-UNOPTFLAT", str(vlt)]
    r = subprocess.run([f"{tree}/bin/verilator", "--cc", "--exe", "--build", "-j", "1", "-O3", "--no-assert", "--no-timing", "-Wno-lint", "-Wno-style", "--top-module", "shake", "--Mdir", str(w / "obj"), "-CFLAGS", "-O1", "+libext+.sv+.v", *hier,
                        *(f"-I{d}" for d in dirs), *map(str, files), str(w / path.name), str(w / "main.cpp")], capture_output=True, text=True, env=os.environ | dict(PATH=f"{S}/eda/bin:{os.environ['PATH']}"))
    if r.returncode: print("random: " + "\n".join(l[:300] for l in (r.stdout + r.stderr).splitlines() if "rror" in l)[:1500]); return dict(built=False)
    built = round(time.time() - t); subprocess.run([str(w / "obj/Vshake"), str(clocks), str(limit)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); return dict(built=True, seconds_to_build=built, seconds=round(time.time() - t - built))


def look_inside(tree, path, outside):
    """The bench finds the inner signals of the block one level deeper, in u_rtl (--inside). Its ports stay where they are; a force counts for both sides."""
    n = 0
    for p in tree.glob("tb/**/*.sv"):
        t = p.read_text(errors="replace"); at = rf"{re.escape(path)}\.(?!u_rtl\b|u_gl\b)"
        u = re.sub(rf"force\s+{at}(\w+)\s*=\s*([^;]+);", lambda m: m[0] if m[1] in outside else f"begin force {path}.u_rtl.{m[1]} = {m[2]}; force {path}.u_gl.\\{m[1]} = {m[2]}; end", t)
        u, k = re.subn(rf"\b{at}(\w+)", lambda m: m[0] if m[1] in outside else f"{path}.u_rtl.{m[1]}", u); n += k
        if u != t: p.write_text(u)
    if not n: sys.exit(f"--inside {path}: no bench looks into it")


def replace(tree, run, pair, read=False, inside=None, bench_reset=False):
    job = json.loads((JOBS / f"{run}.json").read_text()); block, work = job["block"], RUNS / run
    if read:                                                          # beside it stands exactly the RTL that the synthesis has read
        for f in json.loads((work / "sources.json").read_text()): (tree / f).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(work / "src" / f, tree / f)
    old = [f for f, h in json.loads((work / "sources.json").read_text()).items() if not (tree / f).exists() or hashlib.sha256((tree / f).read_bytes()).hexdigest() != h]
    if old: print(f"{run}: RTL changed since the layout: {' '.join(old)}")
    f = module_source(work, block); path = tree / f; text = (work / "src" / f).read_text(); head, a, b = head_of(text, block)
    if read: gl, regs, odd, words, mark = as_read(work, block, tree); pair = True
    else: gl = gzip.open(work / f"gates/{block}_gl.v.gz", "rt").read(); mark = hashlib.sha256(gl.encode()).hexdigest()[:12]
    given = dict(zip(*[iter(job["kv"].get("PARAMS", "").split())] * 2)); used = job["kv"].get("RAMS")
    params = parameters(head)
    check = "".join(f"    if ({p} != ({given.get(p, v.strip())})) begin : gen_{p.lower()} $error(\"{block}: the layout was made with {p} = {given.get(p, v.strip())}\"); end\n" for p, v in params)
    names = [(d, n) for way, d, n in ports(head) if way == "output"]; beside = ""
    gl, where = (gl, {}) if read else switches(gl, block, tree, {n for d, n in names if not d.strip()})
    if inside: assert pair, "--inside needs --read or --pair"; look_inside(tree, inside, {n for _, _, n in ports(head)})
    if pair:                                                          # its outputs end in wires of their own
        # The UCIe adapter has both pl_data and r_pl_data. Keep all reference wires private.
        port_names = {n for _, _, n in ports(head)}
        prefix = "r_"
        while any(prefix + n in port_names for _, n in names): prefix = "_" + prefix
        beside = "".join(f"    {d if re.match(r'[a-z]', d) else 'logic ' + d} {prefix}{n};\n" for d, n in names) + f"    {block}_rtl #({', '.join(f'.{p}({p})' for p, _ in params)}) u_rtl (.*{''.join(f', .{n}({prefix}{n})' for _, n in names)});\n"
    # A bench that starts with the reset low gives the netlist no edge, and "always @(posedge clk or negedge rst)" sees nothing else: registers
    # behind a clock gate would keep contents that no real chip has. So the netlist's reset starts high and falls at the first falling clock.
    resets = [n for way, d, n in ports(head) if way == "input" and not d and re.fullmatch(r"\w*rst\w*_n|\w*resetn", n)]
    clock = next((n for n in ("clk", job["kv"].get("CLK_PORT", ""), "lclk") if n and re.search(rf"\b{n}\b", head)), None); early = ""
    # A bench that drives its own reset edge before the first clock needs
    # that edge at the gate inputs immediately, including in RTL subblocks.
    if bench_reset: resets = []
    if clock: early = "".join(f"    logic {n}_g = 1'b1; always_ff @(negedge {clock}) {n}_g <= {n};\n" for n in resets)
    late = "".join(f", .{n}({n}_g)" for n in resets) if clock else ""
    if read: late = ""; early, where = compare(regs, words, [n for _, n in names], clock or "`RD_CLOCK", tree, prefix)          # no gated clocks here, the reset is the RTL's; a block of wires alone takes the clock of its bench
    head = re.sub(rf"^module {block}\b", f"/* verilator lint_off DECLFILENAME */\nmodule {block}", head, count=1); wrapper = f"{head}\n/* verilator lint_save */\n{OFF}{check}{beside}{early}    {block}_gl u_gl (.*{late});\n/* verilator lint_restore */\nendmodule"
    beside_rtl = re.sub(rf"^module {block}\b", f"module {block}_rtl", text[a:b], count=1, flags=re.M) + "\n\n" if pair else ""
    have = set(re.findall(r"^module (\w+)", "\n".join(p.read_text(errors="replace") for p in tree.glob("rtl/**/*.sv")), re.M))
    more = [c for c in cells(gl, (Path(used) / "rams.sv").read_text() if used else "") if re.match(r"module (\w+)", c)[1] not in have]
    path.write_text(text[:a] + beside_rtl + wrapper + text[b:] + "\n\n// finished netlist of " + run + "\n" + OFF + gl + "\n" + "\n".join(more) + "\n")
    print(f"{block}: {gl.count(chr(10))} lines, {len(more)} models, parameters {', '.join(f'{p}={given.get(p, v.strip())}' for p, v in params) or 'none'}"); return {run: mark}, (where, regs, odd) if read else {f"{block} {k}": w for k, w in where.items()}


def once(tree, test, fault):
    """One run of the test command; what it said."""
    (tree / "fault").unlink(missing_ok=True)
    if fault: (tree / "fault").write_text(f"{fault}\n")
    env = os.environ | dict(BUILD_ROOT=str(tree / "build"), JOBS=os.environ.get("JOBS", "1"), PATH=f"{tree}/bin:{S}/eda/bin:{os.environ['PATH']}"); t = time.time()
    while "=" in test[0]: env.update([test[0].split("=", 1)]); test = test[1:]           # settings in front of the command, as in a shell
    log = tree / (f"log_fault{fault}.txt" if fault else "log.txt")
    with open(log, "w") as f:
        run = subprocess.Popen([str(S / "eda/bin/python3"), *test], cwd=tree, env=env, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
        signal.signal(signal.SIGTERM, lambda *_: (os.killpg(run.pid, signal.SIGKILL), sys.exit(1)))         # who stops this script stops the simulator too
        rc = run.wait()
    text = log.read_text(errors="replace"); m = re.findall(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+) SKIP=(\d+)", text); n = [sum(int(x[i]) for x in m) for i in range(4)]
    if rc and not m: print("\n".join(l[:300] for l in text.splitlines() if "%Error" in l or "rror:" in l)[:1500])
    names = sorted(set(re.findall(r"\*\*\s+(\S+)\s+FAIL\b", text)))
    return dict(returncode=rc, tests=n[0], passed=n[1], failed=n[2], skipped=n[3], failed_tests=names, seconds=round(time.time() - t))


def small(tree):
    """The disk is short: of a test that has passed only the logs and results stay. One that has not keeps its build."""
    for d in ("build", "rtl", "tb", "third_party"): shutil.rmtree(tree / d, ignore_errors=True)
    for f in tree.glob("as_read.*"): f.unlink()


def main():
    argv = sys.argv[1:]; cut = argv.index("--"); test = argv[cut + 1:]; short = test[test.index("---") + 1:] if "---" in test else None      # --- shorter command for the planted faults
    if short: test = test[:test.index("---")]
    if test == ["none"]: test = []                                    # no bench: only random values at the inputs (with --read)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument("runs", nargs="+"); p.add_argument("--src"); p.add_argument("--pair", action="store_true")
    p.add_argument("--bench-reset", action="store_true", help="pass through the bench's reset edge before the first rising clock")
    p.add_argument("--faults", type=int, default=0); p.add_argument("--tree"); p.add_argument("--json"); p.add_argument("--known", default=""); p.add_argument("--inside"); p.add_argument("--read", action="store_true"); a = p.parse_args(argv[:cut])
    src = Path(a.src or json.loads((JOBS / f"{a.runs[0]}.json").read_text())["src"]); tree = Path(a.tree or S / "build/lay_sign" / "+".join(r.split("_asap7")[0] for r in a.runs))
    out = Path(a.json) if a.json else tree / "gate_tests.json"
    for x in tree.glob("*"): shutil.rmtree(x) if x.is_dir() else x.unlink()
    for d in ("rtl", "tb", "third_party"):
        if (src / d).exists(): shutil.copytree(src / d, tree / d, ignore=shutil.ignore_patterns("__pycache__", "build", "*.vcd"))
    (tree / "results").mkdir(parents=True); made, where = {}, {}
    if a.read:
        try: made, names = replace(tree, a.runs[0], True, True, a.inside)
        except Missing as e: row = dict(read={a.runs[0]: mark_of_read(a.runs[0])}, error=str(e), equal=None, tests=0, passed=0, failed=0, failed_tests=[], clocks=0, registers=0, x_read_at=[], differences=[]); out.write_text(json.dumps(row, indent=1)); sys.exit(str(e))
    else:
        for r in a.runs: x, y = replace(tree, r, a.pair, inside=a.inside, bench_reset=a.bench_reset); made |= x; where |= y
    if a.read:
        (tree / "bin").mkdir(); v = tree / "bin/verilator"; v.write_text(f"#!/bin/bash\n# the same contents on both sides at the start, the same value for every x; a block without a clock is compared at the falling clock of the bench (its signal clk)\n"
            f"for a in \"$@\"; do case $before in --top-module|--top) top=$a ;; esac; before=$a; done\nexec {S}/eda/bin/verilator \"$@\" ${{top:+\"+define+RD_CLOCK=$top.clk\"}} --x-initial 0 --x-assign 1 -Wno-fatal\n"); v.chmod(0o755)
        seen = {}; row = dict(read=made, test=" ".join(test)) | (once(tree, test, 0) if test else dict(tests=0, passed=0, failed=0, failed_tests=[])) | differences(tree, *names, seen)
        if (tree / "differ").exists(): (tree / "differ").rename(tree / "differ_tests")
        x = shake(tree, a.runs[0]); y = differences(tree, *names, seen); row["random"] = x | {k: y[k] for k in ("clocks", "differences")}
        for k in ("bits_seen_at_0_and_1", "registers_that_never_moved"): row[k + "_with_random"] = y[k]
        # no difference in 1,000 clocks and more: whatever a test says then, it says of the RTL as well. A difference under random values only wants an eye:
        # they also do what no neighbour ever does. For a block without a bench they are all there is
        row["equal"] = False if row["differences"] else True if row["passed"] and row["clocks"] >= 1000 or not test and y["clocks"] >= 1000 and not y["differences"] else None
        out.write_text(json.dumps(row, indent=1)); print(json.dumps(row)[:3000], flush=True)
        if row["equal"]: small(tree)
        sys.exit(0 if row["equal"] else 1)
    row = dict(netlists=made, test=" ".join(test), fault=None) | once(tree, test, 0); row["faults"] = []; known = a.known.split(",") if a.known else []
    row["fail_with_the_rtl_too"] = [n for n in row["failed_tests"] if n.split(".")[-1] in known]; row["failed"] -= len(row["fail_with_the_rtl_too"])
    out.write_text(json.dumps(row, indent=1)); print(json.dumps(row), flush=True); good = row["tests"] and not row["failed"] and (row["returncode"] == 0 or row["fail_with_the_rtl_too"])
    for k in range(1, a.faults + 1) if good else ():                             # the same build, one gate inverted
        x = once(tree, short or test, k); x["gate"] = ", ".join(w for n, w in where.items() if n.endswith(f" {k}")); x["seen"] = bool(x["returncode"] or x["failed"]); row["faults"].append(x)
        out.write_text(json.dumps(row, indent=1)); print("fault", k, json.dumps(x), flush=True)
    good = good and all(x["seen"] for x in row["faults"])
    if good: small(tree)
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    main()

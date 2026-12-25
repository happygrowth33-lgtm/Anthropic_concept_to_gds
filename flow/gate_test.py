#!/usr/bin/env python3
"""The existing tests of a block on its finished netlist: the module is replaced by the netlist of a layout, the tests stay as they are.

  python3 gate_test.py <run> [<run> ...] [--src <copy of the repository>] [--pair] [--faults <n>] [--tree <folder>] [--json <file>] [--known <tests>] -- <test command> [--- <shorter command for the planted faults>]
  python3 gate_test.py hbf_rd_dir_asap7_900_PL_LG7_cg_hard -- tb/hbf/run.py read PL_LG=7

A copy of the sources is made (rtl, tb, third_party, by default from where the run was started) in which <block>.sv becomes a
module with the name, parameters and ports of the layout's RTL that holds only <block>_gl. Each parameter must have the value of the layout, otherwise the build stops. Memories of the netlist (ram2p_*) are the RTL models ram_1r1w and
hbf_ram_bw behind the names of the outlines, clock gates a latch and an AND.
  Settings may stand in front of a command, as in a shell: CASE=mixed tb/hbf/run.py ...
  --known a,b  tests that fail with the RTL alone as well: they are named in the result and do not count
  --pair       the RTL runs beside the netlist on the same inputs as <block>_rtl u_rtl, for benches that look into the block;
               what leaves the module is the netlist's
  --faults n   proof that the test sees the netlist: afterwards the test runs n times more, each time with another gate of the netlist
               inverted (they are switches in the same build, chosen by the number in the file <tree>/fault)
In the queue: lay.py sim <run>. The result is in <tree>/gate_tests.json or --json: command, passed or failed, hash of the netlist, faults planted and seen.
"""
import argparse, gzip, hashlib, json, os, random, re, shutil, signal, subprocess, sys, time
from pathlib import Path

S = Path(os.environ.get("LAY_HOME", "$S/lay")).parent
RUNS, JOBS = S / "lay/runs", S / "lay/jobs"
OFF = "".join(f"/* verilator lint_off {w} */\n" for w in "WIDTH PINMISSING PINCONNECTEMPTY UNOPTFLAT MULTITOP SYNCASYNCNET UNUSED UNDRIVEN DECLFILENAME LATCH GENUNNAMED VARHIDDEN PROCASSINIT BLKSEQ".split())


def head_of(text, block):
    """Head of the module, up to the ");" that ends its ports, and where the module begins and ends."""
    a = re.search(rf"^module {block}\b", text, re.M).start(); b = text.index("endmodule", a) + 9
    m = re.compile(r"^\s*\);", re.M).search(text, a); return text[a:m.end()], a, b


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


def switches(netlist, block, tree, seed=1):
    """Puts a switch into FAULTS gates, spread over the netlist: gate k is inverted while the file <tree>/fault holds the number k."""
    lines = netlist.splitlines(); at = [i for i, l in enumerate(lines) if re.match(r"\s*assign (\\\S+ |\w+) = .*[&|^~].*;$", l)]; rnd = random.Random(seed); where = {}
    for k in range(1, FAULTS + 1):
        i = rnd.choice(at[len(at) * (k - 1) // FAULTS: len(at) * k // FAULTS]); a, b = lines[i].split(" = ", 1); lines[i] = f"{a} = ({b.rstrip().rstrip(';')}) ^ (planted == {k});"; where[k] = a.split("assign ", 1)[1].strip()
    i = next(i for i, l in enumerate(lines) if l.startswith(f"module {block}_gl")); i = next(k for k in range(i, len(lines)) if lines[k].rstrip().endswith(");"))
    lines.insert(i + 1, f"  integer planted = 0, planted_file, planted_read;\n  initial begin planted_file = $fopen(\"{tree}/fault\", \"r\"); if (planted_file != 0) begin planted_read = $fscanf(planted_file, \"%d\", planted); $fclose(planted_file); end end")
    return "\n".join(lines), where


def replace(tree, run, pair):
    job = json.loads((JOBS / f"{run}.json").read_text()); block, work = job["block"], RUNS / run
    old = [f for f, h in json.loads((work / "sources.json").read_text()).items() if not (tree / f).exists() or hashlib.sha256((tree / f).read_bytes()).hexdigest() != h]
    if old: print(f"{run}: RTL changed since the layout: {' '.join(old)}")
    path = next(p for p in tree.glob(f"rtl/**/{block}.sv")); text = next((work / "src").glob(f"rtl/**/{block}.sv")).read_text(); head, a, b = head_of(text, block)
    gl = gzip.open(work / f"gates/{block}_gl.v.gz", "rt").read(); mark = hashlib.sha256(gl.encode()).hexdigest()[:12]
    gl, where = switches(gl, block, tree)
    given = dict(zip(*[iter(job["kv"].get("PARAMS", "").split())] * 2)); used = job["kv"].get("RAMS")
    params = re.findall(r"^\s*parameter\s+(?:[\w:]+\s+)*?(?:\[[^\]]*\]\s*)?(\w+)\s*=\s*([^,/\n]+)", head, re.M)
    check = "".join(f"    if ({p} != ({given.get(p, v.strip())})) begin : gen_{p.lower()} $error(\"{block}: the layout was made with {p} = {given.get(p, v.strip())}\"); end\n" for p, v in params)
    names = re.findall(r"^\s*output\s+(?:wire|logic|reg)?\s*(\S.*?)??\s*(\w+)\s*,?\s*(?://.*)?$", head, re.M); beside = ""
    if pair:                                                          # its outputs end in wires of their own
        beside = "".join(f"    {d if re.match(r'[a-z]', d) else 'logic ' + d} r_{n};\n" for d, n in names) + f"    {block}_rtl #({', '.join(f'.{p}({p})' for p, _ in params)}) u_rtl (.*{''.join(f', .{n}(r_{n})' for _, n in names)});\n"
    # A bench that starts with the reset low gives the netlist no edge, and "always @(posedge clk or negedge rst)" sees nothing else: registers
    # behind a clock gate would keep contents that no real chip has. So the netlist's reset starts high and falls at the first falling clock.
    resets = [n for n in re.findall(r"^\s*input\s+(?:wire|logic)?\s*(\w+)\s*,?\s*(?://.*)?$", head, re.M) if re.fullmatch(r"\w*rst\w*_n|\w*resetn", n)]
    clock = next((n for n in ("clk", job["kv"].get("CLK_PORT", ""), "lclk") if n and re.search(rf"\b{n}\b", head)), None); early = ""
    if clock: early = "".join(f"    logic {n}_g = 1'b1; always_ff @(negedge {clock}) {n}_g <= {n};\n" for n in resets)
    ports = "".join(f", .{n}({n}_g)" for n in resets) if clock else ""
    head = re.sub(rf"^module {block}\b", f"/* verilator lint_off DECLFILENAME */\nmodule {block}", head, count=1); wrapper = f"{head}\n/* verilator lint_save */\n{OFF}{check}{beside}{early}    {block}_gl u_gl (.*{ports});\n/* verilator lint_restore */\nendmodule"
    beside_rtl = re.sub(rf"^module {block}\b", f"module {block}_rtl", text[a:b], count=1, flags=re.M) + "\n\n" if pair else ""
    have = set(re.findall(r"^module (\w+)", "\n".join(p.read_text(errors="replace") for p in tree.glob("rtl/**/*.sv")), re.M))
    more = [c for c in cells(gl, (Path(used) / "rams.sv").read_text() if used else "") if re.match(r"module (\w+)", c)[1] not in have]
    path.write_text(text[:a] + beside_rtl + wrapper + text[b:] + "\n\n// finished netlist of " + run + "\n" + OFF + gl + "\n" + "\n".join(more) + "\n")
    print(f"{block}: {gl.count(chr(10))} lines, {len(more)} models, parameters {', '.join(f'{p}={given.get(p, v.strip())}' for p, v in params) or 'none'}"); return {run: mark}, {f"{block} {k}": w for k, w in where.items()}


def once(tree, test, fault):
    """One run of the test command; what it said."""
    (tree / "fault").unlink(missing_ok=True)
    if fault: (tree / "fault").write_text(f"{fault}\n")
    env = os.environ | dict(BUILD_ROOT=str(tree / "build"), JOBS=os.environ.get("JOBS", "1"), PATH=f"{S}/eda/bin:{os.environ['PATH']}"); t = time.time()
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


def main():
    argv = sys.argv[1:]; cut = argv.index("--"); test = argv[cut + 1:]; short = test[test.index("---") + 1:] if "---" in test else None      # --- shorter command for the planted faults
    if short: test = test[:test.index("---")]
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument("runs", nargs="+"); p.add_argument("--src"); p.add_argument("--pair", action="store_true")
    p.add_argument("--faults", type=int, default=0); p.add_argument("--tree"); p.add_argument("--json"); p.add_argument("--known", default=""); a = p.parse_args(argv[:cut])
    src = Path(a.src or json.loads((JOBS / f"{a.runs[0]}.json").read_text())["src"]); tree = Path(a.tree or S / "build/lay_sign" / "+".join(r.split("_asap7")[0] for r in a.runs))
    out = Path(a.json) if a.json else tree / "gate_tests.json"
    for x in tree.glob("*"): shutil.rmtree(x) if x.is_dir() else x.unlink()
    for d in ("rtl", "tb", "third_party"):
        if (src / d).exists(): shutil.copytree(src / d, tree / d, ignore=shutil.ignore_patterns("__pycache__", "build", "*.vcd"))
    (tree / "results").mkdir(parents=True); made, where = {}, {}
    for r in a.runs: x, y = replace(tree, r, a.pair); made |= x; where |= y
    row = dict(netlists=made, test=" ".join(test), fault=None) | once(tree, test, 0); row["faults"] = []; known = a.known.split(",") if a.known else []
    row["fail_with_the_rtl_too"] = [n for n in row["failed_tests"] if n.split(".")[-1] in known]; row["failed"] -= len(row["fail_with_the_rtl_too"])
    out.write_text(json.dumps(row, indent=1)); print(json.dumps(row), flush=True); good = row["tests"] and not row["failed"] and (row["returncode"] == 0 or row["fail_with_the_rtl_too"])
    for k in range(1, a.faults + 1) if good else ():                             # the same build, one gate inverted
        x = once(tree, short or test, k); x["gate"] = ", ".join(w for n, w in where.items() if n.endswith(f" {k}")); x["seen"] = bool(x["returncode"] or x["failed"]); row["faults"].append(x)
        out.write_text(json.dumps(row, indent=1)); print("fault", k, json.dumps(x), flush=True)
    (tree / "fault").unlink(missing_ok=True); sys.exit(0 if good and all(x["seen"] for x in row["faults"]) else 1)


if __name__ == "__main__":
    main()

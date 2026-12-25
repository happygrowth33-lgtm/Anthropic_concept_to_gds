#!/usr/bin/env python3
"""My blocks as the synthesis reads them, in the existing tests: a construct that Yosys' front end understands in another way than the simulator shows
up here, not after the layout. (Trap found by the link engineer on 25 December: x[2'(i + k)] with signed i and k.)

  python3 as_read.py <block>[:PARAM=value,...] ... -- <settings and test command, run in a copy of rtl_npu>
Each block is read with the sources, defines, memories and macros of its layout job, written as word-level Verilog (read/<block>.v) and takes the place of
its RTL in the copy; memories and macros in it stay the RTL models. Result: a line read/done.txt, log: build/lay_npu/read_<first block>/log.txt."""
import gzip, hashlib, json, os, re, subprocess, sys, time
from pathlib import Path
N = Path(__file__).resolve().parent; L = N.parent; S = L.parent; SRC = L / "rtl_npu"; OUT = N / "read"
sys.path.insert(0, str(L / "flow"))


def read(block, given):
    j = next(json.loads(p.read_text()) for p in sorted((L / "jobs").glob(f"{block}_asap7_*.json")) if json.loads(p.read_text())["src"].endswith("rtl_npu")); kv = j["kv"]; files = kv["FILES"].split()
    macros = [Path(m).name.split("_asap7")[0] for m in kv.get("MACROS", "").split()]
    more = [f for m in kv.get("MACROS", "").split() for f in json.loads((L / "jobs" / f"{Path(m).name}.json").read_text())["kv"]["FILES"].split()]; more = [f for f in dict.fromkeys(more) if f not in files]
    if any("fp4_quant" in f or "eng_" in f for f in more) and "rtl/engine/eng_pkg.sv" not in files: files = ["rtl/engine/eng_pkg.sv"] + files
    out = OUT / f"{block}{''.join('_' + k + v for k, v in given.items())}.v"; key = hashlib.sha256(b"".join((SRC / f).read_bytes() for f in files + more) + repr(given).encode()).hexdigest()
    if not (out.exists() and out.with_suffix(".key").exists() and out.with_suffix(".key").read_text() == key):
        mk = L / f"flow/{block}.mk"; defs = " ".join(dict.fromkeys(re.findall(r"-D\w+(?:=\w+)?", mk.read_text() if mk.exists() else "")))
        ys = f"""read_slang -D SYNTHESIS {defs} --unroll-limit=200000 --top {block} {' '.join(f'-G {k}={v}' for k, v in given.items())} {' '.join(f'--blackboxed-module {m}' for m in macros)} {' '.join('/r/' + f for f in files + more)} {'/rams/rams.sv' if kv.get('RAMS') else ''}
hierarchy -check -top {block}; proc; flatten; opt_expr; opt_clean; opt; wreduce; peepopt; opt_clean; rename {block} {block}_gl; bwmuxmap; opt_clean; stat; write_verilog -noattr /o/{out.name}"""
        (OUT / f"{block}.ys").write_text(ys)
        with open(OUT / f"{block}.log", "w") as log:
            r = subprocess.run(["docker", "run", "--rm", "--name", f"npu_read_{block}", "--cpus", "1", "--memory", "1300m", "-v", f"{SRC}:/r:ro", "-v", f"{OUT}:/o", *(["-v", f"{kv['RAMS']}:/rams:ro"] if kv.get("RAMS") else []),
                                "openroad/orfs:latest", "bash", "-lc", f"cd /OpenROAD-flow-scripts/flow && source ../env.sh >/dev/null 2>&1; yosys -m slang /o/{block}.ys"], stdout=log, stderr=log)
        t = (OUT / f"{block}.log").read_text()
        if r.returncode: sys.exit(f"{block}: " + "\n".join(l for l in t.splitlines() if "rror" in l)[:1500])
        v = out.read_text()                                         # a macro has no parameters; what the front end notes there are its local constants
        for m in macros: v = re.sub(rf"^(\s+{m}) #\(\n(?:\s+\.\w+\([^\n]*\n)+\s+\) ", r"\1 ", v, flags=re.M)
        out.write_text(v); out.with_suffix(".key").write_text(key); print(block, "registers", sum(int(a) for a in re.findall(r"^\s*(\d+)\s.*\$_?a?s?dffe?s?r?e?\b", t, re.M)), "warnings", len(re.findall("^Warning", t, re.M)), flush=True)
    return kv | {"FILES": " ".join(files)}, out


def main():
    cut = sys.argv.index("--"); blocks = sys.argv[1:cut]; test = sys.argv[cut + 1:]; home = OUT / "home" / blocks[0].split(":")[0]; runs = []
    for b in blocks:
        b, _, g = b.partition(":"); given = dict(x.split("=") for x in g.split(",") if x); kv, net = read(b, given); r = f"{b}_asap7_read"; w = home / "lay/runs" / r; (w / "gates").mkdir(parents=True, exist_ok=True); (home / "lay/jobs").mkdir(parents=True, exist_ok=True)
        if not (w / "src").exists(): (w / "src").symlink_to(SRC)
        (w / "sources.json").write_text(json.dumps({f: hashlib.sha256((SRC / f).read_bytes()).hexdigest() for f in kv["FILES"].split()}))
        (home / "lay/jobs" / f"{r}.json").write_text(json.dumps(dict(run=r, block=b, src=str(SRC), kv=kv | {"PARAMS": " ".join(f"{k} {v}" for k, v in given.items())})))
        with gzip.open(w / f"gates/{b}_gl.v.gz", "wt") as f: f.write(net.read_text())
        runs.append(r)
    if not (home / "eda").exists(): (home / "eda").symlink_to(S / "eda")
    if test == ["read"]: return
    os.environ["LAY_HOME"] = str(home / "lay")
    import gate_test as g
    g.switches = lambda netlist, *a, **k: (netlist, {})                             # its planted faults need a flat netlist of gates
    g.OFF += "".join(f"/* verilator lint_off {w} */\n" for w in "CASEOVERLAP CASEINCOMPLETE CMPCONST UNSIGNED".split())
    t = time.time(); res = OUT / f"{blocks[0].split(':')[0]}.json"; sys.argv = ["gate_test.py", *runs, "--src", str(SRC), "--tree", str(S / f"build/lay_npu/read_{blocks[0].split(':')[0]}"), "--json", str(res), "--", *test]
    try: g.main()
    finally:
        q = json.loads(res.read_text()) if res.exists() else {}
        with open(OUT / "done.txt", "a") as f: f.write(f"{time.strftime('%H:%M')} {' '.join(blocks)} | {' '.join(test)} | tests {q.get('tests')} passed {q.get('passed')} failed {q.get('failed')} skipped {q.get('skipped')} {time.time() - t:.0f} s\n")


main()

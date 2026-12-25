#!/usr/bin/env python3
"""prove.py: the changed files give the same circuit.   python3 prove.py [unit ...] -> proof.json
Two ways. (1) What the synthesis reads: text without comments and assertions, SYNTHESIS set (layouts.py); equal text needs nothing more. (2) yosys with slang reads each unit
at full size out of merge/repo and out of the patched files, as the layout flow reads its sources; every register, gate and wire of the one must have its like in the other,
apart from the names that yosys gives (blk's same.py, work_hbf_blk)."""
import hashlib, json, os, re, subprocess, sys, threading, time
from pathlib import Path
H = Path(__file__).resolve().parent; R = H.parent / "repo"; S = H.parents[1]; sys.path[:0] = [str(H.parent), str(S / "work_hbf_blk")]; sys.dont_write_bytecode = True; sys.setrecursionlimit(200000)
import layouts, types
same = types.ModuleType("same"); exec((S / "work_hbf_blk/same.py").read_text().split("\nt = threading.Thread")[0], same.__dict__)      # its functions, not its command line
YOSYS = "/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys"; md5 = lambda b: hashlib.md5(b).hexdigest()[:8]
changed = sorted(p.name for p in (H / "rtl/hbf").glob("*.sv"))
P = ["hbf_ecc/bch_code_pkg", "hbf/hbf_pkg", "hbf/hbf_mgt_pkg", "hbf/hbf_csr_pkg", "hbf/hbf_boot_pkg", "hbf/hbf_wr_pkg"]
UNITS = {"hbf_channel": ["hbf_rd_core", "hbf_wr_ctl", "hbf_dat", "hbf_blk", "hbf_mgt", "hbf_route", "hbf_boot"], "hbf_blk_eng": [], "hbf_csr": [], "hbf_wr_ld": [], "hbf_rd_port": []}   # top: black boxes
SRC = {f"{d}/{p.stem}": p for d in ("hbf", "hbf_ecc") for p in sorted((R / "rtl" / d).glob("*.sv"))}
TEXT = {f: layouts.text(p.read_bytes()).decode() for f, p in SRC.items()}            # without comments
MODS = {m: f for f, x in TEXT.items() for m in re.findall(r"\bmodule\s+(\w+)", x)}
def below(top, boxes):
    seen, todo = [], [top]
    while todo:
        m = todo.pop()
        if m in MODS and MODS[m] not in seen:
            seen.append(MODS[m]); todo += [] if m in boxes else [w for w in set(re.findall(r"\b[a-z]\w+\b", TEXT[MODS[m]])) if w in MODS]
    return sorted(seen)
BOX = "\n);\n"
def read(tree, unit):
    w = H / "work" / tree; w.mkdir(parents=True, exist_ok=True); boxes = UNITS[unit]; names = []
    for f in P + below(unit, boxes):
        n = f.split("/")[1]; p = H / "rtl" / f"{f}.sv"; p = p if tree == "new" and p.exists() else SRC[f]; t = p.read_text()
        q = w / f"{n}{'.box' if n in boxes else ''}.sv"; q.write_text(t[:t.index(BOX) + 4] + "endmodule\n`default_nettype wire\n" if n in boxes else t); names.append(f"/w/{q.name}")
    (w / "ram_1r1w.box.sv").write_text((lambda t: t[:t.index(BOX) + 4] + "endmodule\n`default_nettype wire\n")((R / "tb/hbf_top/ram_1r1w.sv").read_text())); names.append("/w/ram_1r1w.box.sv")
    (w / f"{unit}.ys").write_text(f"read_slang -D SYNTHESIS --keep-hierarchy --compat=vcs --ignore-assertions --empty-blackboxes --top {unit} {' '.join(names)}\n"
        f"hierarchy -check -top {unit}\nproc; opt_expr; opt_clean\nsetattr -unset src *; setattr -mod -unset src *; setattr -unset full_case *; rename -enumerate -pattern n%_\nstat\nwrite_verilog -noattr /w/{unit}.v\n")
    r = subprocess.run(["docker", "run", "--rm", "--name", f"merge_prove_{os.getpid()}", "--memory", "1200m", "--cpu-shares", "512", "-v", f"{w}:/w", "openroad/orfs:latest", YOSYS, "-m", "slang", "-s", f"/w/{unit}.ys"], capture_output=True, text=True)
    (w / f"{unit}.log").write_text(r.stdout + r.stderr)
    if r.returncode: sys.exit(f"{tree} {unit}: yosys {r.returncode}\n" + (r.stdout + r.stderr)[-1500:])
    return w / f"{unit}.v"
out = H / "proof.json"; res = json.loads(out.read_text()) if out.exists() else {}
res["files"] = {f: {"old": md5(a), "new": md5(b), "text for the synthesis": "equal" if layouts.text(a) == layouts.text(b) else "differs"}
                for f in changed for a, b in [((R / "rtl/hbf" / f).read_bytes(), (H / "rtl/hbf" / f).read_bytes())]}
def main():
    for u in sys.argv[1:] or UNITS:
        a, b = same.statements(read("old", u)), same.statements(read("new", u)); rows = {}
        for m in sorted(set(a) | set(b)):
            x, y = (same.canon(t[m]) if m in t else ([], 0, 0, 0) for t in (a, b)); rows[m] = {"statements": len(x[0]), "same": x[0] == y[0], "in a circle": x[2], "without a definition": x[3]}
            print(u, m, rows[m], flush=True)
        res.setdefault("units", {})[u] = {"date": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "same": all(r["same"] for r in rows.values()), "modules": rows}
        out.write_text(json.dumps(res, indent=1) + "\n")
threading.stack_size(512 << 20); t = threading.Thread(target=main); t.start(); t.join()

"""Does any register, memory or output read the payload while its valid is 0? The valid is tied to 0 in the netlist, constants are carried through, and the readers of the payload that are left are counted.
As a control the same with the valid left free.

  python reviews/later_findings/scripts/pay.py [route] [link]          needs yowasp-yosys"""
import json, os, subprocess, sys
from pathlib import Path
R = Path(__file__).resolve().parents[3]; W = Path(os.environ.get("BUILD_ROOT", R / "build")).resolve() / "later_findings/pay"; W.mkdir(parents=True, exist_ok=True); os.chdir(W)
Y = "yowasp-yosys"
def ys(name, text):
    open(f"{name}.ys", "w").write(text)
    p = subprocess.run([Y, "-q", f"{name}.ys"], capture_output=True, text=True)
    if p.returncode: print(p.stdout[-1500:], p.stderr[-2500:]); sys.exit(1)
def judge(top, files, valids, pay_ports):
    for f in files.split(): (W / f).write_text(next(p for p in (R / "rtl/hbf" / f, R / "rtl/link" / f, R / "rtl" / f) if p.exists()).read_text())      # yosys sees this folder only
    ys(f"{top}_a", f"read_slang --threads 1 --allow-use-before-declare --top {top} {files}\nproc\nflatten\nopt_clean\nwrite_json {top}_a.json\n")
    for tie in (False, True):
        d = json.load(open(f"{top}_a.json")); m = d["modules"][top]
        if tie:
            zero = {b for v in valids for b in m["ports"][v]["bits"]}
            for c in m["cells"].values():
                for p in c["connections"]: c["connections"][p] = ["0" if b in zero else b for b in c["connections"][p]]
            for q in (*[x for n, x in m["ports"].items() if n not in valids], *[x for n, x in m["netnames"].items() if n not in valids]): q["bits"] = ["0" if b in zero else b for b in q["bits"]]
        json.dump(d, open("t.json", "w"))
        ys("t", "read_json t.json\nopt -full\nopt_dff\nopt_mem\nopt_mem_feedback\nopt -full\nopt_dff\nopt -full\nopt_clean -purge\nwrite_json u.json\n")
        m = json.load(open("u.json"))["modules"][top]
        pay = {b: n for n in pay_ports for b in m["ports"][n]["bits"]}
        kinds, bits = {}, set()
        for n, c in m["cells"].items():
            hit = [b for port, bb in c["connections"].items() if c["port_directions"].get(port) == "input" for b in bb if b in pay]
            if hit: kinds[c["type"]] = kinds.get(c["type"], 0) + 1; bits |= set(hit)
        out = [n for n, q in m["ports"].items() if q["direction"] == "output" for b in q["bits"] if b in pay]
        ff = sum(len(c["connections"]["Q"]) for c in m["cells"].values() if "dff" in c["type"])
        print(f"{top}, {', '.join(valids)} {'tied to 0' if tie else 'left free'}: of {len(pay)} payload bits {len(bits)} are read by {sum(kinds.values())} cells {kinds}, {len(out)} lead to an output; {ff} flip-flops", flush=True)
if __name__ == "__main__":
    if "route" in sys.argv or len(sys.argv) == 1:
        judge("hbf_route", "hbf_pkg.sv hbf_tap.sv hbf_fifo.sv hbf_adm_rt.sv hbf_route_ord.sv hbf_route_join.sv hbf_route.sv", ["ar_valid", "aw_valid", "w_valid"],
              ["ar_id", "ar_addr", "ar_len", "ar_user", "aw_id", "aw_addr", "aw_len", "aw_user", "w_data", "w_last"])
    if "link" in sys.argv or len(sys.argv) == 1:
        judge("hbf_link_rx", "ram_1r1w.sv hbf_link_fifo.sv hbf_link_slice.sv hbf_link_rxq.sv hbf_link_rxw.sv hbf_link_rx.sv", ["pl_valid"], ["pl_data"])

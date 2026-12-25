#!/usr/bin/env python3
"""npu_spine after its layout: when does the clock arrive at each output, with extracted wires, in three corners?
  python3 spine_model.py <run folder> [fix] [lib]
fix: corrects flow/npu_spine_places.txt (third column, ps to the tick behind the pin; just written by joints.py places) by what the wires added, for
one more run of the layout.
lib: writes views/npu_spine_<corner>.lib and the model for the synthesis of npu_strip: arcs from clk through the macro. The model that OpenROAD writes
has none, a clock that only passes through ends at the pin for it."""
import re, subprocess, sys
from pathlib import Path
N = Path(__file__).resolve().parent; L = N.parent; F = L / "flow"; run = Path(sys.argv[1]).resolve(); base = "results/asap7/npu_spine/base"
TCL = """set l /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM/asap7sc7p5t; set c $::env(CORNER)
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${c}_nldm_211120.lib.gz] ${l}_INVBUF_RVT_${c}_nldm_220122.lib.gz ${l}_SEQ_RVT_${c}_nldm_220123.lib] { read_liberty $f }
read_db /work/BASE/6_final.odb; create_clock -name clk -period 1000 [get_ports clk]; set_propagated_clock [get_clocks clk]; set_input_transition 40 [all_inputs]
create_clock -name io -period 1000; set_output_delay 0 -clock io [all_outputs]; set_input_delay 0 -clock io [get_ports rst_n]; set_load 65 [get_ports ck_t*]; set_load 12 [get_ports {ck_s* ck_a ck_b ck_m ck_h ck_f rn_*}]
read_spef /work/BASE/6_final.spef
foreach p [concat [get_ports ck_*] [get_ports rn_*]] { foreach e {rise fall} {
  set q [find_timing_paths -path_delay max -${e}_to $p -unconstrained]; set a -; foreach x $q { set a [get_property [lindex [get_property $x points] end] arrival]; break }
  puts "SPINE [get_property $p full_name] $e $a [get_property $p slew_max_$e]" } }
report_check_types -max_slew -max_capacitance -violators -digits 1
"""


def measure():
    out = {}
    for c in ("TT", "SS", "FF"):
        (N / "try/spine_model.tcl").write_text(TCL.replace("BASE", base))
        t = subprocess.run(["docker", "run", "--rm", "--name", "npu_spine_model", "--cpus", "1", "--memory", "1300m", "-e", f"CORNER={c}", "-v", f"{run}:/work:ro", "-v", f"{N}/try:/t:ro", "openroad/orfs:latest", "bash", "-lc",
                            "cd /OpenROAD-flow-scripts/flow && source ../env.sh >/dev/null 2>&1; openroad -exit -no_splash /t/spine_model.tcl"], capture_output=True, text=True).stdout
        for p, e, a, s in re.findall(r"^SPINE (\S+) (rise|fall) (\S+) (\S+)", t, re.M): out[p, e, c] = (float(a) if a != "-" else None, float(s))
        bad = [l for l in t.splitlines() if "VIOLATED" in l]; print(c, len([1 for k in out if k[2] == c]), "arrivals;", len(bad), "slews or loads over the limit", *bad[:4])
        if not out: sys.exit(t[-1500:])
    return out


import pickle; keep = N / "try/spine_model.pkl"
if "again" in sys.argv: m = pickle.loads(keep.read_bytes())
else: m = measure(); keep.write_bytes(pickle.dumps(m))
lines = (F / "npu_spine_places.txt").read_text().splitlines(); thirds = lambda ls: {q.split()[0]: float(q.split()[2]) for q in ls if q.startswith("ck_")}
depth = thirds(lines); own = run / "src/flow/npu_spine_places.txt"; planned = thirds(own.read_text().splitlines()) if own.exists() else depth      # what the layout was made for
late = {p: m[p, "rise", "TT"][0] + d for p, d in planned.items()}; mean = sum(late.values()) / len(late)
print("port      rise TT     SS     FF   fall TT  edge TT  tick behind it, TT, against the mean of", round(mean))
for p in depth: print(f"{p:8} {m[p, 'rise', 'TT'][0]:8.1f} {m[p, 'rise', 'SS'][0]:6.1f} {m[p, 'rise', 'FF'][0]:6.1f} {m[p, 'fall', 'TT'][0]:9.1f} {m[p, 'rise', 'TT'][1]:8.1f} {late[p] - mean:+8.1f}")
rn = [p for p, e, c in m if p.startswith("rn_") and e == "rise" and c == "SS"]; print("reset, latest release:", {c: round(max(m[p, 'rise', c][0] for p in rn)) for c in ("TT", "SS", "FF")})
if "fix" in sys.argv:
    new = [f"{q.split()[0]} {q.split()[1]} {depth[q.split()[0]] + late[q.split()[0]] - mean:.1f}" if q.startswith("ck_") else q for q in lines]
    (F / "npu_spine_places.txt").write_text("\n".join(new) + "\n"); print("npu_spine_places.txt corrected")
if "lib" in sys.argv:
    sys.path.insert(0, str(N)); import outline
    outline.spine_views(run, m)

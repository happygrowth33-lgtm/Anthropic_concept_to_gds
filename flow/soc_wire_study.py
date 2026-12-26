"""How fast a long wire with repeaters is: chains of 960 um for every cell and distance, on every layer, estimated wires of the kit, one run per corner.
   python flow/soc_wire_study.py <output folder> [corners, e.g. TT,SS] [layers, e.g. M6,M5] [distances in um, e.g. 40,100,150]
Writes <folder>/wire_<corner>.log with lines "WIRE <layer> <corner> <cell> <distance> um <cells> cells <ps per mm> slew <ps at the last cell>"."""
import os, subprocess, sys
out = os.path.abspath(sys.argv[1]); os.makedirs(out, exist_ok=True)
arg = lambda i, d: (sys.argv[i] if len(sys.argv) > i else d).split(",")
corners, layers, steps = arg(2, "TT,SS"), arg(3, "M6,M5,M8,M9"), [int(x) for x in arg(4, "100,150,200,300,400,480")]
cells = ["BUFx8", "BUFx12f", "BUFx16f", "BUFx24"]
v, place, kinds, k = [], [], [], 0
for c in cells:
    for s in steps:
        n = 960 // s
        for i in range(n):
            a = f"a[{k}]" if i == 0 else f"n_{k}_{i - 1}"; y = f"y[{k}]" if i == n - 1 else f"n_{k}_{i}"
            if i < n - 1: v.append(f"wire n_{k}_{i};")
            v.append(f"{c}_ASAP7_75t_R c_{k}_{i} (.A({a}), .Y({y}));"); place.append(f"c_{k}_{i} {s * i + s // 2} {k}")
        kinds.append(f"{{{k} {c} {s} {n}}}"); k += 1
open(f"{out}/chains.v", "w").write("\n".join([f"module chains (input [{k - 1}:0] a, output [{k - 1}:0] y);"] + v + ["endmodule\n"]))
open(f"{out}/study.tcl", "w").write("""
set plat /OpenROAD-flow-scripts/flow/platforms/asap7; set l $plat/lib/NLDM/asap7sc7p5t; set c $::env(CORNER)
foreach f [list {*}[glob ${l}_{AO,OA,SIMPLE}_RVT_${c}_nldm_211120.lib.gz] ${l}_INVBUF_RVT_${c}_nldm_220122.lib.gz ${l}_SEQ_RVT_${c}_nldm_220123.lib] { read_liberty $f }
read_lef $plat/lef/asap7_tech_1x_201209.lef; read_lef $plat/lef/asap7sc7p5t_28_R_1x_220121a.lef
read_verilog /out/chains.v; link_design chains
initialize_floorplan -die_area "0 0 1000 40" -core_area "1 1 999 39" -site asap7sc7p5t
source $plat/openRoad/make_tracks.tcl
set kinds {@kinds@}
set b [ord::get_db_block]; set rows [$b getRows]; set tech [ord::get_db_tech]
proc y_of {k} { return [[lindex $::rows [expr {$k * 2 + 2}]] getBBox] }
foreach {n px k} {@place@} { set i [$b findInst $n]; $i setLocation [expr {[[y_of $k] xMin] + 54 * int($px * 1000 / 54)}] [[y_of $k] yMin]; $i setOrient [[lindex $rows [expr {$k * 2 + 2}]] getOrient]; $i setPlacementStatus PLACED }
foreach x $kinds { set k [lindex $x 0]; foreach {n px} [list "a\\[$k\\]" 0 "y\\[$k\\]" 960] {
  set pin [odb::dbBPin_create [$b findBTerm $n]]; set y [[y_of $k] yMin]
  odb::dbBox_create $pin [$tech findLayer M6] [expr {$px * 1000}] $y [expr {$px * 1000 + 64}] [expr {$y + 64}]; $pin setPlacementStatus FIRM } }
source $plat/setRC.tcl
create_clock -name v -period 100000; set_input_delay 0 -clock v [all_inputs]; set_output_delay 0 -clock v [all_outputs]; set_input_transition 40 [all_inputs]
foreach lay {@layers@} { set_wire_rc -signal -layer $lay; estimate_parasitics -placement
  foreach x $kinds { lassign $x k cell s n
    set pe [lindex [find_timing_paths -from [get_ports "a\\[$k\\]"] -to [get_ports "y\\[$k\\]"]] 0]
    puts "WIRE $lay $c $cell $s um $n cells [format %.0f [expr {(100000 - [get_property $pe slack]) / 0.96}]] ps/mm slew [format %.0f [get_property [get_pins "c_${k}_[expr {$n - 1}]/A"] slew_max]]" } }
""".replace("@kinds@", " ".join(kinds)).replace("@place@", " ".join(place)).replace("@layers@", " ".join(layers)))
for c in corners:
    with open(f"{out}/wire_{c}.log", "w") as f:
        r = subprocess.run(["docker", "run", "--rm", "--cpus", "1", "-e", f"CORNER={c}", "-v", f"{out}:/out", os.environ.get("ORFS_IMAGE", "openroad/orfs:latest"),
                            "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad", "-exit", "-no_init", "-no_splash", "/out/study.tcl"], stdout=f, stderr=subprocess.STDOUT)
    lines = [x for x in open(f"{out}/wire_{c}.log") if x.startswith("WIRE")]
    best = {}
    for x in lines:
        w = x.split(); d = float(w[8])
        if float(w[11]) <= 200 and (w[1] not in best or d < best[w[1]][0]): best[w[1]] = (d, x.strip())
    for x in best.values(): print("fastest with an edge of at most 200 ps:", x[1])
    if r.returncode or len(lines) != len(layers) * len(kinds): sys.exit(f"corner {c}: {len(lines)} of {len(layers) * len(kinds)} results, see {out}/wire_{c}.log")

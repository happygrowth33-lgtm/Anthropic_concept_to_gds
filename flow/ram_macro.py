"""Outlines of memories with one read and one write port for the 7 nm kit (LEF, Liberty, black box).

The kit has placeholders for memories with one port only (fakeram_*: 0.0423 um2 per bit for 2,048 x 128,
clock to output 218 ps). A memory with two ports has eight transistors per cell instead of six and a
second set of decoders and amplifiers. Assumption used here: 1.5 times the area and 1.15 times the
delay of the placeholder with one port. There is no cell layout behind these outlines.

  python flow/ram_macro.py <folder> 11x514 9x32m ...
The arguments are the memories of the design as address bits x data bits; m: with a write enable per bit
(hbf_ram_bw). Wide ones are made of columns of at most 132 bits. Written for every size: <name>.lef and
<name>_{TT,SS,FF}.lib; for all of them rams.sv: the black boxes, and ram_1r1w and hbf_ram_bw made of them.
Pins: writing on the left edge, reading on the right edge, clock on the left. Metal 5 and up is free above."""
import math, sys
from pathlib import Path

TWO_PORTS, SLOWER = 1.5, 1.15                   # assumptions, see above
REST = 0.03                                     # assumption: what the clock costs a memory that neither reads nor writes, as a part of one access
CELL = {"TT": 1.0, "SS": 1.52, "FF": 0.72}      # delay against typical: the ratios of our FP4 row between the same corners
VOLT = {"TT": (0.7, 25), "SS": (0.63, 100), "FF": (0.77, 0)}
GRID = 0.048                                    # pitch of metal 4


def size(words, bits, mask=0):
    """Width and height in um. The kit's own macros keep to 0.0423 um2 per bit from 32 kbit up and need a little more below."""
    area = words * bits * (0.0423 if words * bits >= 32768 else 0.0423 + 0.007 * (1 - words * bits / 32768)) * TWO_PORTS
    pins = max(bits * (1 + mask) + math.ceil(math.log2(words)) + 3, 24)
    h = max(math.sqrt(area * 1.6), pins * 4 * GRID)     # a pin every fourth track at least
    h = math.ceil(h / 1.728) * 1.728                    # fins, metal 4 and metal 6 repeat together after 1.728
    w = math.ceil(area / h / 0.432) * 0.432
    return round(w, 3), round(h, 3)


def pins(words, bits, mask):
    aw = math.ceil(math.log2(words))
    left = ["clk", "we"] + [f"waddr[{i}]" for i in range(aw)] + [f"wdata[{i}]" for i in range(bits)]
    if mask: left += [f"wmask[{i}]" for i in range(bits)]
    right = ["re"] + [f"raddr[{i}]" for i in range(aw)] + [f"rdata[{i}]" for i in range(bits)]
    return left, right


def lef(name, words, bits, mask):
    w, h = size(words, bits, mask)
    out = [f"VERSION 5.7 ;\nBUSBITCHARS \"[]\" ;\nMACRO {name}\n  FOREIGN {name} 0 0 ;\n  SYMMETRY X Y ;\n  SIZE {w:.3f} BY {h:.3f} ;\n  CLASS BLOCK ;"]
    for x, names in zip((0.0, w - 0.024), pins(words, bits, mask)):
        step = max(4, int((h - 1.0) / GRID / len(names)))
        for i, p in enumerate(names):
            y = 0.012 + GRID * (8 + i * step)
            use = "CLOCK" if p == "clk" else "SIGNAL"
            d = "OUTPUT" if p.startswith("rdata") else "INPUT"
            out.append(f"  PIN {p}\n    DIRECTION {d} ;\n    USE {use} ;\n    SHAPE ABUTMENT ;\n    PORT\n      LAYER M4 ;\n"
                       f"      RECT {x:.3f} {y - 0.012:.3f} {x + 0.024:.3f} {y + 0.012:.3f} ;\n    END\n  END {p}")
    for net, start in (("VSS", 0.0), ("VDD", 0.384)):
        out.append(f"  PIN {net}\n    DIRECTION INOUT ;\n    USE {'POWER' if net == 'VDD' else 'GROUND'} ;\n    PORT\n      LAYER M4 ;")
        y = start
        while y + 0.096 <= h: out.append(f"      RECT 0.048 {y:.3f} {w - 0.048:.3f} {y + 0.096:.3f} ;"); y += 0.768
        out.append(f"    END\n  END {net}")
    out.append("  OBS")
    for m in ("M1", "M2", "M3", "M4"): out.append(f"    LAYER {m} ;\n    RECT 0 0 {w:.3f} {h:.3f} ;")
    out.append(f"  END\nEND {name}\n\nEND LIBRARY\n")
    return "\n".join(out)


def lib(name, words, bits, mask, corner):
    w, h = size(words, bits, mask); aw = math.ceil(math.log2(words)); v, t = VOLT[corner]
    tco, su, ho = 0.218 * SLOWER * CELL[corner], 0.050 * CELL[corner], 0.050 * min(1, CELL[corner])
    e = 1.345 * bits / 128 * SLOWER                     # energy of one access as in the kit's file, scaled with the bits; reading and writing count one each
    cons = lambda kind, val: (f"timing() {{ related_pin : clk; timing_type : {kind}; rise_constraint(scalar) {{ values(\"{val:.3f}\"); }} "
                              f"fall_constraint(scalar) {{ values(\"{val:.3f}\"); }} }}")
    both = cons("setup_rising", su) + "\n      " + cons("hold_rising", ho)
    bus = lambda n, k: f"    bus({n}) {{ bus_type : {k}; direction : input; capacitance : 0.005;\n      {both} }}\n"
    pin = lambda n: f"    pin({n}) {{ direction : input; capacitance : 0.005;\n      {both} }}\n"
    ty = lambda k, n: f"  type({k}) {{ base_type : array; data_type : bit; bit_width : {n}; bit_from : {n - 1}; bit_to : 0; downto : true; }}\n"
    return (f"library({name}_{corner}) {{\n  technology (cmos);\n  delay_model : table_lookup;\n  time_unit : \"1ns\"; voltage_unit : \"1V\"; current_unit : \"1uA\";\n"
            f"  leakage_power_unit : \"1uW\"; pulling_resistance_unit : \"1kohm\"; capacitive_load_unit (1,pf);\n  nom_process : 1; nom_temperature : {t}; nom_voltage : {v};\n"
            f"  default_max_transition : 0.227;\n  operating_conditions(oc) {{ process : 1; temperature : {t}; voltage : {v}; }}\n  default_operating_conditions : oc;\n"
            "  slew_lower_threshold_pct_fall : 20; slew_upper_threshold_pct_fall : 80; slew_lower_threshold_pct_rise : 20; slew_upper_threshold_pct_rise : 80;\n"
            "  input_threshold_pct_fall : 50; input_threshold_pct_rise : 50; output_threshold_pct_fall : 50; output_threshold_pct_rise : 50;\n"
            f"  lu_table_template(sl) {{ variable_1 : total_output_net_capacitance; index_1(\"0.005, 0.500\"); }}\n" + ty("DATA", bits) + ty("ADDR", aw) +
            f"  cell({name}) {{\n    area : {w * h:.3f}; interface_timing : true; cell_leakage_power : {128.9 * words * bits / 262144 * TWO_PORTS:.3f};\n"
            f"    memory() {{ type : ram; address_width : {aw}; word_width : {bits}; }}\n"
            f"    pin(clk) {{ direction : input; capacitance : 0.025; clock : true; min_period : {0.157 * 2 * CELL[corner]:.3f};\n"
            + "".join(f"      internal_power() {{ when : \"{w}\"; rise_power(scalar) {{ values(\"{e * n:.4f}\"); }} fall_power(scalar) {{ values(\"{e * n:.4f}\"); }} }}\n"
                      for w, n in (("re & we", 2), ("re & !we", 1), ("!re & we", 1), ("!re & !we", REST))) + "    }\n" +
            pin("we") + pin("re") + bus("waddr", "ADDR") + bus("raddr", "ADDR") + bus("wdata", "DATA") + (bus("wmask", "DATA") if mask else "") +
            f"    bus(rdata) {{ bus_type : DATA; direction : output; max_capacitance : 0.500;\n      memory_read() {{ address : raddr; }}\n"
            f"      timing() {{ related_pin : clk; timing_type : rising_edge; timing_sense : non_unate;\n        cell_rise(scalar) {{ values(\"{tco:.3f}\"); }} cell_fall(scalar) {{ values(\"{tco:.3f}\"); }}\n"
            "        rise_transition(sl) { values(\"0.009, 0.227\"); } fall_transition(sl) { values(\"0.009, 0.227\"); } } }\n  }\n}\n")


def wrapper(kind, jobs):
    """ram_1r1w or hbf_ram_bw made of columns of the macros."""
    mask = kind == "hbf_ram_bw"
    out = [f"module {kind} #(parameter int AW = 1, parameter int DW = 1) (\n    input wire clk, input wire we, input wire [AW-1:0] waddr,"
           + (" input wire [DW-1:0] wmask," if mask else "") + " input wire [DW-1:0] wdata,\n    input wire re, input wire [AW-1:0] raddr, output logic [DW-1:0] rdata);"]
    for k, (aw, dw, n, b, name) in enumerate(jobs):
        full = n * b; pad = f"{{{full - dw}'b0, %s}}" if full > dw else "%s"
        out.append(f"    {'else ' if k else ''}if (AW == {aw} && DW == {dw}) begin : m\n        wire [{full - 1}:0] d = {pad % 'wdata'};\n        wire [{full - 1}:0] q;")
        if mask: out.append(f"        wire [{full - 1}:0] e = {pad % 'wmask'};")
        out.append(f"        for (genvar i = 0; i < {n}; i++) begin : col\n            {name} u_ram (.clk, .we, .waddr, .wdata(d[{b}*i +: {b}])," + (f" .wmask(e[{b}*i +: {b}])," if mask else "")
                   + f" .re, .raddr, .rdata(q[{b}*i +: {b}]));\n        end\n        assign rdata = q[DW-1:0];\n    end")
    out.append("    else $error(\"no macro for this memory\");\nendmodule\n" if jobs else "    $error(\"no macro for this memory\");\nendmodule\n")
    return "\n".join(out)


if __name__ == "__main__":
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); boxes, jobs = {}, {0: [], 1: []}
    for s in sys.argv[2:]:
        mask = s.endswith("m"); aw, dw = map(int, s.rstrip("m").split("x"))
        n = math.ceil(dw / 132); b = math.ceil(dw / n); name = f"ram2p_{1 << aw}x{b}{'m' if mask else ''}"
        jobs[mask].append((aw, dw, n, b, name))
        if name in boxes: continue
        (out / f"{name}.lef").write_text(lef(name, 1 << aw, b, mask))
        for c in CELL: (out / f"{name}_{c}.lib").write_text(lib(name, 1 << aw, b, mask, c))
        boxes[name] = (f"(* blackbox *) module {name} (input wire clk, input wire we, input wire [{aw - 1}:0] waddr, input wire [{b - 1}:0] wdata,"
                       + (f" input wire [{b - 1}:0] wmask," if mask else "") + f"\n    input wire re, input wire [{aw - 1}:0] raddr, output wire [{b - 1}:0] rdata);\nendmodule\n")
        w, h = size(1 << aw, b, mask)
        print(f"{name}: {w} x {h} um, {w * h / (1 << aw) / b:.4f} um2 per bit; {n} for {s}")
    (out / "rams.sv").write_text("// made by flow/ram_macro.py\n" + "".join(boxes.values()) + wrapper("ram_1r1w", jobs[0]) + wrapper("hbf_ram_bw", jobs[1]))

#!/usr/bin/env python3
"""Size of the three lists at the parameters of the board, counted with Yosys (synth_xilinx -family xcup; unplaced, no Vivado).

  YOSYS=<yosys with the slang plugin> KIT_WORK=<folder for logs> python fpga/kv260_glm/tb/patches/counts.py [name ...]

Names: slice read dec ctl mem; all of them when none is given. Takes ten minutes and more, one after the other. The flow is the one of the first study
(three rounds of optimisation instead of an endless loop), so that the numbers can be compared. The serial decoder is counted alone with a lighter mapper,
because the normal one does not come to an end on it, and added four times.
Says also which memories became flip-flops and whether a latch was made. Exit code 1 when a run fails, when there is a latch, when a memory that is not in
LOOSE became flip-flops, or when LUT + LUT RAM, flip-flops or block RAM of a run are more than 5 % away from EXPECT (the counts of the day on which the
patches were made)."""
import json
import os
import random
import re
import subprocess
import sys

from tree import HERE, prep, workdir

# name: list, top, parameters, "flat" or "hier", blocks left out, light mapper
RUNS = {"slice": ("n_slice", "m4_slice", "ROWS=1 TILES=1 BANK_LG=2 SLOT_LG=2 XA_W=9 PART_LG=5 HA_W=13 FIFO_LG=5 TAG_W=8", "hier", "", False),
        "read": ("f_read", "hbf_rd_core", "PL_LG=4 BLK_LG=10 DEC_GAP=96 FPGA=1", "hier", "bch_dec_seq", False),
        "dec": ("f_read", "bch_dec_seq", "TAG_W=7", "flat", "", True),
        "ctl": ("ctl", "ctl_core", "PKT=0 NSTK=1 RAM_LG=15 BANK_LG=2", "flat", "BUFGCE", False),
        "mem": ("ctl", "ctl_mem", "PKT=0 RAM_LG=15", "flat", "", False)}
DEFINES = {"ctl": ["FPGA_CLOCK_GATE"]}
SUMS = {"image N, slice": {"slice": 1}, "image F, read path": {"read": 1, "dec": 4}, "controller": {"ctl": 1, "mem": 1}}
# memories that may stand in flip-flops: none at the moment
LOOSE = set()
EXPECT = {"slice": (47828, 50189, 34), "read": (26331, 15844, 70), "dec": (2559, 962, 0), "ctl": (8347, 3768, 0), "mem": (32, 0, 9)}  # LUT + LUT RAM, FF, BRAM36
LUTS = {"RAM32M16": 8, "RAM32M": 4, "RAM64M8": 8, "RAM64M": 4, "RAM32X1D": 2, "RAM64X1D": 2, "RAM128X1D": 4, "RAM256X1D": 8, "RAM64X8SW": 8,
        "RAM512X1S": 8, "RAM256X1S": 4, "RAM128X1S": 2, "RAM64X1S": 1, "RAM32X1S": 1, "RAM32X16DR8": 8}
ROUND = "opt_expr -full\nopt_merge\nopt_muxtree\nopt_reduce -full\nopt_dff\nopt_clean\n"
LIGHT = """techmap -map +/techmap.v -map +/xilinx/cells_map.v
clean
abc -luts 2:2,3,6:5,10,20,40 -script +strash;dch,-f;if,-K,6;mfs2
clean
techmap -map +/xilinx/ff_map.v
techmap -map +/xilinx/lut_map.v -map +/xilinx/cells_map.v -D LUT_WIDTH=6
clean
"""


def script(at, name):
    lst, top, params, mode, boxes, light = RUNS[name]
    lines = (at / "files.f").read_text().split()
    flat = "-flatten" if mode == "flat" else ""
    args = [f"--top {top}", "-D SYNTHESIS", *[f"-D {d}" for d in DEFINES.get(name, [])], *[f"-I {ln[1:]}" for ln in lines if ln.startswith("+")],
            "--allow-use-before-declare --unroll-limit 100000 --ignore-assertions", "" if flat else "--keep-hierarchy",
            *[f"-G {p}" for p in params.split()], *[f"--blackboxed-module {b}" for b in boxes.split()], *[ln for ln in lines if not ln.startswith("+")]]
    synth = f"synth_xilinx -family xcup -noiopad -noclkbuf {flat}"
    return (f"read_slang {' '.join(args)}\nhierarchy -check\n{synth} -run begin:map_ffram\nmemory_map\n{3 * ROUND}xilinx_srl -variable -minlen 3\n"
            f"techmap -map +/techmap.v -D LUT_SIZE=6 -map +/xilinx/arith_map.v\nopt -fast\n"
            f"{LIGHT if light else synth + ' -run map_cells:'}\ntee -o {name}.json stat -json -tech xilinx\n")


def count(work, name):
    at = work / name
    prep.prepare(at, [RUNS[name][0]])
    if "BUFGCE" in RUNS[name][4]:                           # Yosys knows it, its front end wants to see the ports
        (at / "bufgce.sv").write_bytes((HERE / "bufgce.sv").read_bytes())
        (at / "files.f").write_text((at / "files.f").read_text() + "bufgce.sv\n")
    rng = random.Random(1)
    (at / "rom.hex").write_text("".join(f"{rng.getrandbits(32):08x}\n" for _ in range(1024)))       # a ROM of zeros would vanish
    (at / "run.ys").write_text(script(at, name))
    log = work / f"{name}.log"
    rc = subprocess.run(["nice", "-n", "10", os.environ.get("YOSYS", "yosys"), "-m", "slang", "-q", "-l", log, "run.ys"], cwd=at,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    if rc:
        return None, [f"{name}: Yosys ended with {rc}, see {log}"]
    st = json.loads((at / f"{name}.json").read_text())
    c = {k: v if isinstance(v, int) else v["count"] for k, v in st.get("design", next(iter(st["modules"].values())))["num_cells_by_type"].items()}
    add = lambda pat: sum(v for k, v in c.items() if re.fullmatch(pat, k))
    got = {"LUT": add(r"LUT\d"), "LUT RAM": sum(v * LUTS.get(k, 0) for k, v in c.items()) + add("SRL.*"), "FF": add(r"FD[CPRS]E(_1)?|\$_S?DFF.*"),
           "BRAM36": add("RAMB36.*") + add("RAMB18.*") / 2, "DSP": add("DSP.*"), "inverters": add("INV"), "latches": add("LD[CP]E.*")}
    bad = []
    # memories of our files; the ones with $auto in the name are small tables that Yosys itself made out of logic
    loose = [m.split("$")[-1] for m in re.findall(r"using FF mapping for memory (\S+)", log.read_text()) if "$auto" not in m]
    kinds = sorted({re.sub(r"\[\d+\]", "[*]", m) for m in loose})
    if loose:
        print(f"{name}: {len(loose)} memories in flip-flops: {' '.join(kinds)}")
    bad += [f"{name}: {k} became flip-flops" for k in kinds if k not in LOOSE]
    if got["latches"]:
        bad.append(f"{name}: {got['latches']} latches")
    return got, bad


def main():
    names = sys.argv[1:] or list(RUNS)
    work, got, bad = workdir("counts"), {}, []
    for n in names:
        got[n], b = count(work, n)
        bad += b
        print(f"{n}: {got[n]}", flush=True)
        if got[n] and n in EXPECT:
            now = (got[n]["LUT"] + got[n]["LUT RAM"], got[n]["FF"], got[n]["BRAM36"])
            bad += [f"{n}: {w} {a:,.0f}, expected {b:,.0f}" for w, a, b in zip(("LUT + LUT RAM", "flip-flops", "BRAM36"), now, EXPECT[n]) if abs(a - b) > 0.05 * b]
    for s, parts in SUMS.items():
        if all(got.get(p) for p in parts):
            print(f"{s}: " + ", ".join(f"{k} {sum(n * got[p][k] for p, n in parts.items()):,.0f}" for k in ("LUT", "LUT RAM", "FF", "BRAM36", "DSP")))
    for b in bad:
        print("WRONG", b)
    print(f"logs: {work}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

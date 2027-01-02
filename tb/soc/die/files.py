#!/usr/bin/env python3
"""The files of the small compute die, block by block, in the order in which they have to be read.
  python tb/soc/die/files.py                           the files, one per line
  python tb/soc/die/files.py vec=stand tile=stand      these blocks as stand-ins
  python tb/soc/die/files.py eng=stack                 the engine with copies and writes (eng_stack) instead of expert_engine
  python tb/soc/die/files.py lint [mesh=.. ..]         Verilator with the switches of tb/run.py, no warning allowed
  python tb/soc/die/files.py md5                       what a run was made of
  python tb/soc/die/files.py synth                     FILES="..." INCLUDES="..." from the root of the repository, for flow/run_orfs.sh and yosys-slang
A block comes from this repository, or from another folder with the same tree: <block>=<folder>, in the environment DIE_FROM or as an argument, e.g.
DIE_FROM="mem=/x/mem vec=/x/vec"; what that folder does not have is taken from here. `stand` takes the module of the same name in tb/soc/die/stand.
So a newer version of a block is one word."""
import hashlib
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
STAND = ROOT / "tb/soc/die/stand"
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]                    # as in tb/run.py
# The open cores are taken as they are (third_party/lint.vlt); both bring macros of the same names
OPEN = ["-Wno-REDEFMACRO", str(ROOT / "third_party/lint.vlt")]


def f_list(name, root):
    """a list as in ctl.f: files, + for a folder of includes"""
    out, inc = [], []
    for l in (root / name).read_text().split("\n"):
        l = l.split("#")[0].strip()
        if l: (inc if l[0] == "+" else out).append(l.lstrip("+"))
    return out, inc


# block: (its files, its stand-in)
BLOCKS = {
    "common": (["rtl/ram_1r1w.sv", "rtl/soc/soc_rec_pkg.sv", "rtl/soc/soc_sync.sv", "rtl/soc/soc_small_pkg.sv"], None),
    "mesh": ([f"rtl/soc/{f}.sv" for f in ("mesh_pkg", "link_hello", "link_word", "ss_port", "gray_port", "own_port", "mesh_router", "mesh_node")], None),
    "ctl": ("rtl/soc/ctl.f", None),
    "hbm": ([f"rtl/hbm/{f}.sv" for f in ("hbm_pkg", "hbm_ret", "hbm_front", "hbm_rows", "hbm_cols", "hbm_ctrl", "hbm_ctrl_ram")], None),
    "mem": ([f"rtl/soc/{f}.sv" for f in ("mem_pkg", "mem_conv", "mem_node", "mem_end", "mem_link", "mem_port")], None),
    "ring": (["rtl/engine/eng_fifo.sv", "rtl/npu_ramfifo.sv", "rtl/soc/beat_pack.sv", "rtl/soc/chan_fence.sv", "rtl/soc/ring_link.sv"], None),
    "tile": (["attn", "rtl/soc/tile_pkg.sv", "rtl/soc/tile_out.sv", "rtl/soc/tile_ctl.sv", "rtl/soc/tile_att.sv"], "tile_att"),
    "vec": ("rtl/soc/vec.f", "vec_tile"),
    "eng": (["engine"] + [f"rtl/soc/{f}.sv" for f in ("eng_adapter_pkg", "eng_adapter_cho", "eng_adapter_rec", "eng_adapter_sum", "eng_adapter", "chan_mem", "soc_eng")], "soc_eng"),
    "stack": (["engine", "rtl/link/npu_host_wr.sv"] + [f"rtl/soc/{f}.sv" for f in ("eng_adapter_pkg", "eng_adapter_cho", "eng_adapter_rec", "eng_adapter_sum", "eng_adapter", "chan_mem", "chan_dma_rd", "chan_dma_wr", "chan_dma_ctx",
              "chan_dma", "chan_port", "chan_end", "eng_stack", "soc_eng_stack")], None),       # in the place of eng: eng=stack
    "store": (["rtl/soc/chan_store.sv"], "chan_store"),
    "top": ([f"rtl/soc/{f}.sv" for f in ("soc_half", "node_regs", "soc_small")], None),
}


def expand(name, root):
    """short names for the blocks of the first rounds"""
    if name == "engine":                                                # as tb/engine/run.py takes them
        pk = ["rtl/engine/eng_pkg.sv"]
        fs = pk + sorted(str(p.relative_to(root)) for d in ("rtl/engine", "rtl/npu", "rtl/vec") for p in (root / d).glob("*.sv")) + sorted(str(p.relative_to(root)) for p in (root / "rtl").glob("*.sv"))
        return fs
    if name == "attn": return ["rtl/attn/attn_pkg.sv"] + sorted(str(p.relative_to(root)) for p in (root / "rtl/attn").glob("*.sv"))
    return [name]


def sources(where=None):
    """(files, include folders) with absolute paths, every file once"""
    where = where or {}
    out, inc, seen = [], [], set()
    for b, (fs, stand) in BLOCKS.items():
        w = where.get(b, "")
        if b == "stack": continue
        if b == "store" and where.get("eng") == "stand": continue       # lies inside the engine node
        if b == "eng" and w == "stack": (fs, stand), w = BLOCKS["stack"], where.get("stack", "")
        if w == "stand":
            assert stand, f"{b} has no stand-in"
            out.append(STAND / f"{stand}.sv")
            continue
        root = Path(w) if w else ROOT
        if isinstance(fs, str):
            fs, ii = f_list(fs, root if (root / fs).exists() else ROOT)
            inc += [ROOT / i for i in ii if ROOT / i not in inc]
        for f in [g for n in fs for g in expand(n, root)]:
            if f not in seen:
                seen.add(f)
                out.append(root / f if (root / f).exists() else ROOT / f)
    return out, inc


def choice(args=()):
    """blocks from elsewhere: environment first, then the arguments"""
    return dict(a.split("=", 1) for a in os.environ.get("DIE_FROM", "").split() + [a for a in args if a.split("=")[0] in BLOCKS and "=" in a])


def md5(files):
    return "".join(f"{hashlib.md5(f.read_bytes()).hexdigest()}  {f.relative_to(ROOT) if f.is_relative_to(ROOT) else f}\n" for f in files)


if __name__ == "__main__":
    files, inc = sources(choice(sys.argv[1:]))
    lost = [f for f in files if not f.exists()]
    if "lint" in sys.argv:
        if lost: sys.exit("missing: " + " ".join(map(str, lost)))
        if any(f.is_relative_to(STAND) for f in files): files.insert(1, STAND.parent / "die_pkg.sv")               # the node inside the shells
        r = subprocess.run(["verilator", "--lint-only", "--timing", "--assert", *WARN, "--timescale", "1ps/1ps", "--top-module", "soc_small", *(f"-I{i}" for i in inc), *OPEN, *map(str, files)],
                           capture_output=True, text=True)
        print(r.stdout + r.stderr, end="")
        n = (r.stdout + r.stderr).count("%Warning") + (r.stdout + r.stderr).count("%Error")
        print(f"lint soc_small: {len(files)} files, {n} messages, end {r.returncode}")
        sys.exit(r.returncode or n != 0)
    if "md5" in sys.argv: print(md5(files), end="")
    elif "synth" in sys.argv: print(*(f'{n}="{" ".join(str(f.relative_to(ROOT)) if f.is_relative_to(ROOT) else str(f) for f in g)}"' for n, g in (("FILES", files), ("INCLUDES", inc))), sep="\n")
    else: print("\n".join(map(str, files)))

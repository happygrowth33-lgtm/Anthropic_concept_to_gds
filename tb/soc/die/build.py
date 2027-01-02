#!/usr/bin/env python3
"""Build of the bench of the small compute die: files.py says which files, this one how.
  python tb/soc/die/build.py FOLDER [tile=stand vec=stand eng=stand ..]      -> FOLDER/die, FOLDER/build.log, FOLDER/sums.txt (md5 of every file in it)
  FLAT=1      one model of everything; without it every large block (HIER) is translated once and used at all its places: a third of the memory,
              and a new version of one block costs only that block (compiler cache)
  JOBS=1 OPT=-O1 DEFINES="FAULTS .."       KEEP=1: do nothing if the sources are those of the program that is there
Inside a block of HIER nothing outside may look (Verilator): ctl_tile, mesh_end and the models of HBM and flash stay flat, because the bench looks into them."""
import hashlib
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
from files import choice, md5, sources  # noqa: E402

MODELS = [ROOT / f"tb/{f}.sv" for f in ("hbm/hbm4_pkg", "hbm/hbm4_cfg_pkg", "hbm/hbm4_pc", "hbm/hbm4_phy", "hbf_ch_model")]
BENCH = [HERE / "die_pkg.sv", HERE / "tb_die.sv"]
CPP = [HERE / "die.cpp"]
HIER = {"mesh": ["mesh_node"], "mem": ["mem_port"], "tile": ["tile_att"], "vec": ["vec_tile"], "eng": ["soc_eng"]}        # block of files.py: modules
ONCE = ["hbm4_pc", "hbm4_phy", "hbf_ch_model", "node_regs", "ring_link"]                                                   # flat, but not copied into their surroundings


def build(out, where):
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    rtl, inc = sources(where)
    src = rtl + MODELS + BENCH
    lost = [str(f) for f in src + CPP if not f.exists()]
    if lost: sys.exit("missing: " + " ".join(lost))
    opt, defs, flat = os.environ.get("OPT", "-O1"), os.environ.get("DEFINES", "").split(), bool(os.environ.get("FLAT"))
    sums = f"{opt} {' '.join(defs)} {'flat' if flat else 'hier'} {where}\n" + md5(src + CPP + [HERE / "nodes.h"])
    if os.environ.get("KEEP") and (out / "die").exists() and (out / "sums.txt").exists() and (out / "sums.txt").read_text() == sums: return out / "die"
    (out / "sums.txt").unlink(missing_ok=True)
    blocks = [] if flat else [m for b, ms in HIER.items() if where.get(b) != "stand" for m in ms]
    (out / "blocks.vlt").write_text("`verilator_config\n" + "".join(f'hier_block -module "{m}"\n' for m in blocks) + "".join(f'no_inline -module "{m}"\n' for m in ONCE + ([m for ms in HIER.values() for m in ms] if flat else [])))
    cmd = ["verilator", "--cc", "--exe", "--build", "-j", os.environ.get("JOBS", "1"), *([] if flat else ["--hierarchical"]), "--no-timing", "--assert", "-O3", "--x-assign", "unique", "--x-initial", "unique",
           "--output-split", "0", "--output-split-cfuncs", "5000", "--timescale", "1ps/1ps", "+define+SOC_CDC_RANDOM", *(f"+define+{d}" for d in defs), "-Wno-fatal", "-Wno-lint", "-Wno-style", "-Wno-REDEFMACRO",
           "--top-module", "tb_die", "--Mdir", str(out / "obj"), "-o", str(out / "die"), *(f"-I{i}" for i in inc), str(ROOT / "third_party/lint.vlt"), str(out / "blocks.vlt"), *map(str, src), *map(str, CPP),
           "-CFLAGS", f"{opt} -std=gnu++20 -DVL_USER_STOP -I{HERE}" + "".join(f" -D{d}" for d in defs), "-MAKEFLAGS", f"OPT_FAST={opt} OPT_SLOW=-O0 OPT_GLOBAL=-O1"]
    env = {**os.environ, "OBJCACHE": "ccache" if shutil.which("ccache") else ""}
    t0 = time.time()
    with open(out / "build.log", "w") as f: r = subprocess.run(cmd, cwd=out, env=env, stdout=f, stderr=subprocess.STDOUT)
    if r.returncode or not (out / "die").exists():
        sys.exit(f"build failed after {time.time() - t0:.0f} s, see {out}/build.log\n" + "\n".join(l[:300] for l in (out / "build.log").read_text().splitlines() if "rror" in l)[:3000])
    (out / "sums.txt").write_text(sums)
    print(f"built {out}/die in {time.time() - t0:.0f} s, blocks {' '.join(blocks) or 'flat'}, {len(src)} files, md5 of the list {hashlib.md5(sums.encode()).hexdigest()}")
    return out / "die"


if __name__ == "__main__":
    build(sys.argv[1], choice(sys.argv[2:]))

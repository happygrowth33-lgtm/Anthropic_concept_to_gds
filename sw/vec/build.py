#!/usr/bin/env python3
"""Builds the programs of the vector tiles with the clang, lld and llvm tools of the machine.

  python sw/vec/build.py [--out folder]   -> vec.elf, vec.bin (first byte = byte 0x400 of the RAM of a cluster), vec.hex (the same, one word of 32 bits per line), sizes.txt, sha256.txt
"""
import argparse
import hashlib
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARCH = ["--target=riscv32-unknown-elf", "-march=rv32imc_zicsr_zifencei_zba_zbb_zbs_zcb_zcmp", "-mabi=ilp32", "-mcmodel=medany", "-msmall-data-limit=0"]
FLAGS = ["-O2", "-std=gnu11", "-ffreestanding", "-fno-builtin", "-nostdlib", "-fno-pic", "-ffunction-sections", "-fdata-sections", "-fno-asynchronous-unwind-tables", "-Wall", "-Wextra", "-Werror"]
SOURCES = ["crt.S", "lib.c", "embed.c", "forward.c", "rope.c", "relay.c", "choose.c", "sample.c"]
FIRST = 0x400                                           # byte of the RAM where the image begins


def run(*cmd): subprocess.run([str(c) for c in cmd], check=True)


def tables():
    """the table of the sigmoid that the hardware uses, too"""
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(HERE.parents[1] / "rtl/vec"))
    import gen_tables as t
    rows = t.sigmoid_table()
    return ("// written by build.py from rtl/vec/gen_tables.py: sigmoid(-a) 2^(13+n), {base 10+13, slope 0+10}, 8 segments per row\n#pragma once\n"
            f"enum {{ SIG_ROWS = {len(rows)}, LOG2E_F = {t.LOG2E_F}, LOG2E = {t.LOG2E} }};\nstatic const unsigned int SIGMOID[{8 * len(rows)}] = {{"
            + ", ".join(hex(int(b) << 10 | int(s)) for r in rows for b, s in r) + "};\n")


def build(out, defines=()):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "sigmoid.h").write_text(tables())
    objects = []
    for s in SOURCES:
        o = out / (Path(s).stem + ".o")
        run("clang", *ARCH, *FLAGS, *(f"-D{d}" for d in defines), f"-I{out}", "-c", HERE / s, "-o", o)
        objects.append(o)
    run("ld.lld", "--gc-sections", "-T", HERE / "vec.ld", "-o", out / "vec.elf", *objects)
    run("llvm-objcopy", "-O", "binary", out / "vec.elf", out / "vec.bin")
    blob = (out / "vec.bin").read_bytes()
    blob += bytes(-len(blob) % 256)
    (out / "vec.bin").write_bytes(blob)
    (out / "vec.hex").write_text("".join(f"{w:08x}\n" for w, in struct.iter_unpack("<I", blob)))
    (out / "sizes.txt").write_text(subprocess.run(["llvm-size", "-A", out / "vec.elf"], check=True, capture_output=True, text=True).stdout.replace(str(out) + "/", ""))
    (out / "sha256.txt").write_text("".join(f"{hashlib.sha256((out / d).read_bytes()).hexdigest()}  {d}\n" for d in ("vec.elf", "vec.bin", "vec.hex")))
    return blob


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=HERE / "out")
    ap.add_argument("-D", dest="defines", action="append", default=[])
    a = ap.parse_args()
    b = build(a.out, a.defines)
    print(f"image {len(b)} bytes from byte {FIRST:#x} on")

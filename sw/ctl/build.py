#!/usr/bin/env python3
"""Builds the boot ROM and the program of the controller with the clang, lld and llvm tools of the machine; nothing else is needed.

  python sw/ctl/build.py [--out folder] [-D name=value]      -> rom.elf, rom.hex (1,024 words), ctl.elf, ctl.hex (RAM, one word per line), ctl.bin, sizes.txt, sha256.txt
  -D BLOCK_PAGES=16      only for a bench with a small model of the flash; the program of the chip has no option
"""
import argparse
import hashlib
import struct
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARCH = ["--target=riscv32-unknown-elf", "-march=rv32imc_zicsr_zifencei_zba_zbb_zbs_zcb_zcmp", "-mabi=ilp32", "-mcmodel=medany", "-msmall-data-limit=0"]
FLAGS = ["-O2", "-std=gnu11", "-ffreestanding", "-fno-builtin", "-nostdlib", "-fno-pic", "-ffunction-sections", "-fdata-sections", "-Wall", "-Wextra", "-Werror"]
RAM_BYTES = 128 * 1024
PROGRAM = ["crt0.S", "main.c", "irq.c", "text.c", "play.c", "dma.c", "care.c", "load.c", "flash.c", "console.c"]
VERSION = 0x00010000


def run(*cmd):
    subprocess.run([str(c) for c in cmd], check=True)


def words(blob, path, n=None):
    blob += bytes(-len(blob) % 4)
    w = struct.unpack(f"<{len(blob) // 4}I", blob)
    path.write_text("".join(f"{v:08x}\n" for v in w) + "00000000\n" * ((n or len(w)) - len(w)))


def build(sources, script, elf, out, size, defines=()):
    objects = []
    for s in sources:
        o = out / (Path(s).stem + (".s.o" if s.endswith(".S") else ".o"))
        run("clang", *ARCH, *FLAGS, *size, *(f"-D{d}" for d in defines), f"-DRAM_BYTES={RAM_BYTES}", f"-DVERSION={VERSION}", "-c", HERE / s, "-o", o)
        objects.append(o)
    run("ld.lld", "--gc-sections", "-T", HERE / script, "-o", elf, *objects)
    raw = elf.with_suffix(".bin")
    run("llvm-objcopy", "-O", "binary", elf, raw)
    return raw.read_bytes()


def image_sum(blob):
    s = 0
    for i, (w,) in enumerate(struct.iter_unpack("<I", blob)):
        v = s ^ (0 if i == (0x80 + 8) // 4 else w)
        s = ((v << 5 | v >> 27) & 0xFFFFFFFF) * 0x9E3779B1 & 0xFFFFFFFF
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=HERE / "out")
    ap.add_argument("--rom-only", action="store_true")
    ap.add_argument("-D", dest="defines", action="append", default=[])
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    rom = build(["rom.S", "rom.c"], "rom.ld", a.out / "rom.elf", a.out, ["-Os"])
    assert len(rom) <= 4096, len(rom)
    words(rom, a.out / "rom.hex", 1024)
    done = ["rom.elf", "rom.hex"]
    if not a.rom_only:
        blob = bytearray(build(PROGRAM, "ctl.ld", a.out / "ctl.elf", a.out, [], a.defines))
        blob += bytes(-len(blob) % 4)
        magic, _, _, entry = struct.unpack_from("<4I", blob, 0x80)
        assert magic == 0x4C54434F, hex(magic)
        struct.pack_into("<I", blob, 0x84, len(blob))
        struct.pack_into("<I", blob, 0x88, image_sum(blob))
        (a.out / "ctl.bin").write_bytes(blob)
        words(bytes(blob), a.out / "ctl.hex")
        done += ["ctl.elf", "ctl.hex", "ctl.bin"]
    text = subprocess.run(["llvm-size", "-A", *(str(a.out / d) for d in done if d.endswith(".elf"))], check=True, capture_output=True, text=True).stdout
    (a.out / "sizes.txt").write_text("\n".join(line.replace(str(a.out) + "/", "") for line in text.splitlines()) + "\n")
    (a.out / "sha256.txt").write_text("".join(f"{hashlib.sha256((a.out / d).read_bytes()).hexdigest()}  {d}\n" for d in done))
    print(f"rom {len(rom)} bytes of 4096" + ("" if a.rom_only else f", program {len(blob)} bytes of {RAM_BYTES}"))


if __name__ == "__main__":
    main()

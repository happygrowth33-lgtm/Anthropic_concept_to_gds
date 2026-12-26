#!/usr/bin/env python3
"""Builds the ROM and the image of the base die's processor with the clang, lld and llvm tools of the machine; nothing else is needed.

  python sw/hbf/build.py [--out folder] [--bank 15] [--ticks 100000] [--version 1] [--main main.c] [--rom-sv file]
      -> rom.elf, rom.hex, image.elf, image.bin, image.hex (one word per line), sizes.txt, sha256.txt, and the ROM as a circuit (rtl/hbf/hbf_mcu_rom.sv)

--bank: log2 of the bytes of an image and of the RAM for data, as BANK_LG of hbf_mcu. The ROM finds the size by itself.
"""
import argparse
import hashlib
import struct
import subprocess
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARCH = ["--target=riscv32-unknown-elf", "-march=rv32imc_zicsr_zifencei_zba_zbb_zbs_zcb_zcmp", "-mabi=ilp32", "-mcmodel=medany", "-msmall-data-limit=0"]
FLAGS = ["-std=gnu11", "-ffreestanding", "-fno-builtin", "-nostdlib", "-fno-pic", "-ffunction-sections", "-fdata-sections", "-Wall", "-Wextra", "-Werror"]
MAGIC = 0x57464248


def run(*cmd):
    subprocess.run([str(c) for c in cmd], check=True)


def build(sources, script, elf, defines, *link):
    objects = []
    for s in sources:
        src = Path(s) if Path(s).is_absolute() else HERE / s
        o = elf.parent / f"{elf.stem}_{src.stem}{'_s' if src.suffix == '.S' else ''}.o"
        run("clang", *ARCH, *FLAGS, "-Os", f"-I{HERE}", *defines, "-c", src, "-o", o)
        objects.append(o)
    run("ld.lld", "--gc-sections", *link, "-T", HERE / script, "-o", elf, *objects)
    raw = elf.with_suffix(".bin")
    run("llvm-objcopy", "-O", "binary", "--remove-section=.log", "--remove-section=.bss", elf, raw)
    for o in objects:
        o.unlink()
    blob = raw.read_bytes()
    return blob + bytes(-len(blob) % 4)


def words(blob):
    return struct.unpack(f"<{len(blob) // 4}I", blob)


def image(blob):
    """Length into the head, CRC-32 behind the end."""
    b = bytearray(blob)
    assert struct.unpack_from("<I", b)[0] == MAGIC
    struct.pack_into("<I", b, 4, len(b) + 4)
    return bytes(b) + struct.pack("<I", zlib.crc32(b))


def rom_sv(w):
    """The ROM as a table: the synthesis makes logic of it, the simulator an array."""
    n = max(i for i, v in enumerate(w) if v) + 1
    rows = "".join(f"            10'd{i}: v = 32'h{v:08X};\n" for i, v in enumerate(w) if v)
    return f"""// hbf_mcu_rom: boot ROM of hbf_mcu, 1,024 words, {sum(1 for v in w if v)} of them in use. Made by sw/hbf/build.py from sw/hbf/rom.S, rom.c and common.c;
// do not change it here. Word 1,023 is the CRC-32 of all others.
`default_nettype none
module hbf_mcu_rom (
    input  wire             clk,
    input  wire             re,
    input  wire  [9:0]      a,
    output logic [31:0]     q
);
    function automatic logic [31:0] word(input logic [9:0] i);
        logic [31:0] v;
        case (i)
{rows}            default: v = '0;
        endcase
        return v;
    endfunction
    always_ff @(posedge clk) if (re) q <= word(a);
endmodule
`default_nettype wire
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=HERE / "out")
    ap.add_argument("--bank", type=int, default=15)
    ap.add_argument("--ticks", type=int, default=100000)
    ap.add_argument("--version", type=lambda s: int(s, 0), default=0x00010000)
    ap.add_argument("--main", default="main.c")
    ap.add_argument("--rom-sv", type=Path)
    a = ap.parse_args()
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    rom = build(["rom.S", "rom.c", "common.c"], "rom.ld", out / "rom.elf", [])
    assert len(rom) <= 4092, f"the ROM is too large: {len(rom)}"
    size = len(rom)
    rom += bytes(4092 - len(rom))
    rom += struct.pack("<I", zlib.crc32(rom))
    (out / "rom.hex").write_text("".join(f"{v:08x}\n" for v in words(rom)))
    if a.rom_sv:
        a.rom_sv.write_text(rom_sv(words(rom)))
    bank = 1 << a.bank
    img = image(build(["crt0.S", a.main, "common.c"], "image.ld", out / "image.elf",
                      [f"-DIMAGE_VERSION={a.version:#x}", f"-DTICKS={a.ticks}"], f"--defsym=BANK={bank}"))
    assert len(img) <= bank, f"the image is too large: {len(img)} of {bank}"
    (out / "image.bin").write_bytes(img)
    (out / "image.hex").write_text("".join(f"{v:08x}\n" for v in words(img)))
    done = ["rom.hex", "image.bin", "image.hex"]
    text = subprocess.run(["llvm-size", "-A", str(out / "rom.elf"), str(out / "image.elf")], check=True, capture_output=True, text=True).stdout
    (out / "sizes.txt").write_text(text.replace(str(out) + "/", ""))
    (out / "sha256.txt").write_text("".join(f"{hashlib.sha256((out / d).read_bytes()).hexdigest()}  {d}\n" for d in done))
    print(f"ROM {size} bytes of 4092, image {len(img)} bytes of {bank}")


if __name__ == "__main__":
    main()

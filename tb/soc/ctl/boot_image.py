"""A small program with the head that the boot ROM wants. The check sum is calculated here from its text in docs/design/ctl.md and sw/ctl/hal.h, not by the build script."""
import os
from pathlib import Path

from tools import link

WORK = os.environ.get("WORK", ".")
ROOT = Path(__file__).resolve().parents[3]
RAM, SYS, SCRATCH, GO, MAGIC = 0x10000000, 0x03000000, 0x03000008, 0x600DB007, 0x4C54434F
FLAG = RAM + 0x1E000


def rom_image():
    w = [int(l, 16) for l in (ROOT / "sw/ctl/out/rom.hex").read_text().split()]
    return b"".join(x.to_bytes(4, "little") for x in w)


def total(blob, at=0x88):
    """s = rol(s xor w, 5) x 0x9E3779B1 over all words, the one of the sum itself counts as 0."""
    s = 0
    for i in range(0, len(blob), 4):
        v = s ^ (0 if i == at else int.from_bytes(blob[i:i + 4], "little"))
        s = ((v << 5 | v >> 27) & 0xFFFFFFFF) * 0x9E3779B1 & 0xFFFFFFFF
    return s


def program(r, n=300, value=0x600D):
    """An image that says one byte over the serial line, writes a flag and stops; filled up with random words."""
    text = f""".globl _start
.section .text
.org 0x80
.word {MAGIC}, 0, 0, _start, 1, 0, 0, 0
_start: li t0, 0x03000010
sw zero, 0(t0)
li t0, 0x03001000
li t1, '#'
sw t1, 0(t0)
csrr t1, mhartid
li t0, {FLAG}
sw t1, 4(t0)
li t1, {value}
sw t1, 0(t0)
1: j 1b
"""
    p = os.path.join(WORK, "hello.S")
    with open(p, "w") as f: f.write(text)
    img, sym = link(WORK, "hello", [p], RAM)
    img = bytearray(img + bytes(-len(img) % 4) + r.randbytes(4 * n))
    img[0x84:0x88] = len(img).to_bytes(4, "little")
    img[0x88:0x8C] = total(img).to_bytes(4, "little")
    return bytes(img)

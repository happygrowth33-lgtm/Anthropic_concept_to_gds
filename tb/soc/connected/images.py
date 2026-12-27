"""Prepare model inputs only. The engines obtain expert weights via their RTL read ports."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
MODELS = ("demo_a", "demo_b")


def table(work):
    sys.path[0:0] = [str(ROOT / "tb/hbf"), str(ROOT / "tb/hbf_boot")]
    import ref_boot as rb
    del sys.path[:2]

    # Same orderly-stop map as tb/two_die. Every logical block is full,
    # identity mapped and scrambled by the NAND model, with two spare blocks.
    sz = rb.Sizes(4, 6, 2, 2)
    full = [rb.pack(dict(next=1 << sz.blk_lg, phys=b), rb.MAP) for b in range(sz.h)]
    state = [rb.pack(dict(state=rb.TABLE if b == sz.t else rb.USED if b < sz.h else rb.FREE), rb.PHY)
             for b in range(sz.t + 1)]
    cells = rb.cells_of(sz, rb.entries_of(sz, {p: (full, state) for p in range(sz.np)}), 1, 1)
    with (work / "image.txt").open("w") as f:
        for plane in (0, 1):
            for k in range(0, len(cells), 2):
                f.write(f"{sz.page(sz.t, k // 64, plane):x} {k % 64 // 2:x} {cells[k+1] << 576 | cells[k]:0288x}\n")


def prepare(work, waves, seed, bad_weight=False):
    sys.path.insert(1, str(ROOT / "tb/soc/die"))
    from prep import mktable, soc_ref
    from expert import lines, write_resident

    table(work)
    images = {}
    sizes = []
    for d, model in enumerate(MODELS):
        core = work / f"core{d}"
        core.mkdir(parents=True, exist_ok=True)
        t = mktable.make(model, "demo", waves, 3)
        mem = soc_ref.load(t, soc_ref.random_data(model, seed))
        write_resident(core, t, mem)
        for c in (0, 1):
            pages = mem.flash[0, c].transpose(1, 0, 2).reshape(-1, 4096)
            assert 0 < len(pages) <= 4096 and len(pages) % 4 == 0
            images[d, c] = pages
            with (core / f"ref{c}.hex").open("w") as f:
                lines(f, 0, pages.reshape(-1, 64))
        assert len(images[d, 0]) == len(images[d, 1])
        sizes.append(len(pages))
    for stack in range(4):
        d, c = divmod(stack, 2)
        data = np.zeros((4096, 4096), np.uint8)
        for parity in (0, 1):
            pages = images[d ^ parity, c]
            data[parity:len(pages):2] = pages[parity::2]
        if bad_weight and stack == 2:
            # Die 0, channel 0, first remote lane. ECC will be valid for the
            # wrong byte. Only the independent engine-side check can catch it.
            data[1, 0] ^= 1
        with (work / f"stack{stack}.hex").open("w") as f:
            lines(f, 0, data.reshape(-1, 64))
    return sizes

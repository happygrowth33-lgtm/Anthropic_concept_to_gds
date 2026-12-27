"""Physical weight layout. The read scoreboard keeps the original byte order."""
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
N = 16
BASE = 131072
PITCH = 32768


def stripes(pages, d):
    first, second, third = np.split(pages, 3)
    owned = np.concatenate((first, third)) if d == 0 else second
    groups = owned.reshape(-1, 4, 4096)
    return [groups[c::N].reshape(-1, 4096) for c in range(N)]


def prepare(work, model, waves, seed):
    sys.path.insert(1, str(HERE.parent / "die"))
    from prep import mktable, soc_ref
    from expert import lines, write_resident

    t = mktable.make(model, "demo", waves, 3)
    mem = soc_ref.load(t, soc_ref.random_data(model, seed))
    sizes = set()
    for d in (0, 1):
        core = work / f"core{d}"
        core.mkdir(parents=True, exist_ok=True)
        write_resident(core, t, mem)
        for c in (0, 1):
            pages = mem.flash[0, c].transpose(1, 0, 2).reshape(-1, 4096)
            sizes.add(len(pages))
            with (core / f"ref{c}.hex").open("w") as ref:
                lines(ref, 0, pages.reshape(-1, 64))
            with (work / f"stack{2*d+c}.txt").open("w") as image:
                for line in (core / f"hbm{c}.hex").read_text().splitlines():
                    if line.startswith("@"):
                        pos = int(line[1:], 16)
                    else:
                        assert pos < BASE
                        image.write(f"{pos:x} {line}\n")
                        pos += 1
                for k, block in enumerate(stripes(pages, d)):
                    assert 0 < 16*len(block) <= PITCH and len(block) % 4 == 0
                    for i, data in enumerate(block.reshape(-1, 256)):
                        image.write(f"{BASE+k*PITCH+i:x} {data[::-1].tobytes().hex()}\n")
    assert len(sizes) == 1
    return sizes.pop()

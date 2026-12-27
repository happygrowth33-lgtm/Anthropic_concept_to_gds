"""Transfer a demonstration's actual packed expert weights through the linked DMA and HBF channel RTL.

Run once per model and channel. Each independent simulation uses the full channel address space.
Only verified readback bytes are published for consumption by the model runner.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tb/soc/dma"), str(ROOT / "tools/soc")]
import mktable
import soc_ref
import ref_dma as ref
import traffic
import run as dma


def packed(model, seed, channel):
    t = mktable.make(model, "demo", 1, 3)
    data = soc_ref.random_data(model, seed)
    m = soc_ref.load(t, data)
    # DMA addresses are page-major, with lane as the low two bits.
    return np.ascontiguousarray(m.flash[0, channel].transpose(1, 0, 2)).reshape(-1, 4096)


def transfer(folder, model, seed, channel, sim):
    output = folder / model / str(seed)
    work = output / f"ch{channel}"
    work.mkdir(parents=True, exist_ok=True)
    published = output / f"ch{channel}.bin"
    published.unlink(missing_ok=True)
    payload = packed(model, seed, channel)
    pages = len(payload)
    assert 0 < pages <= 4096
    ring, start, dest, high = 8192, 8192, 131072, 1 << 20
    words = payload.view("<u4").reshape(-1, 4, 16)
    assert start + len(words) <= dest and dest + len(words) <= high
    mem = ref.Memories(5, 4, 4096, blank=True)
    p = traffic.Plan(np.random.default_rng(seed), mem, ring)
    p.hbm = {start + i: w for i, w in enumerate(words)}
    # Each read waits for the previous write, and runs to a disjoint HBM address.
    p.add(1, 0, start, pages, gap=0)
    p.add(0, 0, dest, pages, gap=0)
    mem.words = dict(p.hbm)
    ref.write_test(work, p.cmds, hbm=p.hbm)
    print(f"{model} seed={seed} ch={channel} transferring {pages} pages", flush=True)
    code, text = dma.simulate(
        sim,
        work,
        seed=seed + channel,
        lo=ring,
        hi=high,
        tr=100,
        tprog=1500,
        terase=4000,
        share=255,
        limit=2000000,
        hlat=100,
        erases=16,
        nandlog=work / "nand.log",
        progress=50000,
    )
    if code or "Error" in text:
        raise RuntimeError(text[-1500:])
    errors = ref.judge(work, mem, p.cmds, ring=ring, lo=ring, hi=high)
    assert not errors, errors[:3]
    got = {}
    with (work / "hbm.out").open() as f:
        for line in f:
            addr, count, _, hexword = line.split()
            i = int(addr) - dest
            if 0 <= i < len(words):
                assert i not in got and int(count) == 1
                got[i] = bytes.fromhex(hexword)[::-1]
    assert len(got) == len(words), (len(got), len(words))
    restored = b"".join(got[i] for i in range(len(words)))
    assert restored == payload.tobytes(), "DMA readback differs from the original packed expert weights"
    (work / "verified.bin").write_bytes(restored)
    (work / "verified.bin").replace(published)
    result = dict(
        model=model,
        seed=seed,
        channel=channel,
        pages=pages,
        bytes=len(restored),
        sha256=hashlib.sha256(restored).hexdigest(),
        words=len(got),
    )
    (work / "verified.json").write_text(json.dumps(result, indent=2) + "\n")
    print("PASS", result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("model", choices=["demo_a", "demo_b"])
    parser.add_argument("channel", type=int, choices=range(2))
    parser.add_argument("--seed", type=int, default=1)
    a = parser.parse_args()
    sim = dma.build({"PL_LG": 5, "BLK_LG": 4}, ["LINK", "REAL_BASE"])
    transfer(a.folder.resolve(), a.model, a.seed, a.channel, sim)

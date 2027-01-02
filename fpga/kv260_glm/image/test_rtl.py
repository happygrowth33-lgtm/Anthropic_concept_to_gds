#!/usr/bin/env python3
"""The image against the circuits of the repository, with Verilator: python3 test_rtl.py. About a minute, most of it the build.
 1. The pages that mkimage.py writes are bit for bit the cells of tb/hbf_boot/nand_full.sv, filled with the weights by soc_ref.put_flash as the benches do it.
 2. The decoder and the scrambler of the base die give back the weights; 1 to 6 planted wrong cells are corrected, 7 and more are reported."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fp4            # noqa: E402
import mkimage        # noqa: E402
import glm_names      # noqa: E402
import pages          # noqa: E402
import repo           # noqa: E402
import st_read        # noqa: E402
import test_image     # noqa: E402
import testdata       # noqa: E402

SRC = ["rtl/hbf/hbf_pkg.sv", "rtl/hbf/hbf_mgt_pkg.sv", "rtl/hbf_ecc/bch_code_pkg.sv", "rtl/hbf_ecc/bch_root.sv", "rtl/hbf_ecc/bch_dec.sv", "rtl/hbf/hbf_ecc_dec.sv",
       "rtl/hbf/hbf_scr.sv", "tb/hbf_boot/nand_full.sv"]


def hexa(rows):
    return "\n".join(r[::-1].tobytes().hex() for r in rows) + "\n"


def words(path, n):
    return np.stack([np.frombuffer(bytes.fromhex(x), np.uint8)[::-1] for x in path.read_text().split()]).reshape(-1, n)


def main():
    t, work = time.time(), Path(tempfile.mkdtemp(prefix="image_rtl_"))
    try:
        r = subprocess.run(["verilator", "--binary", "--timing", "--assert", "-O3", "-j", "2", "-CFLAGS", "-O0 -std=gnu++20 -fcoroutines", "-MAKEFLAGS", "OPT_FAST=-O0 OPT_SLOW=-O0 OPT_GLOBAL=-O0", "-Wno-fatal", "-Wno-lint", "-Wno-style", "--top-module", "tb_image", "--Mdir",
                            str(work / "obj"), *[str(repo.ROOT / s) for s in SRC], str(HERE / "tb_image.sv")], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-3000:]
        print(f"built in {time.time() - t:.0f} s", flush=True)
        # the small die of the repository: 2 channels; 8 experts
        testdata.checkpoint(work / "ck", seed=21)
        flips = [(3 * n, 5 * n, n) for n in range(1, 7)] + [(40, 11, 7), (41, 12, 9)]
        k = None
        for name, extra in (("clean", []), ("hurt", [x for p, b, n in flips for x in ("--flip", f"1:{p}:{b}:{n}")])):
            test_image.must(mkimage, "make", work / "ck", work / f"{name}.img", "--channels", 2, *extra)
        man = json.loads((work / "clean.img.json").read_text())
        lay, k = mkimage.layout_of(man), man["numbers"]["k"]
        m, w = glm_names.Map(st_read.Checkpoint(work / "ck")), {}
        for l in lay.layers:
            for e in range(lay.experts):
                w[l, e] = []
                for x in ("gate", "up", "down"):
                    c, s, g = (m.ck.read(f"model.language_model.layers.{l}.mlp.experts.{e}.{x}_proj.{p}") for p in ("weight_packed", "weight_scale", "weight_global_scale"))
                    w[l, e].append((np.stack([c & 15, c >> 4], -1).reshape(len(c), -1).astype(np.int64),
                                    fp4.rescale_table(float(g[0]), k["down" if x == "down" else "gate_up"])[0][s].astype(np.int64)))
        _, _, mem = test_image.bench(lay, w, k, None)
        n = lay.window_info(0)["pages"]
        for window in (0, 1, 3):                                 # layers 2 and 3, both channels
            i = lay.window_info(window)
            g = window // 2
            plain = mem.flash[0, i["channel"]].transpose(1, 0, 2).reshape(-1, 4096)[g * n:(g + 1) * n]
            assert n <= 256                                      # the bench's file has places for 256 pages
            (work / "mem.hex").write_text(hexa(plain.reshape(-1, 64)))
            raw = np.fromfile(work / ("hurt.img" if window == 1 else "clean.img"), np.uint8).reshape(lay.windows, lay.stride, 4608)[window, :n]
            (work / "raw.hex").write_text(hexa(raw.reshape(-1, 72)))
            r = subprocess.run([str(work / "obj/Vtb_image"), f"+mem={work}/mem.hex", f"+raw={work}/raw.hex", f"+cells={work}/cells.txt", f"+read={work}/read.txt", "+first=0",
                                f"+pages={n}"], capture_output=True, text=True)
            assert r.returncode == 0 and "DONE" in r.stdout, r.stdout + r.stderr
            cells = words(work / "cells.txt", 72).reshape(-1, 4608)
            clean = np.fromfile(work / "clean.img", np.uint8).reshape(lay.windows, lay.stride, 4608)[window, :n]
            assert (cells == clean).all(), f"window {window}: {(cells != clean).sum()} bytes differ from nand_full"
            got = [x.split() for x in (work / "read.txt").read_text().splitlines()]
            data = np.stack([np.frombuffer(bytes.fromhex(x[0]), np.uint8)[::-1] for x in got])
            want = {64 * p + b: n for p, b, n in flips} if window == 1 else {}
            lost = {x for x, c in want.items() if c > 6}
            for x, f in enumerate(got):
                c = want.get(x, 0)
                assert (int(f[1]), int(f[2]), int(f[3])) == ((0, 1, 0) if c > 6 else (c, 0, 0)), (window, x, f[1:], c)
            ok = np.array([x not in lost for x in range(len(data))])
            assert (data[ok] == plain.reshape(-1, 64)[ok]).all() and len(data) == 64 * n
            print(f"window {window}: {n} pages = {64 * n} words equal to nand_full; the decoder of the base die gives the weights back, {len(want) - len(lost)} words corrected, {len(lost)} lost")
        # pages far up in the address range: the cells depend on page of the block and plane
        far = (1 << 20) - 200
        d = np.random.default_rng(1).integers(0, 256, (256, 4096), np.uint8)
        (work / "mem.hex").write_text(hexa(d.reshape(-1, 64)))
        place = (far + np.arange(200)) % 256                     # the model repeats its file every 256 pages
        raw = pages.engine().encode(d[place], far, 4, 10)
        (work / "raw.hex").write_text(hexa(raw.reshape(-1, 72)))
        r = subprocess.run([str(work / "obj/Vtb_image"), f"+mem={work}/mem.hex", f"+raw={work}/raw.hex", f"+cells={work}/cells.txt", f"+read={work}/read.txt", f"+first={far}",
                            "+pages=200"], capture_output=True, text=True)
        assert r.returncode == 0 and "DONE" in r.stdout, r.stdout + r.stderr
        assert (words(work / "cells.txt", 72).reshape(-1, 4608) == raw).all(), "pages at the upper end"
        print(f"pages {far}..{far + 199}: equal to nand_full")
        print(f"all passed, {time.time() - t:.0f} s")
        return 0
    except AssertionError as e:
        print(f"FAILED: {e}")
        return 1
    finally:
        shutil.rmtree(work)


if __name__ == "__main__":
    sys.exit(main())

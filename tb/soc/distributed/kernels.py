"""Ordered, untimed calls to the Verilated arithmetic blocks from the command driver."""
from collections import Counter
from pathlib import Path
import struct
import subprocess

import numpy as np


class Kernels:
    def __init__(self, build):
        self.build = Path(build) / "kernels"
        self.rtl = {}
        self.totals = Counter()

    def close(self):
        for proc in self.rtl.values():
            proc.stdin.close()
            proc.stdout.close()
            if proc.wait(timeout=30):
                raise RuntimeError(f"kernel failed: {proc.args}")
        self.rtl.clear()

    def submit(self, module, args, data, size):
        if module not in self.rtl:
            self.rtl[module] = subprocess.Popen([self.build / module / f"V{module}"],
                                                stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        proc = self.rtl[module]
        proc.stdin.write(struct.pack(f"<{len(args)}I", *args))
        for part in data:
            proc.stdin.write(part.tobytes())
        proc.stdin.flush()
        out = proc.stdout.read(size)
        if len(out) != size:
            raise RuntimeError(f"{module} returned {len(out)} of {size} bytes for {args}")
        self.totals[module] += 1
        return out

    def tile(self, x, w, lens=None, c=0, k=0):
        att = lens is not None
        nout = 192 if att else len(w)
        lengths = np.asarray(lens, np.uint8) if att else np.empty(0, np.uint8)
        weights = np.asarray(w, np.uint8).flatten()
        image = np.pad(weights, (0, -len(weights) % 4096), constant_values=127)
        rows = []
        for at in range(0, len(x), 8):
            group = np.asarray(x[at:at+8], np.uint8)
            args = [att, len(group), x.shape[1] // 64, len(w), c, k]
            result = self.submit("attn_tile", args, [group, lengths, image], 8*len(group)*nout)
            rows.append(np.frombuffer(result, "<i8").reshape(len(group), nout))
        self.totals["attention" if att else "matrix"] += 1
        return np.concatenate(rows)

    def norm_rope(self, code, gain, deps, plain=False, position=None, freq=None):
        rows, length = code.shape
        assert not np.any(code & 15)
        data = [(code >> 4).astype("<u2")]
        if not plain:
            assert np.all(gain == gain[0])
            data.append(gain[0].astype("<u2"))
        if position is not None:
            assert len(freq) == 32
            data.append(np.array(freq, dtype="<u8"))
        args = [rows, length, int(deps[0]) << 8 | int(deps[1]), plain, position is not None, position or 0]
        n = code.size
        out = self.submit("norm_rope_unit", args, data, n + (0 if length % 16 else n//16*9))
        codes = np.frombuffer(out, np.uint8, n).reshape(rows, length)
        if length % 16:
            return codes, None, None
        fp4 = np.frombuffer(out, np.uint8, offset=n).reshape(rows, length//16, 9)
        digits = np.stack([fp4[:, :, :8] & 15, fp4[:, :, :8] >> 4], axis=-1)
        return codes, fp4[:, :, 8], digits.reshape(rows, -1, 16)

    def route(self, code, bias, k):
        assert (k, code.shape[1]) in ((4, 40), (6, 24)) and not np.any(code & 15)
        packed = bias.astype("<i4").view(np.uint8).reshape(len(bias), 4)[:, :3]
        data = [(code >> 4).astype("<u2"), packed]
        out = self.submit("router_top4" if k == 4 else "route6", [len(code)], data, len(code)*4*k)
        pairs = np.frombuffer(out, "<u2").reshape(len(code), k, 2)
        return pairs[:, :, 0], pairs[:, :, 1]

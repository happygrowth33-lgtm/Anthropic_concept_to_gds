"""What the channel of tb_perf.sv has to compute, from the definition: contents of the flash and of the untouched HBM, activations, sums.

Nothing here looks at how the circuits do it. The arithmetic is that of tb/m4.py (exact sums), tb/vec/ref.py (SwiGLU, rounding) and tb/engine/ref_engine.py
(FP32 sums), the layout in flash that of tb/engine/net.py: on a channel layer after layer, expert after expert, gate+up before down, whole pages, lane p owns
every fourth page. Channel 0 of 16; the inputs of a down matrix that other channels make come from a function (perf_pkg.sv).
"""
from pathlib import Path

import numpy as np
import ref
import ref_engine as eng

import m4

M32 = np.uint64(0xFFFFFFFF)


def mul32(a, b):
    return np.asarray(a, np.uint64) * np.uint64(b) & M32


def mix(k, salt):
    h = mul32(np.asarray(k, np.uint64) ^ np.uint64(salt * 0x85EBCA6B & 0xFFFFFFFF), 0x9E3779B1)
    h = mul32(h ^ h >> np.uint64(15), 0x2545F491)
    return h ^ h >> np.uint64(13)


def act(k):
    """Activation words of these keys: (codes (.., 16), scales)."""
    k = np.asarray(k, np.uint64)
    h = np.stack([mix(k, 1), mix(k, 2)], -1)
    codes = (h[..., None] >> np.uint64(4) * np.arange(8, dtype=np.uint64) & np.uint64(15)).astype(np.int64).reshape(*k.shape, 16)
    s = (mix(k, 3) & np.uint64(127)).astype(np.int64)
    return codes, np.where(s == 127, 126, s)


class Channel:
    def __init__(self, shape, table, nf, nr, wrap, ha_w=20):
        """table: (2**n, 16) words of 32 bits, the random part of the flash. nf experts in flash, nr behind them in HBM."""
        self.s, self.table, self.nf, self.nr, self.wrap, self.ha_w = shape, table, nf, nr, wrap, ha_w
        self.exp_i = self.exp_o = self.exp_d = 0

    # ------------------------------------------------------------------ contents
    def flash(self, lane, page, beats):
        """`beats` words of 64 bytes from the start of a page of a lane; the lane's next page is the channel's fourth one after it."""
        n = np.arange(beats, dtype=np.uint32)
        x = (((page + n // 64) * 4 + lane) << 6 | n % 64).astype(np.uint32)[:, None]
        d = self.table[x[:, 0] & len(self.table) - 1] ^ x ^ np.arange(16, dtype=np.uint32) * np.uint32(0x9E3779B9)
        return d.astype("<u4").view(np.uint8).reshape(beats, 64)

    @staticmethod
    def hbm(addr, words):
        """What nobody has written, 256 bytes per word (init_cell and word_key in tb/hbm/hbm4_pkg.sv, 3 stack IDs)."""
        a = np.arange(addr, addr + words, dtype=np.uint64)
        c = a // np.uint64(64)
        key = (c % np.uint64(3)) << np.uint64(23) | a % np.uint64(2) << np.uint64(22) | (c // np.uint64(3) % np.uint64(8)) << np.uint64(19) \
            | (c // np.uint64(24) & np.uint64(0x3FFF)) << np.uint64(5) | a % np.uint64(64) // np.uint64(2)
        out = np.zeros((words, 8, 8), np.uint32)
        for pc in range(8):
            x = mul32(key, 0x9E3779B1) ^ np.uint64(pc * 0x85EBCA6B & 0xFFFFFFFF)
            x = mul32(x ^ x >> np.uint64(15), 0x2545F491)
            out[:, pc] = ((x ^ x >> np.uint64(13))[:, None] + np.arange(8, dtype=np.uint64) * np.uint64(0x6C078965) & M32).astype(np.uint32)
        return out.astype("<u4").view(np.uint8).reshape(words, 4, 64).transpose(1, 0, 2)

    def part(self, layer, e, kind):
        """(codes (outputs, inputs), scales (outputs, inputs / per)) of a part on this channel."""
        s, la = self.s, layer % self.wrap
        n = s.beats[kind]
        if e < self.nf:
            page = (la * self.nf + e) * sum(s.pages) + kind * s.pages[0]
            lanes = np.stack([self.flash(p, page, n) for p in range(4)])
        else:
            lanes = self.hbm((1 << self.ha_w) + (la * self.nr + e - self.nf) * sum(s.beats) + kind * s.beats[0], n)
        g, u, b = s.grps[kind], s.units[kind], s.per // 2
        d = lanes.reshape(4, g, u, 1 + b, 64)
        scales = d[:, :, :, 0].reshape(4, g, u, 8, 8).transpose(1, 0, 4, 2, 3).reshape(32 * g, 8 * u)
        w = np.stack([d[:, :, :, 1:] & 15, d[:, :, :, 1:] >> 4], -1).reshape(4, g, u, b, 8, 16)
        return w.transpose(1, 0, 4, 2, 3, 5).reshape(32 * g, 16 * u * b).astype(np.int64), scales.astype(np.int64)

    # ------------------------------------------------------------------ activations
    def inputs(self, layer, tokens):
        k = np.asarray(tokens, np.uint64)[:, None] << np.uint64(9) | np.uint64((layer & 15) << 19) | np.arange(self.s.hid // 16, dtype=np.uint64)
        codes, scales = act(k)
        return codes.reshape(len(k), -1), scales

    def others(self, layer, e, tokens):
        k = np.asarray(tokens, np.uint64)[:, None] << np.uint64(9) | np.uint64(2 << 30 | (layer & 15) << 26 | e << 19) | np.arange(self.s.inter // 16, dtype=np.uint64)
        return act(k)

    # ------------------------------------------------------------------ results
    def gate_up(self, layer, e, tokens):
        y = m4.matmul64(*self.part(layer, e, 0), *self.inputs(layer, tokens)).reshape(len(tokens), -1, 4, 8)
        return y[..., :4].reshape(len(tokens), -1, 16), y[..., 4:].reshape(len(tokens), -1, 16)

    def down_sums(self, layer, e, tokens, own=None, far=None):
        """Exact sums of the down part, (tokens, outputs). far: the numbers that the function of the other channels' inputs gets instead of the tokens."""
        codes, scales = self.others(layer, e, tokens if far is None else far)
        sc, co = own if own is not None else ref.swiglu(*self.gate_up(layer, e, tokens), self.exp_i, self.exp_o)
        codes[:, ::self.s.nch], scales[:, ::self.s.nch] = co, sc                    # block 16 g + 0 comes from this channel
        return m4.matmul64(*self.part(layer, e, 1), codes.reshape(len(tokens), -1), scales)

    def binary_points(self, tokens=np.arange(4)):
        """As a host would choose them: gates and ups of a few units, products in the range of a scale, down results around 1."""
        g, u = self.gate_up(0, 0, tokens)
        self.exp_i = int(np.clip(np.rint(1 - np.log2(np.std(g * 2.0**-20))), -32, 31))
        a = np.maximum(g * 2.0**(self.exp_i - 20), 0) * u * 2.0**(self.exp_i - 20)
        self.exp_o = int(np.clip(np.rint(2 - np.log2(np.std(a))), -32, 31))
        self.exp_d = int(np.clip(np.rint(20 - np.log2(np.std(self.down_sums(0, 0, tokens).astype(float)))), -32, 31))
        return self.exp_i, self.exp_o, self.exp_d

    def sums(self, layer, picks, gates, tokens):
        """{token: FP32 codes of its sums on this channel} for those of `tokens` that have an expert here. picks, gates: (all tokens, k)."""
        tokens = np.asarray(tokens)
        d = np.zeros((len(tokens), picks.shape[1], 32 * self.s.grps[1]), np.int64)
        for e in range(self.nf + self.nr):
            t, slot = np.nonzero(picks[tokens] == e)
            if len(t):
                every = np.flatnonzero((picks == e).any(1))         # the circuit takes the newest choice of an expert first, the bench numbers its lots from the
                far = every[::-1][np.searchsorted(every, tokens[t])]    # oldest one: the i-th token from the front gets the inputs named after the i-th one from the end
                d[t, slot] = ref.from_fixed(self.down_sums(layer, e, tokens[t], far=far), 20, 8, self.exp_d)
        here = picks[tokens] < self.nf + self.nr
        return {int(tokens[i]): eng.reduce(gates[tokens[i]][here[i]], d[i][here[i]]) for i in range(len(tokens)) if here[i].any()}


def read_sums(path, shape):
    """{layer: {token: FP32 codes}} from the file of the bench. Every eighth of a group must come once, in order, the end marked."""
    out, at, gd = {}, {}, shape.grps[1]
    for ln in Path(path).read_text().splitlines(keepends=True):
        if not ln.endswith("\n"):                       # the rest of this line is still in a buffer of the simulator
            break
        la, t, i, last, h = ln.split()
        la, t, i = int(la), int(t), int(i)
        assert i == at.get((la, t), 0) and int(last) == (i == 4 * gd - 1), f"layer {la}, token {t}: part {i} after {at.get((la, t), 0) - 1}, end {last}"
        at[la, t] = i + 1
        out.setdefault(la, {}).setdefault(t, np.zeros(32 * gd, np.uint32))[8 * i:8 * i + 8] = np.frombuffer(bytes.fromhex(h), ">u4")[::-1]
    return out

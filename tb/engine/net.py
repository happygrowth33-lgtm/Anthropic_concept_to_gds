"""A small network of experts for the test of the whole engine.

Every expert of every layer has its own weights. This file lays them out for flash and HBM, computes the sums of a layer
from the definition (matrix by matrix, no groups, no order of rows), and makes the activations and choices of the next
layer from the sums of the layer before. What stands in for the attention part need not be a real one, but
everything the engine gets depends on everything it has delivered.
"""
import m4
import numpy as np
import ref
import ref_engine as eng


class Shape:
    """Groups, units, padding and pages of the two parts on one channel. [0] gate+up, [1] down."""

    def __init__(self, nch, hid, inter, per=16):
        self.nch, self.hid, self.inter, self.per = nch, hid, inter, per
        self.inputs = (hid, inter)
        self.grps = (inter // (16 * nch), hid // (32 * nch))
        self.units = tuple(n // (8 * per) for n in self.inputs)
        assert all(u * 8 * per == n for u, n in zip(self.units, self.inputs)) and self.grps[0] * 16 * nch == inter and self.grps[1] * 32 * nch == hid
        self.beats = tuple(g * u * (per // 2 + 1) for g, u in zip(self.grps, self.units))
        self.pad = tuple(-b % 64 for b in self.beats)
        self.pages = tuple(-(-b // 64) for b in self.beats)
        self.lines = tuple(n // 64 for n in self.inputs)


class Net:
    def __init__(self, r, shape, layers, experts, nf, nr, first, tokens, k, bias=None, wide=False):
        """experts: of the whole layer; this stack holds nf in flash and nr in HBM, from number `first` on."""
        self.r, self.s, self.layers, self.nf, self.nr, self.first, self.k = r, shape, layers, nf, nr, first, k
        n = nf + nr
        lo, hi = (0x00, 0x7E) if wide else (0x38, 0x48)
        draw = lambda o, i: (m4.random_codes(r, (o, i)), m4.random_scales(r, (o, i // 16), lo, hi) if shape.per == 16 else self.powers(o, i, wide))
        self.w = [[(draw(shape.inter, shape.hid), draw(shape.inter, shape.hid), draw(shape.hid, shape.inter)) for _ in range(n)] for _ in range(layers)]
        self.proj = r.normal(size=(layers, shape.hid, experts)) / np.sqrt(shape.hid)
        self.bias = np.zeros(experts) if bias is None else np.asarray(bias, float)
        self.h = r.normal(size=(tokens, shape.hid))
        # Binary points, as the host would choose them: gates and ups of a few units, products in the range of a scale.
        c, sc = self.quantise(self.h)
        g, u = (m4.matmul64(*self.w[0][0][j], c, sc).astype(float) * 2.0**-20 for j in (0, 1))
        self.exp_i = int(np.clip(np.rint(1 - np.log2(np.std(g))), -32, 31))
        a = np.maximum(g * 2.0**self.exp_i, 0) * u * 2.0**self.exp_i
        self.exp_o = int(np.clip(np.rint(2 - np.log2(np.std(a))), -32, 31))
        sa, a = ref.swiglu(*(np.rint(v * 2.0**20).astype(np.int64).reshape(tokens, -1, 16) for v in (g, u)), self.exp_i, self.exp_o)
        self.exp_d = int(np.clip(np.rint(20 - np.log2(np.std(m4.matmul64(*self.w[0][0][2], a.reshape(tokens, -1), sa).astype(float)))), -32, 31))

    def powers(self, o, i, wide):
        top = 16 if wide else 9                             # powers of two below 2**8, as recoded from MXFP4
        return m4.mxfp4_scale(self.r.integers(top - 16 if wide else top - 3, top + 1, (o, i // 32)), 16)

    # ------------------------------------------------------------------ images
    def channel_part(self, layer, e, kind, c):
        """4 lanes x beats x 64 bytes: the rows of this part that lie on channel c."""
        gate, up, down = self.w[layer][e]
        w, s = (ref.join_gate_up(p, q) for p, q in zip(gate, up)) if kind == 0 else down
        rows = np.concatenate([np.arange(32) + 32 * (g * self.s.nch + c) for g in range(self.s.grps[kind])])
        return m4.pack_groups(w[rows], s[rows])

    def write_flash(self, path, mem_lg):
        """All channels one after the other; on a channel layer after layer, expert after expert, gate+up before down. Lane p owns every fourth page."""
        room = (1 << mem_lg) // self.s.nch
        with open(path, "w") as f:
            for c in range(self.s.nch):
                lanes = np.concatenate([m4.to_pages(self.channel_part(la, e, k, c)) for la in range(self.layers) for e in range(self.nf) for k in range(2)], 1)
                mem = lanes.reshape(4, -1, 64, 64).transpose(1, 0, 2, 3).reshape(-1, 64)
                assert len(mem) <= room, f"{len(mem)} words on a channel, there is room for {room}"
                f.write(f"@{c * room:x}\n" + "\n".join(row[::-1].tobytes().hex() for row in mem) + "\n")

    def write_hbm(self, path, c, ring):
        """The resident experts of channel c, behind the ring, 256-byte words without padding."""
        with open(path, "w") as f:
            f.write("@0\n" + "0" * 512 + "\n")
            if self.nr:
                part = [self.channel_part(la, self.nf + e, k, c) for la in range(self.layers) for e in range(self.nr) for k in range(2)]
                f.write(f"@{ring:x}\n" + "\n".join(row[::-1].tobytes().hex() for p in part for row in p.transpose(1, 0, 2).reshape(-1, 256)) + "\n")

    # ------------------------------------------------------------------ from layer to layer
    @staticmethod
    def quantise(h):
        """Numbers to FP4 with a scale per 16: any sensible rule will do."""
        b = (h / np.sqrt((h * h).mean(1, keepdims=True))).reshape(len(h), -1, 16)
        steps = ref.E4M3 / 512.0
        code = np.clip(np.searchsorted(steps, np.abs(b).max(-1) / 6), 1, 0x7E)
        v = np.abs(b) / steps[code][..., None]
        mag = m4.MAG / 2.0
        c = np.abs(v[..., None] - mag).argmin(-1)
        return np.where(c == 0, 0, c | (b < 0) << 3).reshape(len(h), -1), code

    def inputs(self, layer):
        """Activations and choices of a layer: codes, scales, (tokens, k) experts and BF16 gates."""
        codes, scales = self.quantise(self.h)
        score = self.h @ self.proj[layer] / np.sqrt((self.h**2).mean(1, keepdims=True))
        picks = np.argsort(-(score + self.bias), 1, kind="stable")[:, :self.k]
        gates = ref.from_float(1 / (1 + np.exp(-np.take_along_axis(score, picks, 1))))
        return codes, scales, picks, gates

    def sums(self, layer, codes, scales, picks, gates):
        """{token: FP32 codes of its hid sums}, for tokens with at least one expert on this stack."""
        tokens = len(codes)
        d = np.zeros((tokens, self.k, self.s.hid), np.int64)
        for e in range(self.nf + self.nr):
            t, slot = np.nonzero(picks == self.first + e)
            if len(t):
                gate, up, down = self.w[layer][e]
                g, u = (m4.matmul64(*w, codes[t], scales[t]).reshape(len(t), -1, 16) for w in (gate, up))
                sa, a = ref.swiglu(g, u, self.exp_i, self.exp_o)
                d[t, slot] = ref.from_fixed(m4.matmul64(*down, a.reshape(len(t), -1), sa), 20, 8, self.exp_d)
        here = (picks >= self.first) & (picks < self.first + self.nf + self.nr)
        return {t: eng.reduce(gates[t][here[t]], d[t][here[t]]) for t in range(tokens) if here[t].any()}

    def step(self, got):
        """What the engine delivered goes into the next layer: {token: FP32 codes}."""
        y = np.zeros_like(self.h)
        for t, v in got.items():
            y[t] = v.view(np.float32)
        size = lambda v: np.sqrt((v * v).mean(1, keepdims=True)) + 1e-30
        h = self.h / size(self.h) + 0.8 * y / size(y)
        self.h = h + 0.5 * np.roll(h, 1, 0) + 0.3 * self.r.normal(size=h.shape)

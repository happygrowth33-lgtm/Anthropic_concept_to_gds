"""A whole expert, down . Q4(SiLU(gate . x) * up . x), on one tile with swiglu_q4 in the loop, against m4.py and ref.py."""
import os

import cocotb
import m4
import numpy as np
import ref
from streams import Sink, Source, play, reset, rng

P = dict(kv.split("=") for kv in os.environ["VEC_PARAMS"].split(",") if kv)
ROWS = int(P.get("ROWS", 4))
HID, INTER = 256, 384                                       # inputs; indices between gate/up and down


def beats(w, sw):
    lanes = m4.pack_groups(w, sw)                           # 4 x beats x 64 bytes
    return [int.from_bytes(lanes[:, k].tobytes(), "little") for k in range(lanes.shape[1])]


class Weights(Source):
    """The tile returns two halves per token. Consecutive groups must leave that much room."""

    def __init__(self, dut, data, inputs, tokens):
        super().__init__(dut, "w_valid", "w_ready", (dict(w_data=b) for b in data), gap=0.2)
        self.group = (inputs // 128) * 9  # one scale beat and eight data beats per unit
        self.pause = max(0, 2 * tokens - self.group)

    def drive(self, r, now):
        # Count from the previous group's last handshake. Stalls can only increase the spacing.
        if self.sent and self.sent % self.group == 0 and now - self.last <= self.pause:
            self.valid.value = 0
            return
        super().drive(r, now)


@cocotb.test()
async def whole_experts(dut):
    r = rng(400)
    # Weights and activations have whole scales up to 448; the shifts bring gate and up to -4 .. 4
    # and the products into the range of the scale, as the host would do it for real weights.
    exp_i, exp_o = -15, 2
    await reset(dut, cfg_exp_i=exp_i, cfg_exp_o=exp_o, cfg_down=HID // 16, seg_valid=0, b_we=0, w_valid=0)
    for e in range(6):
        tok = int(r.integers(1, ROWS + 1)) if e else ROWS
        gate, up, down = ((m4.random_codes(r, (o, i)), m4.random_scales(r, (o, i // 16), 0x20, 0x68)) for o, i in ((INTER, HID), (INTER, HID), (HID, INTER)))
        x, sx = m4.random_codes(r, (tok, HID)), m4.random_scales(r, (tok, HID // 16), 0x20, 0x60)

        # The definition, matrix by matrix. No row order, no groups.
        g, u = m4.matmul64(*gate, x, sx), m4.matmul64(*up, x, sx)
        sa, a = ref.swiglu(g.reshape(tok, -1, 16), u.reshape(tok, -1, 16), exp_i, exp_o)
        y = m4.matmul64(*down, a.reshape(tok, -1), sa)

        gu = beats(*(ref.join_gate_up(p, q) for p, q in zip(gate, up)))
        load = [dict(b_row=t, b_addr=k, b_data=int(v)) for t in range(tok) for k, v in enumerate(m4.pack_x(x[t], sx[t]))]
        act = Sink(dut, "q_valid", None, ["q_tag", "q_grp", "q_row", "q_data"], tok * INTER // 16)
        out = Sink(dut, "d_valid", None, ["d_tag", "d_grp", "d_row", "d_data"], tok * HID // 32)
        await play(dut, [Source(dut, "b_we", "rst_n", load)], [], r, settle=1)
        seg = lambda tag, out_, in_, at: Source(dut, "seg_valid", "seg_ready", [dict(seg_tag=tag, seg_groups=out_ // 32, seg_units=in_ // 128, seg_tok=tok, seg_x=at)])
        await play(dut, [seg(2 * e, 2 * INTER, HID, 0), Weights(dut, gu, HID, tok)], [act], r, settle=5)
        await play(dut, [seg(2 * e + 1, HID, INTER, HID // 16), Weights(dut, beats(*down), INTER, tok)], [out], r)

        want = ref.fp4_word(sa, a)                          # (tokens, blocks)
        got = np.zeros((tok, INTER // 16), object)
        for tag, grp, row, d in act.got:
            assert tag == 2 * e
            got[row, grp] = d
        assert (got == want).all(), f"expert {e}: {(got != want).sum()} of {want.size} activation words differ"
        for tag, grp, row, d in out.got:
            s = [m4.signed(d >> 58 * k & (1 << 58) - 1, 58) for k in range(32)]
            assert tag == 2 * e + 1 and s == y[row, 32 * grp:32 * grp + 32].tolist(), f"expert {e}, token {row}, outputs {32 * grp}..: {s[:3]} instead of {y[row, 32 * grp:32 * grp + 3]}"
        used = np.bincount((a & 7).ravel(), minlength=8) / a.size
        dut._log.info(f"EXPERT {e}: {tok} tokens, {INTER} products each, codes 0..7 used {np.round(used, 3).tolist()}, gates {np.abs(g * 2.0**(exp_i - 20)).mean():.2f} on average, scales {sa.min()}..{sa.max()}")

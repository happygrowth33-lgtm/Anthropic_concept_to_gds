"""norm_rope_unit against ref.py, bit for bit; ref.py against float64 is in accuracy.py."""
import os

import cocotb
import numpy as np
import ref
from cocotb.triggers import RisingEdge
from streams import Sink, Source, play, reset, rng, save, words

P = dict(kv.split("=") for kv in os.environ["VEC_PARAMS"].split(",") if kv)
AW, GAW, FW, VW, TAG_W, POS_W, Q_LG = (int(P.get(k, v)) for k, v in (("AW", 10), ("GAW", 12), ("FW", 36), ("VW", 8), ("TAG_W", 8), ("POS_W", 20), ("Q_LG", 4)))
HIDDEN = 7168


def yarn_like(theta=10000.0, scale=43.7):
    """32 frequencies as fractions of a turn: a rotary set whose slow half is slowed down further.

    The report gives neither base nor ramp; the unit takes any set.
    """
    w = theta ** (-np.arange(32) / 32) / (2 * np.pi)
    ramp = np.clip((np.arange(32) - 8) / 12, 0, 1)
    return np.rint(w * ((1 - ramp) + ramp / scale) * 2.0**FW).astype(np.int64)


async def start(dut, freq):
    await reset(dut, cfg_exp_i=0, gw_en=0, fw_en=0, cmd_valid=0, x_valid=0, y8_ready=0, y4_ready=0)
    for i, f in enumerate(words(freq.reshape(16, 2), FW)):
        dut.fw_en.value, dut.fw_addr.value, dut.fw_data.value = 1, i, f
        await RisingEdge(dut.clk)
    dut.fw_en.value = 0


async def load_gains(dut, g):
    """All gains, (words, 8) FP16 codes."""
    for i, w in enumerate(words(g, 16)):
        dut.gw_en.value, dut.gw_addr.value, dut.gw_data.value = 1, i, w
        await RisingEdge(dut.clk)
    dut.gw_en.value = 0


class Job:
    """One command: vectors as sums (int64) or BF16 codes, and what has to come out."""

    def __init__(self, x, tag=0, bf16=False, plain=False, pos=None, e4m3=True, fp4=False, gain=0, same=False, deps=(0, 0), exp_i=0):
        self.x, self.tag, self.bf16, self.plain, self.pos = x, tag % (1 << TAG_W), bf16, plain, pos
        self.e4m3, self.fp4, self.gain, self.same, self.deps, self.exp_i = e4m3, fp4, gain, same, deps, exp_i

    def command(self):
        n, d = self.x.shape
        return dict(cmd_tag=self.tag, cmd_beats=d // 8 - 1, cmd_vecs=n - 1, cmd_bf16=int(self.bf16), cmd_plain=int(self.plain),
                    cmd_rope=int(self.pos is not None), cmd_pos=int(self.pos or 0), cmd_e4m3=int(self.e4m3), cmd_fp4=int(self.fp4),
                    cmd_gain=self.gain, cmd_gain_same=int(self.same), cmd_deps=self.deps[0] << 8 | self.deps[1])

    def expected(self, gains, freq):
        n, d = self.x.shape
        code = ref.from_bf16(self.x) if self.bf16 else ref.from_fixed(self.x, 18, 12, self.exp_i)
        beats = np.arange(n * d // 8) % (d // 8) if self.same else np.arange(n * d // 8)
        g = gains[(self.gain + beats) % len(gains)].reshape(n, d)
        cs = (None, None) if self.pos is None else ref.angles(self.pos, freq, FW)
        e, scale, q = ref.norm_rope(code, g, self.deps, self.plain, *cs)
        last = lambda k: (np.arange(n * k) % k == k - 1).astype(int)
        y8 = [(self.tag, int(b), w) for b, w in zip(last(d // 8), words(e.reshape(-1, 8), 8))] if self.e4m3 else []
        y4 = [(self.tag, int(b), int(w)) for b, w in zip(last(d // 16), ref.fp4_word(scale, q).reshape(-1))] if self.fp4 else []
        return y8, y4


async def run(dut, jobs, gains, freq, seed, gap=0.0, stall=0.0, cmd_gap=0.0, cut=0):
    r = rng(40, seed)
    want8, want4 = [], []
    for j in jobs:
        a, b = j.expected(gains, freq)
        want8 += a
        want4 += b
    beats = (dict(x_data=w) for j in jobs for w in words(j.x.reshape(-1, 8), 52))
    cs = Source(dut, "cmd_valid", "cmd_ready", (j.command() for j in jobs), cmd_gap)
    xs = Source(dut, "x_valid", "x_ready", beats, gap)
    s8 = Sink(dut, "y8_valid", "y8_ready", ["y8_tag", "y8_last", "y8_data"], len(want8), stall)
    s4 = Sink(dut, "y4_valid", "y4_ready", ["y4_tag", "y4_last", "y4_data"], len(want4), stall)
    cycles = await play(dut, [cs, xs], [s8, s4], r, cut=cut)
    if cut:
        return None
    for name, got, want in (("E4M3", s8.got, want8), ("FP4", s4.got, want4)):
        bad = [i for i in range(len(want)) if got[i] != want[i]]
        assert not bad, (f"{name}: {len(bad)} of {len(want)} words differ, first {bad[0]}: got tag {got[bad[0]][0]} last {got[bad[0]][1]} "
                         f"{got[bad[0]][2]:x}, expected {want[bad[0]][0]} {want[bad[0]][1]} {want[bad[0]][2]:x}")
    return cs, xs, s8, s4, cycles


def sums(r, shape, sigma):
    return np.clip(np.rint(r.normal(0, 1, shape) * sigma * 2**18), -2.0**51, 2.0**51 - 1).astype(np.int64)


def gains_like(r, d):
    """(1+g)*sqrt(d), g small, for the whole gain memory."""
    return ref.fp16_code((1 + r.normal(0, 0.2, (1 << GAW, 8))) * np.sqrt(d))


EPS = lambda d, eps: ref.deps_code(d * eps)


@cocotb.test()
async def one_token(dut):
    """What one token needs in one layer: queries, key/value, index queries and key, layer input; stalls everywhere."""
    r, freq = rng(41), yarn_like()
    await start(dut, freq)
    gains = gains_like(r, 256)
    await load_gains(dut, gains)
    pos = int(r.integers(1 << POS_W))
    jobs = [Job(sums(r, (24, 256), 3.0), 1, pos=pos, gain=0, deps=EPS(256, 1e-6)),
            Job(sums(r, (1, 256), 1.0), 2, pos=pos, gain=100),
            Job(sums(r, (16, 128), 2.0), 3, pos=pos, gain=200, e4m3=False, fp4=True),
            Job(sums(r, (1, 128), 2.0), 4, pos=pos, gain=300, e4m3=False, fp4=True)]
    if (1 << AW) > HIDDEN // 8 + 40:
        jobs.append(Job(sums(r, (1, HIDDEN), 40.0), 5, gain=1000, fp4=True))
    await run(dut, jobs, gains, freq, 1, gap=0.2, stall=0.2, cmd_gap=0.2)


@cocotb.test()
async def random_commands(dut):
    """Many short commands of every kind, sizes and positions mixed."""
    r, freq = rng(42), yarn_like()
    await start(dut, freq)
    gains = gains_like(r, 128)
    await load_gains(dut, gains)
    for k in range(4):
        jobs = []
        for i in range(40):
            d = 16 * int(r.integers(1, 13)) if i % 5 else 8 * int(r.integers(8, 20))
            n = int(r.integers(1, 6))
            bf, plain, rope = r.random() < 0.3, r.random() < 0.2, d >= 64 and r.random() < 0.6
            x = ref.from_float(r.normal(0, 1, (n, d)) * 2.0**r.uniform(-30, 30)) if bf else sums(r, (n, d), 2.0**r.uniform(-12, 25))
            fmt = int(r.integers(1, 4)) if d % 16 == 0 else 1
            jobs.append(Job(x, int(r.integers(256)), bf, plain, int(r.integers(1 << POS_W)) if rope else None, bool(fmt & 1), bool(fmt & 2),
                            int(r.integers((1 << GAW) - 200)), bool(r.integers(2)), EPS(d, 10.0**r.uniform(-12, 0)) if r.random() < 0.5 else (0, 0)))
        await run(dut, jobs, gains, freq, 100 + k, gap=(0, 0.4, 0, 0.1)[k], stall=(0, 0, 0.5, 0.1)[k], cmd_gap=(0, 0.3, 0, 0.7)[k])
    jobs = [Job(sums(r, (1, 64 + 8 * (i % 3)), 2.0), i, pos=int(r.integers(1 << POS_W)), gain=i) for i in range(60)]
    await run(dut, jobs, gains, freq, 110)              # the shortest vectors that are turned, a position each, back to back


@cocotb.test()
async def corners(dut):
    """Vectors of zeros, one number alone, largest and smallest sums, wide ranges inside a vector, all gains zero."""
    r, freq = rng(43), yarn_like()
    await start(dut, freq)
    gains = gains_like(r, 256)
    gains[-32:] = 0
    gains[-64:-32] ^= 0x8000
    await load_gains(dut, gains)
    big, small = (1 << 51) - 1, -(1 << 51)
    z = np.zeros((1, 256), np.int64)
    one = z.copy(); one[0, 77] = 1
    top = z + big
    low = z + small
    mix = np.where(r.random((6, 256)) < 0.5, big, r.integers(-3, 4, (6, 256)))
    wide = sums(r, (12, 256), 1.0) >> r.integers(0, 40, (12, 256))
    grow = (sums(r, (4, 256), 1.0) >> 6) << (np.arange(256) // 8)
    x = np.concatenate([z, one, top, low, mix, wide, grow, grow[:, ::-1]])
    jobs = []
    for pos in (0, 1, (1 << POS_W) - 1, None):
        for deps in ((0, 0), EPS(256, 1e-6), (254, 255)):
            jobs.append(Job(x, len(jobs), pos=pos, deps=deps, fp4=True, gain=5, same=True))
    jobs.append(Job(x, 20, pos=77, fp4=True, gain=(1 << GAW) - 32, same=True))
    jobs.append(Job(x, 21, pos=77, fp4=True, gain=(1 << GAW) - 64, same=True))
    b = ref.from_float(np.ldexp(r.normal(0, 1, (30, 128)), r.integers(-125, 126, (30, 1))))
    b[:3] = [[0x0000], [0x7F7F], [0x0080]]
    b[3] = np.where(r.random(128) < 0.5, 0x007F, 0x8001)            # subnormal BF16 numbers count as zero
    jobs += [Job(b, 30, bf16=True, fp4=True, gain=5, pos=5), Job(b, 31, bf16=True, fp4=True, plain=True, pos=99),
             Job(b, 32, bf16=True, fp4=True, plain=True)]
    full = 8 << AW                                                  # the longest vector there is: it fills the buffer
    jobs += [Job(sums(r, (2, full), 3.0), 40, fp4=True, deps=EPS(full, 1e-6)), Job(np.full((1, full), small), 41, fp4=True),
             Job(sums(r, (3, 64), 3.0), 42, pos=3, fp4=True)]
    await run(dut, jobs, gains, freq, 3)


@cocotb.test()
async def halfway(dut):
    """Plain rounding of every BF16 number near the range of E4M3: ties, subnormals, saturation."""
    r, freq = rng(44), yarn_like()
    await start(dut, freq)
    await load_gains(dut, np.zeros((1, 8), np.int64))
    x = np.arange((127 - 12) << 7, (127 + 11) << 7)
    x = np.concatenate([x, x | 0x8000])
    await run(dut, [Job(x.reshape(-1, 128), 9, bf16=True, plain=True, fp4=True)], np.zeros((1, 8), np.int64), freq, 4)


@cocotb.test()
async def moved_binary_point(dut):
    r, freq = rng(45), yarn_like()
    gains = gains_like(r, 128)
    for k, e in enumerate((-32, 31, 7)):
        await start(dut, freq)
        await load_gains(dut, gains[:64])
        dut.cfg_exp_i.value = e
        await run(dut, [Job(sums(r, (4, 128), 100.0), 1, exp_i=e, plain=k == 2, fp4=True, deps=(100, 128)) for k in range(3)], gains, freq, 50 + k)


@cocotb.test()
async def reset_in_traffic(dut):
    """Reset with vectors in the buffer, norms and angles waiting, and both outputs busy."""
    r, freq = rng(47), yarn_like()
    gains = gains_like(r, 128)
    for k in range(4):
        jobs = [Job(sums(r, (3, 128), 2.0), t, pos=int(r.integers(1 << POS_W)), fp4=True, gain=7 * t) for t in range(12)]
        await start(dut, freq)
        await load_gains(dut, gains[:128])
        await run(dut, jobs, gains, freq, 70 + k, stall=(0, 0.5, 0.95, 0.2)[k], cut=(70, 150, 200, 333)[k])
        await start(dut, freq)                          # gains stay as they are, they sit in memory
        await run(dut, jobs[::-1][:3], gains, freq, 80 + k)


@cocotb.test()
async def rates(dut):
    """Cycles per vector without stalls: query heads of one token, key/value vectors of many tokens, index vectors, layer inputs."""
    r, freq = rng(46), yarn_like()
    gains = gains_like(r, 256)
    res = {}
    cases = {"query_heads": [Job(sums(r, (min(128, 1 << VW), 256), 3.0), t, pos=1000 + t) for t in range(2)],
             "key_value": [Job(sums(r, (1, 256), 3.0), t, pos=2000 + t) for t in range(64)],
             "index_query": [Job(sums(r, (16, 128), 3.0), t, pos=3000 + t, e4m3=False, fp4=True) for t in range(16)],
             "index_key": [Job(sums(r, (1, 128), 3.0), t, pos=4000 + t, e4m3=False, fp4=True) for t in range(64)]}
    if (1 << AW) > HIDDEN // 8 + 40:
        cases["layer_input"] = [Job(sums(r, (1, HIDDEN), 3.0), t, fp4=True) for t in range(4)]
    for name, jobs in cases.items():
        await start(dut, freq)
        await load_gains(dut, gains)
        cs, xs, s8, s4, _ = await run(dut, jobs, gains, freq, 60)
        out = s8 if s8.want else s4
        n = sum(j.x.size for j in jobs)
        res[name] = dict(numbers=n, cycles_in=xs.last - xs.first + 1, cycles_out=out.last - out.first + 1,
                         first_in_to_first_out=out.first - xs.first, numbers_per_cycle=round(n / (xs.last - xs.first + 1), 3))
        dut._log.info(f"NORM {name} {res[name]}")
    assert res["query_heads"]["numbers_per_cycle"] > 7.99 or Q_LG < 4      # a shorter queue costs speed, not results
    save("norm", res)

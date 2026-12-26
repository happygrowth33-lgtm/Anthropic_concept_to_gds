"""The FP8 tile against exact integer arithmetic, bit for bit: matrix products and attention."""
import cocotb
import numpy as np
import ref
from bench import BANK_LG, NR, ROWS, YF_LG, Bench

CODES = ref.CODES
ONE = 0x38                                          # 1.0 in E4M3


def codes(rng, shape, small=False):
    """Random E4M3 codes: all of them alike, or normal numbers as in a trained layer."""
    if small:
        return ref.to_e4m3(rng.normal(0, 0.25, shape))
    return rng.choice(CODES, shape)


def random_matmul(b, bank, small=False):
    rng = b.rng
    n = int(rng.choice([1, 2, 3, int(rng.integers(4, 40)), int(rng.integers(40, 129))]))
    outs = int(rng.integers(1, max(2, 200 // n)))
    tok = int(rng.integers(1, ROWS + 1))
    psum = rng.integers(-(1 << 50), 1 << 50, (outs, tok)) if rng.random() < 0.5 else None
    b.matmul(codes(rng, (outs, n * 64), small), codes(rng, (tok, n * 64), small), bank, psum)


def random_attend(b, bank, blocks=None, tok=None):
    rng = b.rng
    n = blocks or int(rng.integers(1, 9))
    tok = tok or int(rng.integers(1, ROWS + 1))
    lens = np.where(rng.random(n) < 0.6, 16, rng.integers(0, 17, n))
    size = float(rng.choice([0.05, 0.3, 1.0, 4.0]))  # flat scores ... one token takes all
    q = ref.to_e4m3(rng.normal(0, size, (tok, 256)))
    kv = ref.to_e4m3(rng.normal(0, 1.0, (n, 16, 256)))
    b.attend(q, kv, lens, bank)


@cocotb.test()
async def matmul_first(dut):
    """Smallest cases first, no pauses anywhere."""
    b = Bench(dut, 1)
    await b.start()
    b.matmul(np.full((1, 64), ONE, np.uint8), np.full((1, 64), ONE, np.uint8))
    b.matmul(codes(b.rng, (3, 128)), codes(b.rng, (ROWS, 128)), 1)
    b.matmul(codes(b.rng, (5, 7168)), codes(b.rng, (ROWS, 7168)), 0)
    await b.run()
    dut._log.info(f"{b.check()[0]} sums exact")


@cocotb.test()
async def matmul_all_codes(dut):
    """Every pair of E4M3 numbers at every one of the 64 multipliers (254 x 254 pairs)."""
    b = Bench(dut, 2)
    await b.start()
    nc, words, seen = len(CODES), 4, None
    jobs = -(-nc // (ROWS * words))
    for i in range(jobs):
        lane = np.arange(64)
        xi = (np.arange(ROWS)[:, None, None] * words + np.arange(words)[None, :, None] + i * ROWS * words + lane) % nc
        wi = (np.arange(nc)[:, None, None] + lane * 3 + 0 * np.arange(words)[None, :, None]) % nc
        b.matmul(CODES[wi].reshape(nc, -1), CODES[xi].reshape(ROWS, -1), i & 1)
        hit = np.zeros((64, nc, nc), bool)
        for r in range(ROWS):
            for w in range(words):
                hit[lane[None], wi[:, w], xi[r, w][None]] = True
        seen = hit if seen is None else seen | hit
    assert seen.all(), "the test itself misses pairs"
    await b.run()
    dut._log.info(f"all {nc * nc} pairs at each of 64 multipliers, {b.check()[0]} sums exact")


@cocotb.test()
async def matmul_extremes(dut):
    """8,192 terms at the upper and the lower end of the format."""
    b = Bench(dut, 3)
    await b.start()
    n = 8192
    w = np.full((6, n), 0x7E, np.uint8)
    w[1] = 0xFE
    w[2] = 0x01
    w[3] = 0x81
    w[4, ::2] = 0xFE
    w[5] = b.rng.choice([0x7E, 0xFE, 0x01, 0x81, 0x00, 0x80], n)
    x = np.full((ROWS, n), 0x7E, np.uint8)
    x[1::4] = 0x01
    x[2::4] = 0x81
    x[3::4] = b.rng.choice([0x7E, 0xFE, 0x01, 0x81, 0x00], (len(x[3::4]), n))
    b.matmul(w, x)
    big = np.full((6, ROWS), (1 << 51) - 1 - (ref.matmul(w, x).max()), np.int64)
    b.matmul(w, x, 0, big, load=False)              # partial sums up to the end of the range
    await b.run()
    dut._log.info(f"{b.check()[0]} sums exact, largest {ref.matmul(w, x).max() / 2**18:.6g}")


@cocotb.test()
async def matmul_slices(dut):
    """24,576 inputs in three slices of 8,192, each fed with the sums of the one before."""
    b = Bench(dut, 4, gap=0.2, stall=0.2)
    await b.start()
    outs, n = 6, 24576
    w, x = codes(b.rng, (outs, n)), codes(b.rng, (ROWS, n))
    psum = None
    for i in range(3):
        a = slice(i * 8192, i * 8192 + 8192)
        b.matmul(w[:, a], x[:, a], i & 1, psum)
        await b.run()                               # what comes out is what goes in next
        psum = np.zeros((outs, ROWS), np.int64)
        for p, got in enumerate(b.y_got):
            for last, tag, o, r, v in got[-outs * min(ROWS, NR):]:
                psum[o, NR * p + r] = v
    b.check()
    assert (psum == ref.matmul(w, x)).all()
    dut._log.info(f"{outs * ROWS} sums over {n} inputs exact")


@cocotb.test()
async def matmul_random(dut):
    """Any size, any number of rows, partial sums, pauses and back-pressure on every port."""
    for seed in range(3):
        b = Bench(dut, 50 + seed, gap=[0.0, 0.3, 0.6][seed], stall=[0.0, 0.4, 0.75][seed],
                  lat=(5, 300), kgap=[0.0, 0.2, 0.5][seed], mix=bool(seed & 1))
        await b.start()
        for i in range(14):
            random_matmul(b, int(b.rng.integers(2)), bool(i & 1))
        await b.run()
        dut._log.info(f"{b.check()[0]} sums exact in {b.cycle} cycles")


@cocotb.test()
async def matmul_tiny_jobs(dut):
    """Jobs of one or two sums, faster than their results can leave."""
    b = Bench(dut, 60, stall=0.8, lat=(3, 3))
    await b.start()
    x = codes(b.rng, (ROWS, 128))
    for i in range(60):
        n, tok = int(b.rng.integers(1, 3)), int(b.rng.integers(1, 3))
        b.matmul(codes(b.rng, (int(b.rng.integers(1, 3)), n * 64)), x[:tok, :n * 64], i // 30, load=False)
        if i % 30 == 0:                             # operands of the next 30 jobs, before the first of them
            b.prog.insert(-1, ("load", b.words(i // 30, x)))
    await b.run()
    dut._log.info(f"{b.check()[0]} sums exact in {b.cycle} cycles")


@cocotb.test()
async def matmul_full_rate(dut):
    """No cycle is lost between outputs if the sums can leave and a product is long enough. Two things set the
    least length: a port gives away one sum per cycle, so an output needs as many beats as the port has rows. And
    an output keeps its places in the result FIFO from its last beat until its last sum has left: 15 cycles, one
    for each row and one for each column of 16 rows. With 128 rows and room for two outputs that makes 76 beats
    (4,864 inputs). The shortest product of MiniMax M4 has 80."""
    port = min(ROWS, NR)
    least = max(port, -(-(15 + ROWS + ROWS // 16) // ((1 << YF_LG) // port)))
    for beats in sorted({least, max(least, 40), 80}):
        b = Bench(dut, 64, lat=(20, 60))
        await b.start()
        b.matmul(codes(b.rng, (16, beats * 64)), codes(b.rng, (ROWS, beats * 64)))
        await b.run()
        b.check()
        n, span = int(dut.n_beat.value), int(dut.c_last.value) - int(dut.c_first.value) + 1
        dut._log.info(f"{beats} beats per output: {n} beats in {span} cycles")
        assert n == span == 16 * beats


@cocotb.test()
async def matmul_change_of_rows(dut):
    """Outputs of one to three rows fill the result FIFO while nothing leaves; right behind them come outputs
    of all rows. The room for these must not be counted twice, whatever is still on its way."""
    n = 0
    for few in (1, 2, 3):
        for outs in range(((1 << YF_LG) - NR) // few - 2, ((1 << YF_LG) - NR) // few + 5):
            b = Bench(dut, 65, lat=(3, 3), hold=600)
            await b.start()
            x = codes(b.rng, (ROWS, 64))
            b.load(0, x)
            long = np.concatenate([x[:1], codes(b.rng, (1, 127 * 64))], 1)
            b.matmul(codes(b.rng, (1, 128 * 64)), long)             # gives the memory time to deliver what follows
            b.matmul(codes(b.rng, (max(outs, 1), 64)), x[:few], load=False)
            b.matmul(codes(b.rng, (3, 64)), x, load=False)
            await b.run()
            n += b.check()[0]
    dut._log.info(f"{n} sums exact")


@cocotb.test()
async def reset_in_the_middle(dut):
    """A reset at any moment; what comes after it must be exact again."""
    rng = np.random.default_rng(70)
    for seed in range(6):
        b = Bench(dut, 70 + seed, gap=0.1, stall=0.3, lat=(3, 100))
        await b.start()
        for i in range(8):
            (random_attend if rng.random() < 0.5 else random_matmul)(b, i & 1)
        if seed < 5:
            await b.run(cycles=int(rng.integers(50, 1500)))
        else:
            await b.run()
            dut._log.info("%d sums and %d quotients exact after five interrupted runs" % b.check())


@cocotb.test()
async def attention_first(dut):
    b = Bench(dut, 6)
    await b.start()
    random_attend(b, 0, blocks=1, tok=1)
    random_attend(b, 1, blocks=1)
    random_attend(b, 0, blocks=2)
    random_attend(b, 0, blocks=5, tok=ROWS)
    await b.run()
    dut._log.info(f"{b.check()[1]} quotients exact")


def scores_block(rng, s):
    """A block whose token t has the score s[t] with every query of scores_query: key = s in one number."""
    kv = ref.to_e4m3(rng.normal(0, 1.0, (16, 256)))
    kv[:, :64] = 0
    kv[:, 0] = ref.to_e4m3(np.asarray(s, float))
    return kv


@cocotb.test()
async def attention_references(dut):
    """The reference rises in every block, by little or by more than the sums are wide; it stays;
    it falls; one token dominates; all are alike."""
    b = Bench(dut, 7, c=1 << 15, k=21)              # q = 1: s = score * 2**12, so the reference is floor(score)
    await b.start()
    rng = b.rng
    q = np.zeros((ROWS, 256), np.uint8)
    q[:, 0] = [ref.to_e4m3(2.0 ** (r % 4)) for r in range(ROWS)]        # scores times 1, 2, 4, 8
    q[ROWS // 2:, 64:] = codes(rng, (ROWS - ROWS // 2, 192), True)      # and some disturbance
    ramps = [np.linspace(-30, 30, 16 * 16), np.linspace(-448, 448, 9 * 16), np.linspace(30, -30, 6 * 16),
             np.repeat([-448, -300, -100, 0, 50, 448], 16), np.full(5 * 16, 3.0),
             np.r_[np.full(40, -2.0), 5.0, np.full(39, -2.0)], np.r_[448.0, np.full(47, -448.0)],
             np.arange(64) % 2 * 0.25, np.r_[np.full(16, -448.0), np.full(16, -447.0)]]
    for i, s in enumerate(ramps):
        blocks = [scores_block(rng, s[j:j + 16]) for j in range(0, len(s), 16)]
        _, h = b.attend(q, np.array(blocks), [16] * len(blocks), i & 1)
        rises = [d for d, _ in h.log]
        dut._log.info(f"case {i}: rises {min(rises)}..{max(rises)}")
    await b.run()
    dut._log.info(f"{b.check()[1]} quotients exact")


@cocotb.test()
async def attention_masks(dut):
    """Lengths 0..16 in every place: nothing at all, a late start, holes, short last block."""
    b = Bench(dut, 8, stall=0.2, lat=(5, 200), kgap=0.2)
    await b.start()
    rng = b.rng
    q = codes(rng, (ROWS, 256), True)
    for i, lens in enumerate([[0], [0, 0, 0], [0, 0, 5, 16], [1], [16, 0, 0, 16], list(range(17)), list(range(16, -1, -1)), [16, 16, 7]]):
        kv = ref.to_e4m3(rng.normal(0, 1.0, (len(lens), 16, 256)))
        for n, blk in zip(lens, kv):
            blk[n:, :] = 0x7E                       # what is masked would win if it counted
        o, _ = b.attend(q, kv, lens, i & 1)
        assert (o == 0).all() == (max(lens) == 0)
    await b.run()
    dut._log.info(f"{b.check()[1]} quotients exact")


@cocotb.test()
async def attention_largest(dut):
    """128 full blocks with every probability rounded up to 256 and every value at 448: the widest sums."""
    b = Bench(dut, 9, c=1 << 15, k=21)
    await b.start()
    q = np.zeros((ROWS, 256), np.uint8)
    q[:, 0] = ONE
    kv = np.full((128, 16, 256), 0x7E, np.uint8)
    kv[:, :, :64] = 0
    kv[:, :, 0], kv[:, :, 1] = ref.to_e4m3(0.9375), ref.to_e4m3(0.03125)
    q[:, 1] = ONE                                   # score 0.96875 > log2(31/16) = 0.954
    kv[:, :, 160:] = 0xFE
    o, h = b.attend(q, kv, [16] * 128)
    assert all((p == 0x78).all() for _, p in h.log) and h.den.max() == 1 << 28 and abs(h.acc).max() == 14 << 42
    await b.run()
    dut._log.info(f"{b.check()[1]} quotients exact, den {h.den.max()}, |acc| {abs(h.acc).max()}")


@cocotb.test()
async def attention_random(dut):
    """Late and mixed up memory data, pauses, back-pressure, both banks, any number of rows."""
    for seed in range(4):
        b = Bench(dut, 100 + seed, gap=[0, 0.3, 0.6, 0.0][seed], stall=[0, 0.4, 0.75, 0.9][seed], lat=[(3, 3), (5, 400), (50, 900), (3, 60)][seed],
                  kgap=[0, 0.2, 0.7, 0.0][seed], mix=bool(seed & 1), c=int([47274, 65535, 40000, 32768][seed]), k=[25, 24, 26, 20][seed])
        await b.start()
        for i in range(8):
            random_attend(b, int(b.rng.integers(2)) if seed else i & 1)
        await b.run()
        dut._log.info(f"{b.check()[1]} quotients exact in {b.cycle} cycles")


@cocotb.test()
async def attention_same_query(dut):
    """The same query against several lists: a job waits until the sums of the one before have left the bank."""
    for seed in range(2):
        b = Bench(dut, 150 + seed, stall=[0, 0.7][seed], lat=(3, 40))
        await b.start()
        rng = b.rng
        q = [codes(rng, (ROWS, 256), True) for _ in range(2)]
        for i in range(8):
            n = int(rng.integers(1, 5))
            bank = i >> 1 & 1
            b.attend(q[bank], ref.to_e4m3(rng.normal(0, 1.0, (n, 16, 256))), rng.integers(1, 17, n), bank, load=i < 4 and not i & 1)
        await b.run()
        dut._log.info(f"{b.check()[1]} quotients exact in {b.cycle} cycles")


@cocotb.test()
async def loads_meet_sums(dut):
    """Operands arrive while the rows write the running sums of the other bank through the same wires:
    a whole bank in any order; then a query whose last word comes late, at every moment around the value
    pass behind which its job is the next: the word is held back, and the job has to wait for it."""
    b = Bench(dut, 160, lat=(3, 3))
    await b.start()
    rng, n = b.rng, 64 << BANK_LG
    for bank in (0, 1):
        random_attend(b, bank, blocks=10, tok=ROWS)
        x = codes(rng, (ROWS, n))
        b.load(bank ^ 1, x, mix=True)
        b.matmul(codes(rng, (2, n)), x, bank ^ 1, load=False)
    early = 4 * ROWS > 128                              # a query takes longer to load than the first job runs:
    for i in range(24):                                 # then all its words but the last come before that job
        b.idle()
        at = len(b.prog)
        random_attend(b, i & 1, blocks=2, tok=ROWS)     # K0 K1 V0 V1, V0 from cycle 150 on
        q = codes(rng, (ROWS, 256), True)
        b.load(~i & 1, q, mix=True, late=140 - (0 if early else 4 * ROWS) + 2 * i)
        if early:
            b.prog.insert(at, b.prog.pop(-3))
        b.attend(q, ref.to_e4m3(rng.normal(0, 1.0, (1, 16, 256))), [16], ~i & 1, load=False)    # K between V0 and V1
    await b.run()
    dut._log.info("%d sums and %d quotients exact" % b.check())


@cocotb.test()
async def attention_long(dut):
    """Two jobs of 128 blocks without a pause: every cycle between the first and the last beat is used."""
    b = Bench(dut, 11, lat=(100, 180))
    await b.start()
    for i in range(2):
        random_attend(b, i, blocks=128, tok=ROWS)
    await b.run()
    n = b.check()[1]
    beats, span = int(dut.n_beat.value), int(dut.c_last.value) - int(dut.c_first.value) + 1
    dut._log.info(f"{n} quotients exact, {beats} beats in {span} cycles = {beats / span:.2%}")
    assert beats == 2 * 128 * 112 and beats == span


@cocotb.test()
async def mixed_jobs(dut):
    """Matrix products and attention in any order, on both banks, sometimes the same operands twice."""
    for seed in range(4):
        b = Bench(dut, 200 + seed, gap=[0, 0.3, 0.1, 0.5][seed], stall=[0, 0.3, 0.6, 0.1][seed], lat=[(3, 3), (5, 300), (3, 600), (20, 40)][seed],
                  kgap=[0, 0.1, 0.4, 0.0][seed], mix=bool(seed & 1))
        await b.start()
        for i in range(16):
            bank = int(b.rng.integers(2)) if seed else i & 1
            if b.rng.random() < 0.5:
                random_attend(b, bank)
            elif b.rng.random() < 0.7:
                random_matmul(b, bank, True)
            else:                                   # one set of activations for two matrices
                n = int(b.rng.integers(1, 20))
                x = codes(b.rng, (ROWS, n * 64))
                b.matmul(codes(b.rng, (4, n * 64)), x, bank)
                b.matmul(codes(b.rng, (7, n * 64)), x, bank, load=False)
        await b.run()
        ny, no = b.check()
        dut._log.info(f"{ny} sums and {no} quotients exact in {b.cycle} cycles")

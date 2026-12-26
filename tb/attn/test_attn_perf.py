"""The tile in the size of the product, every job as MiniMax M4 needs it, at full rate and still bit for bit.

Writes results/attn_performance.json. "measured" comes from the counters of the simulation (cycles between
the first and the last beat into row 0, beats, blocks read). "calculated" scales the shortened matrix products
to their full number of outputs and divides the work of a layer by what a tile does.

  TESTCASE=attention python tb/attn/run.py perf ROWS=128         two query tokens, 128 blocks each
  TESTCASE=projections_7168 ...  projection_5120 ...  projection_24576 python tb/attn/run.py perf ROWS=128
  TESTCASE=job_switches python tb/attn/run.py perf ROWS=128      cycles lost between jobs
  TESTCASE=memory_latency python tb/attn/run.py perf ROWS=8      few rows change nothing for the sequencer
  TESTCASE=index_pooling python tb/attn/run.py perf ROWS=8       equation (4) of M4, one row per window
  python tb/attn/run.py perf ROWS=128 BANK_LG=6                  all of it with the operand memory of the layouts, half as large

With BANK_LG=6 a matrix product with more than 4,096 inputs takes both banks, so the next operands can only be loaded when it is over.
Those runs stand apart, under "measured_with_half_the_operand_ram", and "calculated" does not use them.
"""
import json
import os
from pathlib import Path

import cocotb
import numpy as np
import ref
from bench import BANK_LG, ROWS, Bench

LAT = (100, 180)                                    # cycles from a block's request to its first word
REQUESTS, QTOK = 128, 8                             # tokens per step: 1 + 7 drafted for every request
LAYER_MS = 1.94                                     # one layer of routed experts from four flash stacks
GHZ = 1.0                                           # assumed clock
MATS = {"W_Q": (7168, 32768), "W_KV": (7168, 256), "index_2048": (7168, 2048), "index_128": (7168, 128),     # M4, sections 2.1 and 4.2
        "W_O": (24576, 7168), "shared_up_and_gate": (7168, 2 * 5120), "shared_down": (5120, 7168)}           # inputs, outputs
SHARED = ("shared_up_and_gate", "shared_down")
SLICE = 8192                                        # inputs in one go
LOADS = {"x for W_Q, W_KV and the index": 7168, "W_O": 24576, "shared_up_and_gate": 7168, "shared_down": 5120}   # operands of 128 tokens
OUT = Path(os.environ["RESULTS"]) / "attn_performance.json"


def note(part, value):
    d = json.loads(OUT.read_text()) if OUT.exists() else {}
    d.setdefault("measured" if BANK_LG > 6 else "measured_with_half_the_operand_ram", {})[part] = value
    d["command"] = "TESTCASE=<part> python tb/attn/run.py perf ROWS=<rows of the part>"
    if BANK_LG > 6:
        calculate(d)
    OUT.write_text(json.dumps(d, indent=1) + "\n")


def calculate(d):
    m = d["measured"]
    if "attention" not in m or any(k not in m for k in MATS):
        return
    per_tok = {"attention": m["attention"]["cycles_per_job"]}
    hbm = {"attention": 128 * 4096}
    for k, (n, outs) in MATS.items():
        per_tok[k] = m[k]["cycles_per_output"] * outs / m[k]["rows"]
        hbm[k] = n * outs / m[k]["rows"]
    path = {k: v for k, v in per_tok.items() if k not in SHARED}
    tok = REQUESTS * QTOK
    load = {k: n // 64 * 128 for k, n in LOADS.items()}
    c = {"assumed_clock_ghz": GHZ, "cycles_per_token_and_layer": per_tok,
         "cycles_attention_path": sum(path.values()), "cycles_with_shared_expert": sum(per_tok.values()),
         "hbm_bytes_per_token_and_layer_one_tile_alone": hbm,
         "tiles_that_take_the_same_weights": tok // 128,   # each weight is read once per layer: 1,024 tokens in rows of 128
         "weight_bytes_per_layer_read_once": sum(n * o for n, o in MATS.values()),
         "macs_per_token_and_layer_attention_path": sum(n * o for k, (n, o) in MATS.items() if k not in SHARED) + 128 * 2048 * 448,
         "macs_per_token_and_layer_shared_expert": sum(n * o for k, (n, o) in MATS.items() if k in SHARED),
         "half_operand_ram": {"cycles_to_load_operands_of_128_tokens": load,
                              "share_of_all_cycles_if_none_of_it_overlaps": round(sum(load.values()) / 128 / sum(per_tok.values()), 4)},
         "tiles_for_1024_tokens_per_layer": {}}
    if "job_switches" in m:                         # 128 tokens of a layer: four matrices, 128 queries, W_O, shared expert
        lost, n_o = m["job_switches"]["cycles_lost"], -(-MATS["W_O"][0] // SLICE)
        switches = {"matrix to matrix": 4 - 1 + n_o - 1 + 1, "matrix to attention": 1, "attention to matrix": 1}
        idle = sum(n * lost[k] for k, n in switches.items()) / 128
        c["share_of_peak_over_a_layer_with_shared_expert"] = round(
            (c["macs_per_token_and_layer_attention_path"] + c["macs_per_token_and_layer_shared_expert"]) / 64 / 128 / (sum(per_tok.values()) + idle), 5)
    if "index_pooling" in m:                        # one window per four new tokens
        c["share_of_index_pooling_in_the_attention_path"] = round(m["index_pooling"]["cycles_per_window"] / 4 / sum(path.values()), 6)
    kv, w_path = tok * 128 * 4096, sum(n * o for k, (n, o) in MATS.items() if k not in SHARED)
    for f in (0.2, 0.3, 1.0):
        budget = f * LAYER_MS * 1e6 * GHZ           # cycles
        c["tiles_for_1024_tokens_per_layer"][f"{f:.0%} of {LAYER_MS} ms"] = {
            "attention_path": round(tok * sum(path.values()) / budget, 1),
            "with_shared_expert": round(tok * sum(per_tok.values()) / budget, 1),
            "hbm_tb_per_s_attention_path": round((kv + w_path) / (f * LAYER_MS * 1e-3) / 1e12, 2),
            "hbm_tb_per_s_with_shared_expert": round((kv + sum(n * o for n, o in MATS.values())) / (f * LAYER_MS * 1e-3) / 1e12, 2)}
    d["calculated"] = c


@cocotb.test()
async def attention(dut):
    """Two query tokens with all their heads, 2,048 selected cache tokens each."""
    b = Bench(dut, 1, lat=LAT)
    await b.start()
    rng, jobs, blocks = b.rng, 2, 128
    for i in range(jobs):
        q = ref.to_e4m3(rng.normal(0, 0.3, (ROWS, 256)))
        kv = ref.to_e4m3(rng.normal(0, 1.0, (blocks, 16, 256)))
        lens = np.where(rng.random(blocks) < 0.9, 16, rng.integers(0, 17, blocks))
        b.attend(q, kv, lens, i & 1)
    await b.run()
    n = b.check()[1]
    beats, first, last = (int(s.value) for s in (dut.n_beat, dut.c_first, dut.c_last))
    span = last - first + 1
    note("attention", dict(rows=ROWS, memory_latency_cycles=LAT, jobs=jobs, blocks_per_job=blocks, beats=beats, cycles=span, multipliers_busy=beats / span,
                           cycles_per_job=span / jobs, kv_blocks_read=b.reads, results_exact=n))
    dut._log.info(f"{n} quotients exact, {beats} beats in {span} cycles, multipliers busy {beats / span:.2%}")
    assert beats / span > 0.98


def operands(n):
    return np.random.default_rng([20261224, n]).choice(ref.CODES, (ROWS, n))


async def projection(dut, name, load=True, outs=40):
    """The first outputs of a matrix for 128 tokens. Of a matrix with more inputs than fit in one go the first
    two slices: their operands lie in the two banks before the start, as they do in the full length, where a
    slice takes 50 times as long as loading the next one."""
    n = MATS[name][0]
    slices = [slice(a, min(a + SLICE, n)) for a in range(0, n, SLICE)]
    run = slices[:2]
    if BANK_LG == 6 and len(run) > 1:               # one slice fills both banks: the second one runs by itself
        return await one_by_one(dut, name, n, slices, outs)
    b = Bench(dut, 2, lat=LAT)
    await b.start()
    x = operands(n)
    w = b.rng.choice(ref.CODES, (outs, n))
    if load:                                        # else they are still there from the matrix before
        for i, a in enumerate(run):
            b.load(i, x[:, a])
    psum = None
    for i, a in enumerate(run):
        b.matmul(w[:, a], x[:, a], i, psum, load=False)
        psum = ref.matmul(w[:, :a.stop], x[:, :a.stop])
    await b.run(400000)
    exact = b.check()[0]
    beats, first, last = (int(s.value) for s in (dut.n_beat, dut.c_first, dut.c_last))
    span = last - first + 1
    note(name, dict(rows=ROWS, memory_latency_cycles=LAT, inputs=n, slices=len(slices), slices_simulated=len(run), outputs_simulated=outs,
                    beats=beats, cycles=span, multipliers_busy=beats / span, cycles_per_output=span / outs / len(run) * len(slices),
                    blocks_read=b.reads, results_exact=exact))
    dut._log.info(f"{name}: {exact} sums exact, {beats} beats in {span} cycles, multipliers busy {beats / span:.2%}")
    assert beats == span, "a cycle is lost"


async def one_by_one(dut, name, n, slices, outs):
    """The first two slices, each alone; the second one adds the sums of the first. The memory answers after LAT[0] to LAT[1] cycles and a block
    lasts 64 beats: at the start of a job the second block can be missing for the rest. A job in its full length has this once."""
    x, w, psum, beats, span, reads, exact, start = operands(n), np.random.default_rng([20261224, 2]).choice(ref.CODES, (outs, n)), None, 0, 0, 0, 0, []
    for a in slices[:2]:
        b = Bench(dut, 2, lat=LAT)
        await b.start()
        b.matmul(w[:, a], x[:, a], 0, psum)
        psum = ref.matmul(w[:, :a.stop], x[:, :a.stop])
        await b.run(400000)
        exact, reads = exact + b.check()[0], reads + b.reads
        was, first, last = (int(s.value) for s in (dut.n_beat, dut.c_first, dut.c_last))
        lost = last - first + 1 - was
        assert lost <= LAT[1] - LAT[0] - 64, f"{lost} cycles are lost"
        beats, span, start = beats + was, span + was, start + [lost]
    note(name, dict(rows=ROWS, memory_latency_cycles=LAT, inputs=n, slices=len(slices), slices_simulated=2, outputs_simulated=outs, beats=beats, cycles=span, multipliers_busy=beats / span,
                    cycles_per_output=span / outs / 2 * len(slices), cycles_lost_at_the_start=start, cycles_to_load_a_slice=ROWS * SLICE // 64,
                    blocks_read=reads, results_exact=exact))
    dut._log.info(f"{name}: {exact} sums exact, {beats} beats without a gap but for {start} cycles at the start of each slice")


@cocotb.test()
async def projections_7168(dut):
    """All matrices that take the 7,168 numbers of a layer's input, one after another with the same operands."""
    for i, name in enumerate(("W_Q", "W_KV", "index_2048", "index_128", "shared_up_and_gate")):
        await projection(dut, name, load=i == 0)


@cocotb.test()
async def projection_5120(dut):
    await projection(dut, "shared_down")


@cocotb.test()
async def projection_24576(dut):
    await projection(dut, "W_O", outs=16)


@cocotb.test()
async def job_switches(dut):
    """Another kind of job follows at once, its operands wait in the other bank. With half the operand RAM the matrix fills both
    banks: the operands of the next job come when it is over, one word per cycle, and this time is counted with the rest."""
    x, q, outs, half, exact = operands(7168), operands(256), 3, BANK_LG == 6, 0
    res, load = {}, {"matrix": ROWS * 7168 // 64, "attention": ROWS * 256 // 64}
    for name in ("matrix to matrix", "matrix to attention", "attention to matrix"):
        b = Bench(dut, 4, lat=LAT)
        await b.start()
        if not res and not half:
            b.load(0, x)
            b.load(1, q)
        kinds = name.split(" to ")
        for i, kind in enumerate(kinds):
            fresh = half and (i == 0 or kind != kinds[i - 1])
            if kind == "matrix":
                b.matmul(b.rng.choice(ref.CODES, (outs, 7168)), x, 0, load=fresh)
            else:
                b.attend(q, b.rng.choice(ref.CODES, (4, 16, 256)), [16] * 4, 1, load=fresh)
        await b.run()
        exact += sum(b.check())
        beats, first, last = (int(s.value) for s in (dut.n_beat, dut.c_first, dut.c_last))
        res[name] = last - first + 1 - beats
    note("job_switches", dict(rows=ROWS, memory_latency_cycles=LAT, cycles_lost=res, results_exact=exact))
    dut._log.info(f"cycles lost: {res}")
    for name, lost in res.items():
        first, then = name.split(" to ")
        most = 100
        if half and first != then:                  # what is new has to be loaded; the bank of an attention job is free when its quotients have left, 48 words per row
            most += load[then] + 2 * ROWS + (48 * ROWS if first == "attention" else 0)
        assert lost < most, f"{name}: {lost} cycles lost, at most {most} were expected"


@cocotb.test()
async def index_pooling(dut):
    """Equation (4) of M4 on the tile as it is: four neighbouring index keys of 128 numbers become one, weighted by a
    softmax with a learned query. A window is an attention job of one row and one block of length 4. The keys lie in
    numbers 64..191, where the value begins; the query is multiplied by sqrt(2), as scores are divided by sqrt(256) here."""
    b = Bench(dut, 5, lat=LAT)
    await b.start()
    n = 64
    query, keys = b.rng.normal(0, 1, 128), b.rng.normal(0, 1, (n, 4, 128))
    q, kv = np.zeros((1, 256)), np.zeros((n, 16, 256))
    q[0, 64:192], kv[:, :4, 64:192] = query * 2 ** 0.5, keys
    q, kv = ref.to_e4m3(q), ref.to_e4m3(kv)
    out = [b.attend(q, kv[i:i + 1], [4], i & 1, load=i < 2)[0] for i in range(n)]       # the query stays in both banks
    await b.run()
    exact = b.check()[1]
    beats, first, last = (int(s.value) for s in (dut.n_beat, dut.c_first, dut.c_last))
    span = last - first + 1
    w = keys @ query / 128 ** 0.5
    w = np.exp(w - w.max(1, keepdims=True))
    want = np.einsum("nt,ntd->nd", w, keys) / w.sum(1, keepdims=True)
    err = np.linalg.norm(ref.bf16_float(np.concatenate(out))[:, :128] - want, axis=1) / np.linalg.norm(want, axis=1)
    note("index_pooling", dict(rows=ROWS, memory_latency_cycles=LAT, windows=n, cycles_per_window=span / n, results_exact=exact,
                               error_against_float64_median=float(np.median(err)), error_against_float64_largest=float(err.max())))
    dut._log.info(f"{n} windows in {span} cycles, {exact} numbers exact, error against float64 {np.median(err):.2%}, at most {err.max():.2%}")
    assert err.max() < 0.1


@cocotb.test()
async def memory_latency(dut):
    """How much latency the buffer of eight blocks hides."""
    res, exact = {"attention": {}, "matrix product": {}}, 0
    for lat in range(100, 1001, 100):
        for kind in res:
            b = Bench(dut, 3, lat=(lat, lat))
            await b.start()
            if kind == "attention":
                b.attend(b.rng.choice(ref.CODES, (ROWS, 256)), b.rng.choice(ref.CODES, (48, 16, 256)), [16] * 48)
            else:
                b.matmul(b.rng.choice(ref.CODES, (27, 7168)), b.rng.choice(ref.CODES, (ROWS, 7168)))
            await b.run()
            exact += sum(b.check())
            beats, first, last = (int(s.value) for s in (dut.n_beat, dut.c_first, dut.c_last))
            res[kind][lat] = round(beats / (last - first + 1), 4)
    note("multipliers_busy_against_memory_latency", dict(rows=ROWS, **res, results_exact=exact))
    dut._log.info(f"{res}")

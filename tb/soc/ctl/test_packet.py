"""Tests of the packet interface of the controller against models of the mesh, of the nodes and of the HBM (bench.py, tb_ctl.sv). Offsets from docs/design/ctl.md, rules from docs/design/soc.md 5 and 6.1."""
import os

import cocotb
from cocotb.triggers import RisingEdge, Timer

import check_isa
import packet_map
from bench import Bench, WORK
from frame_map import CNT, HBM, NODE, PKT, RAM
from packet_map import AHEAD, ERR, EXTRA, PLACES, ROOMQ, RX, SEND, STATE, SYNC, TAKE, TX, WATCH, WINDOW, XM, YM, PacketMap, legal, targets
from packets import ADDR, CTL, ENGINES, KIND, NODES, PORTS, QUEUES, TILES, VECS, Pkt, put, to
from puppet import Puppet
from test_frame import ALL_IRQ, asm, boot, settle

KINDS = {v: k for k, v in KIND.items()}
RX_HEAD, RX_COUNT = PKT + 0xC8, PKT + 0xCC


def sends(xm, ym, far, kind, addr):
    return [("sw", XM, xm | far << 31), ("sw", YM, ym), ("sw", SEND, kind << 28 | addr)]


async def idle(b, limit=20000):
    """Nothing on its way any more."""
    await b.until(lambda: int(b.d.ak_n.value) == 0 and int(b.d.in_n.value) == b.given and not int(b.d.si_valid.value), limit, 20, "quiet network")
    await b.cycles(4)


def free(b, x, y, q):
    return QUEUES[x, y][q] - int(b.d.used[y][x][q].value)


def pushes(b, start, kinds=("REC", "ADD", "REG", "HWQ")):
    return [p for _, p in b.out[start:] if KINDS.get(p.kind) in kinds]


async def places_now(p):
    """Nodes that owe places."""
    out = {}
    for x, y in QUEUES:
        v = await p.rd(PLACES + 4 * (y << 4 | x))
        want = sum(n << 8 * q for q, n in QUEUES[x, y].items())
        if v != want: out[x, y] = hex(v)
    return out


@cocotb.test()
async def masks(dut):
    """SEND with masks and kinds of every sort, also impossible ones: exactly the allowed packets leave, bit by bit as written; the others end with a fault and leave nothing."""
    b = Bench(dut)
    p = Puppet(b)
    n = {"sent": 0, "refused": 0}
    for die in (0, 1):
        await p.start(die=die)
        dut.si_p.value = 200
        dut.ack_lo.value, dut.ack_hi.value = 1, 20
        seen = len(b.out)
        for _ in range(220):
            c = b.r.randrange(12)
            far, q = 0, 0
            if c == 0: t = [b.r.choice(TILES)]
            elif c == 1: t = VECS
            elif c == 2: t, q = b.r.choice([[ENGINES[0]], [ENGINES[1]], ENGINES]), b.r.randrange(4)
            elif c == 3: t = b.r.choice([TILES, [x for x in TILES if x[1] < 5], [x for x in TILES if x[0] < 5]])
            elif c == 4: t = [b.r.choice(NODES)]
            elif c == 5: t, far = [CTL], b.r.randrange(2)
            elif c == 6: t, q = [b.r.choice(TILES + VECS)], b.r.randrange(8)
            elif c == 7: t = [b.r.choice(list(PORTS))]
            else: t = []
            xm, ym = to(*t)
            if c == 8: xm, ym = b.r.getrandbits(10), b.r.getrandbits(17)
            elif c == 9: xm, ym = b.r.choice([(0, 0x1E), (0x1E, 0), (0x3FF, 0x40), (0x1FF, 0x40), (0x201, 0x40), (2, 0x2000), (2, 0x10000), (0x1FE, 0x1FFF), (1, 0x1FFF), (1, 0x150)])
            elif c == 10: xm, ym, far = *to(b.r.choice(NODES)), 1
            elif c == 11: xm, ym = 1 << b.r.randrange(10), 1 << b.r.randrange(13)
            kind = b.r.choice([3, 3, 3, 1, 4, 5, b.r.randrange(16)])
            addr = {3: q, 1: b.r.getrandbits(14), 4: b.r.choice([1, 1, 1, 0, 2, 3]) << 18 | b.r.getrandbits(18) | b.r.getrandbits(5) << 20, 5: b.r.getrandbits(25)}.get(kind, b.r.getrandbits(25))
            words = [b.r.getrandbits(32) for _ in range(18)]
            ok = legal(kind, addr, xm, ym, far)
            r = await p.run([("sw", TX + 4 * i, w) for i, w in enumerate(words)] + sends(xm, ym, far, kind, addr) + [("lw", TX, 0)])
            assert (r[-2][1] == 0) == ok, f"kind {kind} addr {addr:x} masks {xm:03x} {ym:05x} far {far}: fault {r[-2][1]} after {r[-2][2]} cycles, expected {'none' if ok else 'one'}; places {await places_now(p)}"
            await b.until(lambda: not int(dut.si_valid.value), 500, 3)
            new = pushes(b, seen, KIND)
            if ok:
                data, extra = sum(w << 32 * i for i, w in enumerate(words[:16])), words[16] | words[17] << 32
                assert len(new) == 1, new
                g = new[0]
                if kind == 5:
                    assert g.x("quarter") == extra & 3
                    extra = g.extra
                assert g.key() == Pkt(kind, xm, ym, addr, extra, data, far).key(), (g, "expected", Pkt(kind, xm, ym, addr, extra, data, far))
            else: assert not new, f"{new} although refused"
            n["sent" if ok else "refused"] += 1
            seen = len(b.out)
        for x, y in [(x, y) for x in range(10) for y in range(17) if (x, y) not in NODES]:
            for kind, addr in ((1, 5), (4, 1 << 18 | 8)):
                r = await p.run(sends(1 << x, 1 << y, 0, kind, addr))
                await b.cycles(3)
                assert r[-1][1] and len(b.out) == seen and not int(dut.si_valid.value), f"kind {kind} for node ({x}, {y}), which does not exist, was not refused"
                n["refused"] += 1
        await idle(b)
        b.check()
    dut._log.info(f"NUMBER masks: {n['sent']} packets sent as written, {n['refused']} refused")


@cocotb.test()
async def places(dut):
    """Records faster than the nodes take them: none leaves without a place at every target (counted by tb_ctl.sv), all arrive in their order; the registers of the places are right when everything is quiet."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    total, blocked = 0, 0
    for lo, hi, ready in ((1, 1, 256), (10, 100, 256), (300, 900, 60), (1, 400, 256), (50, 60, 8)):
        dut.ack_lo.value, dut.ack_hi.value, dut.si_p.value = lo, hi, ready
        cmds, want = [], []
        for k in range(120):
            t, q = b.r.choice([(TILES, 0), ([b.r.choice(TILES[:4])], 0), (VECS, 0), ([(1, 6)], 0), (ENGINES, b.r.randrange(3)), ([(0, 4)], b.r.randrange(3)), ([(0, 8)], 2)])
            xm, ym = to(*t)
            cmds += [("sw", TX, total + k)] + sends(xm, ym, 0, 3, q)
            want.append((xm, ym, q, total + k))
        seen = len(b.out)
        r = await p.run(cmds, 10 ** 7)
        assert not any(e for _, e, _ in r)
        blocked += sum(c > 60 for _, _, c in r)
        total += 120
        await idle(b)
        assert [(g.xm, g.ym, g.addr, g.data & 0xFFFFFFFF) for g in pushes(b, seen)] == want
        for n in b.r.sample(list(QUEUES), 6):
            v = await p.rd(PLACES + 4 * n[0] + 64 * n[1])
            assert v == sum(QUEUES[n][q] << 8 * q for q in QUEUES[n]), (n, hex(v))
        assert (v := await p.rd(ERR)) == 0, f"ERROR {v:02x}: the circuit has counted other places than the nodes"
        b.check()
    assert blocked > 20, "the bench has to make the program wait"
    dut._log.info(f"NUMBER places: {total} records, {blocked} of them had to wait, none without a place")


@cocotb.test()
async def full(dut):
    """A node that never gives a place back: the state says so before, SEND ends with a fault after its limit and sends nothing, the interrupt comes with the place, other nodes are not disturbed."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    lim = int(dut.p_send.value)
    for n, q in ((b.r.choice([t for t in TILES if t[0] < 5]), 0), (b.r.choice([t for t in TILES if t[0] > 4]), 0), (b.r.choice(VECS), 0), ((0, 4), 0), ((0, 8), 1), ((0, 4), 2)):      # tiles of both halves
        x, y = n
        dut.ack_stop[y].value = 1 << x
        xm, ym = to(n)
        room = QUEUES[n][q]
        await p.wr(TX, 0)
        for k in range(room):
            s = await p.run([("sw", XM, xm), ("sw", YM, ym), ("lw", STATE, 0), ("sw", SEND, 3 << 28 | q)])
            assert s[2][0] >> q & 1 and s[3][1] == 0, (n, q, k, s)
        await b.until(lambda: not int(dut.si_valid.value), 500, 3)
        seen = len(b.out)
        assert not (await p.rd(STATE)) >> q & 1, "state: no place"
        assert (await p.rd(PLACES + 4 * x + 64 * y)) >> 8 * q & 0xFF == 0
        v, e, c = await p.do("sw", SEND, 3 << 28 | q)
        assert e == 7 and lim - 10 < c < lim + 60, (e, c)
        assert (await p.rd(ERR)) != 0
        await p.wr(ERR, 0xFFFFFFFF)
        # a group with this node in it waits as well, one without it goes
        near = [z for z in QUEUES if z != n and q in QUEUES[z] and (z[0] == x or z[1] == y)]
        if near:
            z = b.r.choice(near)
            await p.run([("sw", XM, 1 << x | 1 << z[0]), ("sw", YM, 1 << y | 1 << z[1])])
            assert not (await p.rd(STATE)) >> q & 1
            assert (await p.run([("sw", XM, 1 << z[0]), ("sw", YM, 1 << z[1]), ("sw", SEND, 3 << 28 | q)]))[2][1] == 0
        await b.until(lambda: not int(dut.si_valid.value), 500, 3)
        await b.cycles(3)
        assert len(b.out) == seen + bool(near)
        # interrupt 0: the queue that waits has its places
        await p.run([("sw", XM, xm), ("sw", YM, ym), ("sw", ROOMQ, q)])
        await p.do("mie", v=1 << 16)
        await p.do("ie", v=8)
        await b.cycles(200)
        assert not p.irqs()
        dut.ack_stop[y].value = 0
        t = [c for c, _ in await settle(p)]
        assert t == [16]
        await p.do("ie", v=0)
        await p.wr(ROOMQ, 3)
        assert (await p.do("sw", SEND, 3 << 28 | q))[1] == 0
        await idle(b)
    b.check()


@cocotb.test()
async def counters(dut):
    """Counters add up what comes over the mesh, also several in a row and over the end of 16 bits; the watch calls at its value."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    want = [0] * 64
    for k in range(1, 64):
        if b.r.random() < 0.5:
            want[k] = b.r.getrandbits(16)
            await p.wr(CNT + 4 * k, want[k] | b.r.getrandbits(16) << 16)
    for _ in range(3):
        for _ in range(180):
            k, v = b.r.choice([b.r.randrange(1, 64), 5]), b.r.getrandbits(8)
            b.add(k, v, b.r.choice([0, 0, 0, 5, 40]))
            want[k] = want[k] + v & 0xFFFF
        await idle(b)
        got = [v for v, _, _ in await p.run([("lw", CNT + 4 * k, 0) for k in range(64)])]
        assert got == want, [(k, hex(g), hex(w)) for k, (g, w) in enumerate(zip(got, want)) if g != w]
    # watch: counter k reaches v (counting on over the end)
    for _ in range(12):
        k, v0, step = b.r.randrange(1, 64), b.r.choice([0, 0xFFF0, b.r.getrandbits(16)]), b.r.randrange(1, 60)
        await p.wr(CNT + 4 * k, v0)
        await p.do("ie", v=8)
        await p.wr(WATCH, 1 << 31 | (v0 + step & 0xFFFF) << 6 | k)
        await b.cycles(5)
        await p.do("mie", v=1 << 24)
        await b.cycles(60)
        assert not p.irqs(), "too early"
        if step > 1:
            b.add(k, step - 1)
            await idle(b)
            await b.cycles(60)
            assert not p.irqs(), "one too early"
        b.add(k, 1, 0)
        assert [c for c, _ in await settle(p)] == [24]
        await p.wr(WATCH, 0)
        await p.wr(CNT + 4 * k, 0)
        await b.cycles(5)
        assert not (await p.do("mip"))[0]
    b.check()


@cocotb.test()
async def events(dut):
    """Events in every order of arrival: read whole, dropped, every sender gets its place back exactly once; 64 fit, reading never disturbs."""
    b = Bench(dut)
    p = Puppet(b)
    for die in (0, 1):
        await p.start(die=die)
        got_ack = []
        b.hooks = [lambda q: got_ack.append(q) or True if q.kind == KIND["ACK"] else False]
        total = 0
        for burst in (1, 3, 64, 20):
            sent = []
            for i in range(burst):
                x, y = b.r.choice(VECS + ENGINES)
                w = [b.r.getrandbits(4) | x << 4 | y << 8 | (d := b.r.choice([die, die, 1 - die])) << 13 | b.r.getrandbits(8) << 24] + [b.r.getrandbits(32) for _ in range(15)]
                sent.append((w, x, y, d, total + i))
            order = list(sent)
            for w, x, y, d, i in order: b.event((x, y), w, wait=0)
            await idle(b)
            assert await p.rd(RX_COUNT) == burst
            left = {tuple(w): (x, y, d) for w, x, y, d, i in sent}
            for i in range(burst):
                r = [v for v, _, _ in await p.run([("lw", RX + 4 * k, 0) for k in range(16)] + [("lw", RX_HEAD, 0), ("lw", RX, 0)])]
                assert r[0] == r[17] and r[16] >> 28 == 3, hex(r[16])
                assert r[:16] == sent[i][0], f"event {i}: not the oldest one"
                x, y, d = left.pop(tuple(r[:16]))
                n0 = len(got_ack)
                await p.wr(RX_COUNT, 0)
                await b.until(lambda: len(got_ack) > n0, 500, 3, "place given back")
                a = got_ack[-1]
                assert (a.xm, a.ym, a.far, a.a("what"), a.a("x"), a.a("y"), a.a("queue")) == (1 << x, 1 << y, d ^ die, 2, 0, 6, 0), (a, x, y, d)
                assert await p.rd(RX_COUNT) == burst - i - 1
            assert len(got_ack) == total + burst
            total += burst
        # nothing there: reading gives something, dropping does nothing
        await p.wr(RX_COUNT, 0)
        await p.rd(RX)
        await b.cycles(50)
        assert await p.rd(RX_COUNT) == 0 and len(got_ack) == total
        assert await p.rd(ERR) == 0
        # one too many: somebody has broken the rule of the places; the first 64 stay whole and the error is seen
        for i in range(65): b.event((1, 6), [i | 1 << 4 | 6 << 8] + [i] * 15, wait=0)
        await idle(b)
        assert await p.rd(RX_COUNT) == 64 and await p.rd(ERR) != 0
        await p.wr(ERR, 0xFFFFFFFF)
        # interrupt 7
        await p.do("mie", v=1 << 23)
        await p.do("ie", v=8)
        assert [c for c, _ in await settle(p)] == [23]
        for i in range(64): await p.wr(RX_COUNT, 0)
        await b.cycles(20)
        assert not (await p.do("mip"))[0]
        b.hooks = []
        b.check()


@cocotb.test()
async def ack_waits(dut):
    """The place of an event goes back while another packet stands at the socket and the network takes nothing: that packet does not change (assertion a_hold), both arrive whole, the sender gets its place back once."""
    b = Bench(dut)
    p = Puppet(b)
    seen = {}
    for die in (0, 1):
        await p.start(die=die)
        got_ack = []
        b.hooks = [lambda q: got_ack.append(q) or True if q.kind == KIND["ACK"] else False]
        xm, ym = to((2, 6))
        await p.run(sends(xm, ym, 0, 3, 0)[:2])
        for turn in range(24):
            first = b.r.choice(("send", "node", "both", "nothing"))
            x, y = b.r.choice(VECS + ENGINES)
            d = b.r.choice([die, 1 - die])
            b.event((x, y), [b.r.getrandbits(4) | x << 4 | y << 8 | d << 13 | b.r.getrandbits(8) << 24] + [b.r.getrandbits(32) for _ in range(15)], wait=0)
            await idle(b)
            n_out, n_ack, v = len(b.out), len(got_ack), b.r.getrandbits(32)
            dut.si_p.value = 0
            await b.cycles(3)
            c = [("sw", TX, v)]
            if first in ("send", "both"): c += [("sw", SEND, 3 << 28)]
            if first in ("node", "both"): c += [("sw", NODE | 5 << 25 | 6 << 20 | 0x40, v ^ 0xFFFF)]
            r = await p.run(c)
            assert not any(q[1] for q in r), (first, r)
            await b.cycles(b.r.randrange(0, 8))
            await p.wr(RX_COUNT, 0)                                         # the event is dropped: from now on an ACK wants to leave
            await b.cycles(b.r.randrange(1, 30))
            assert len(got_ack) == n_ack and len(b.out) == n_out, "a packet has left although the network takes nothing"
            dut.si_p.value = b.r.choice([256, 120, 40])
            await b.until(lambda: len(got_ack) > n_ack, 2000, 3, "place given back")
            await idle(b)
            a = got_ack[-1]
            assert len(got_ack) == n_ack + 1 and (a.xm, a.ym, a.far, a.a("what"), a.a("x"), a.a("y"), a.a("queue")) == (1 << x, 1 << y, d ^ die, 2, 0, 6, 0), (first, a, x, y, d)
            got = pushes(b, n_out, ("REC", "REG"))
            assert [q.data & 0xFFFFFFFF for q in got if q.kind == 3] == ([v] if first in ("send", "both") else []), (first, got)
            assert [q.data & 0xFFFFFFFF for q in got if q.kind == 4] == ([v ^ 0xFFFF] if first in ("node", "both") else []), (first, got)
            seen[first] = seen.get(first, 0) + 1
        assert await p.rd(RX_COUNT) == 0
        b.hooks = []
        b.check()
    dut._log.info(f"NUMBER ack_waits: an ACK behind {seen}")


@cocotb.test()
async def nodes(dut):
    """Registers of the nodes: loads of the own die, stores with strobes to both; a dead node ends with a fault after the limit, its answer that comes too late does not become somebody else's."""
    b = Bench(dut)
    p = Puppet(b)
    for die in (1, 0):
        await p.start(die=die)
        dut.si_p.value = b.r.choice([256, 60, 10])
        m = PacketMap(die)
        lat = []
        for _ in range(150):
            x, y = b.r.choice(NODES)
            d = b.r.choice([die, die, 1 - die])
            a = NODE | d << 29 | x << 25 | y << 20 | 4 * b.r.choice([b.r.randrange(4), b.r.randrange(1 << 18)])
            op = b.r.choice(["lw", "lhu", "lbu", "sw", "sh", "sb"])
            a += b.r.randrange(0, 4, {"w": 4, "h": 2, "b": 1}[op[1]])
            n, v = {"w": 4, "h": 2, "b": 1}[op[1]], b.r.getrandbits(32)
            m.info["rdv"] = 0
            try:
                want = m.read(a, n) if op[0] == "l" else m.write(a, n, v & (1 << 8 * n) - 1)
                fault = 0
            except packet_map.Fault: fault = 5 if op[0] == "l" else 7
            r, e, c = await p.do(op, a, v)
            assert e == fault and (fault or op[0] == "s" or r == want), (op, hex(a), hex(r), e, fault)
            if op[0] == "l" and not e: lat.append(c)
        await idle(b)
        assert all(b.node.get(k) == v for k, v in m.node.items())
        b.node.clear()
        # a dead node, then answers that come too late
        lim = int(dut.p_read.value)
        b.mute = {(3, 2)}
        r, e, c = await p.do("lw", NODE | die << 29 | 3 << 25 | 2 << 20)
        assert e == 5 and lim - 10 < c < lim + 60, (e, c)
        assert await p.rd(ERR) != 0
        await p.wr(ERR, 0xFFFFFFFF)
        asked = [q for _, q in b.out if q.kind == 4 and q.a("op") == 0][-1]
        for k in range(5):
            b.send(Pkt("REG", addr=put(ADDR["REG"], offset=0, op=2, tag=asked.a("tag")), data=0xBAD, **b.me()), 1 + 25 * k)
        r, e, c = await p.do("lw", NODE | die << 29 | 4 << 25 | 2 << 20 | 0x40)
        assert e == 0 and r == (0x5EED0000 ^ 16 * 0x10001 ^ 4 << 24 ^ 2 << 16), hex(r)
        b.mute = set()
        await idle(b)
        b.check()
    dut._log.info(f"NUMBER node register: load {min(lat)} to {max(lat)} cycles of 2 ns with 30 to 120 cycles on the way")


@cocotb.test()
async def late_answers(dut):
    """A node answers a load long after the program has given it up, while stores and loads of other nodes wait for a slow mesh: what they carry and what they bring must not change."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    b.lat = (5, 30)
    base, tag = NODE | b.die << 29, 0
    b.mute = {(3, 2)}
    for turn in range(3):
        dut.si_p.value = 256
        assert (await p.do("lw", base | 3 << 25 | 2 << 20))[1] == 5
        tag = [q for _, q in b.out if q.kind == 4 and q.a("op") == 0][-1].a("tag")
        dut.si_p.value = b.r.choice([8, 20, 60])
        for k in range(12):
            x, y = b.r.choice(TILES[8:])
            a, v = base | x << 25 | y << 20 | 4 * b.r.randrange(1, 64), b.r.getrandbits(32)
            for _ in range(3): b.send(Pkt("REG", addr=put(ADDR["REG"], offset=0, op=2, tag=tag), data=b.r.getrandbits(32), **b.me()), b.r.randrange(1, 60))
            await p.do("sw", a, v)
            r, e, _ = await p.do("lw", a)
            assert e == 0 and r == v, f"store of {v:08x}, then a load of the same register brings {r:08x}, fault {e}: turn {turn}.{k}"
        await idle(b)
    b.check()


LIVING = [n for n in TILES[8:] if n != (3, 2)]                      # (3, 2) is the node that does not answer


def node_value(x, y, o):
    return 0x5EED0000 ^ o // 4 * 0x10001 ^ x << 24 ^ y << 16       # what a register holds that nobody has written (bench.py)


def reg_answer(b, tag, data):
    return Pkt("REG", addr=put(ADDR["REG"], offset=0, op=2, tag=tag), data=data, **b.me())


@cocotb.test()
async def late_tag(dut):
    """Answers of loads that were given up come only after the tags have gone round, at the worst moment: while a load waits that could take them for its own. No load brings their data, and no request leaves
    with a tag whose answer is still out. When they have come, all 32 tags are used again."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    base, late, seen = NODE | b.die << 29, [], []

    def watch(q):
        if q.kind != 4 or q.a("op") != 0 or q.targets() == [(3, 2)]: return False
        seen.append(q.a("tag"))
        if seen[-1] in late or late and len(seen) >= last:         # the old answer first, then the right one
            t = seen[-1] if seen[-1] in late else late[0]
            late.remove(t)
            twice.extend([t] if t == seen[-1] else [])
            b.send(reg_answer(b, t, 0xBAD00000 | t), 1)
        return False
    b.hooks, b.lat, twice = [watch], (40, 90), []
    for out in (1, 3, 1, 9):
        b.mute = {(3, 2)}
        for _ in range(out):
            assert (await p.do("lw", base | 3 << 25 | 2 << 20))[1] == 5
            late.append([q for _, q in b.out if q.kind == 4 and q.a("op") == 0][-1].a("tag"))
        seen.clear()
        last = b.r.randrange(33, 70)
        for n in range(1, 110):
            x, y = b.r.choice(LIVING)
            o = 4 * b.r.randrange(1, 64)
            r, e, _ = await p.do("lw", base | x << 25 | y << 20 | o)
            assert e == 0 and r == node_value(x, y, o), f"load {n} after {out} without an answer: {r:08x}, right is {node_value(x, y, o):08x}, bus error {int(e != 0)}"
        assert not late and not twice, (late, twice)
        assert len(set(seen[-32:])) == 32, f"tags in use after all answers have come: {len(set(seen[-32:]))}"
    b.check()


@cocotb.test()
async def dead_nodes(dut):
    """A node that never answers costs the others nothing: 100 loads after 1, 8 and 31 missing answers bring their values, none ends with a fault, none waits longer than one cycle for each tag that is lost.
    With all 32 missing no load leaves any more, each ends at the limit and none with a wrong value; when the answers come, everything is as before."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    lim, base, tags, worst = int(dut.p_read.value), NODE | b.die << 29, [], {}
    b.lat = (30, 31)

    async def others(n=100):
        ask = [(*b.r.choice(LIVING), 4 * b.r.randrange(1, 64)) for _ in range(n)]
        r = await p.run([("lw", base | x << 25 | y << 20 | o, 0) for x, y, o in ask])
        bad = [(q, hex(v), e) for q, (v, e, _) in zip(ask, r) if e or v != node_value(*q)]
        assert not bad, f"{len(bad)} of {n} loads of living nodes are wrong after {len(tags)} without an answer: {bad[:3]}"
        return max(c for _, _, c in r)
    worst[0] = await others()
    b.mute = {(3, 2)}
    for out in (1, 8, 31, 32):
        while len(tags) < out:
            _, e, c = await p.do("lw", base | 3 << 25 | 2 << 20)
            assert e == 5 and lim - 10 < c < lim + 60, (len(tags), e, c)
            tags.append([q for _, q in b.out if q.kind == 4 and q.a("op") == 0][-1].a("tag"))
        assert len(set(tags)) == out, f"a tag was used twice: {tags}"
        if out < 32:
            worst[out] = await others()
            assert worst[out] <= worst[0] + out + 1, worst
    n = len(b.out)
    _, e, c = await p.do("lw", base | 5 << 25 | 2 << 20)
    assert e == 5 and lim - 10 < c < lim + 60 and len(b.out) == n, (e, c, len(b.out) - n)
    b.r.shuffle(tags)
    for i, t in enumerate(tags): b.send(reg_answer(b, t, 0xBAD), 1 + 3 * i)
    await idle(b)
    tags.clear()
    assert await others() <= worst[0] + 1
    dut._log.info(f"NUMBER longest load of a living node, by the number of answers that are missing: {worst} cycles")
    b.check()


@cocotb.test()
async def old_lines(dut):
    """A memory that keeps the answers of 16 loads of one line until all of them were given up, then gives them in their order while the next load of this line waits: no load brings the words of another address."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    line = lambda k: HBM + 0x1000 * k + 0x240                               # all of them use the same one of the 16 lines
    value = lambda a: int.from_bytes(b.hbm.read(0, 0, (a - HBM) // 64, 64)[a & 63:][:4], "little")
    await p.wr(WINDOW, 0)
    k = 0
    for turn in range(2):
        b.later, b.hold_read = [], True
        for _ in range(16):
            assert (await p.do("lw", line(k)))[1] == 5
            k += 1
        await idle(b)
        b.hold_read, b.lat = False, (300, 400)
        t = cocotb.start_soon(p.do("lw", line(k)))
        await b.cycles(100)
        for i, z in enumerate(b.later): b.send(z, 1 + 2 * i)
        for i in range(4):
            v, e, _ = await t if i == 0 else await p.do("lw", line(k + i))
            assert e == 0 and v == value(line(k + i)), f"line {k + i} brings {v:08x}, right is {value(line(k + i)):08x}, bus error {int(e != 0)}"
        k += 4
        await idle(b)
    b.check()


async def stress(b, dut, n, mix, die, name):
    await Timer(1, "ns")                                        # p_... have their values only after the first instant
    m = PacketMap(die, strap=0, wd=int(dut.p_wd.value))
    text = packet_map.program(b.r.getrandbits(32), n, die, RAM + 0x1D800, mix)
    image, sym = asm(name, text, RAM)
    b.hbm.w.clear()
    b.node.clear()
    b.writes.clear()
    await b.start(boot(), image, die=die)
    first = len(b.out)
    dut.tr_on.value = 1
    await b.flag(RAM + 0x1D800, 1500000)
    await b.cycles(10)                                          # the word stands in the RAM before its instruction has retired
    dut.tr_on.value = 0
    await b.cycles(2)
    dut.dump.value = 1
    await Timer(1, "ps")
    dut.dump.value = 0
    c0 = b.cyc()
    await idle(b)
    a, t, i, h = check_isa.check(image, f"{WORK}/trace.txt", f"{WORK}/dump.hex", hart=die, dev=(), rom=boot(), start=0x02000080, regs=m)
    b.stored(True)
    # memory behind the ports, registers of the nodes, packets
    for k in set(m.hbm.w) | set(b.hbm.w): assert m.hbm.word(*k) == b.hbm.word(*k), f"HBM at {k}"
    for k in set(m.node) | set(b.node): assert m.node.get(k) == b.node.get(k), f"register {k}: {b.node.get(k)}, expected {m.node.get(k)}"
    got = [(g.kind, g.xm, g.ym, g.far, g.addr, g.extra, g.data) for g in pushes(b, first, ("REC", "ADD"))]
    assert got == [s for s in m.sent if s[0] in (1, 3)], "records and counters in the order of the program"
    return a, t, m


@cocotb.test()
async def window(dut):
    """Window into HBM: loads and stores of every size at random and in rows, dense, over several windows and both dies, compared instruction by instruction with a flat memory; the memory behind the ports at the end."""
    b = Bench(dut)
    n, kinds = 0, {}
    for k in map(int, os.environ.get("PART", "0123")):              # PART=2: only this one of the four programs
        b.r.seed(f"window {cocotb.RANDOM_SEED} {k}")
        dut.si_p.value = b.r.choice([256, 100, 30])
        b.lat = b.r.choice([(30, 120), (1, 5), (10, 600)])
        a, t, m = await stress(b, dut, 500, dict(window=50, move=4, sync=4, ram=6, take=6), k & 1, f"window{k}")
        n += a
        for w, c in m.seen.items(): kinds[w] = kinds.get(w, 0) + c
    dut._log.info(f"NUMBER window: {n} instructions in lockstep, {kinds}, {len(b.reads)} words read, {len(b.writes)} writes of 64 bytes")
    b.check()


@cocotb.test()
async def everything(dut):
    """All parts of the interface at once, dense, with random pauses of the mesh; counters and events of others come in between."""
    b = Bench(dut)
    n, kinds, packets = 0, {}, 0
    for k in map(int, os.environ.get("PART", "0123")):
        b.r.seed(f"everything {cocotb.RANDOM_SEED} {k}")
        dut.si_p.value = b.r.choice([256, 120, 40])
        dut.ack_lo.value, dut.ack_hi.value = b.r.choice([(1, 10), (20, 200), (100, 700)])
        b.lat = b.r.choice([(30, 120), (1, 5), (10, 400)])
        stop = []

        async def noise():
            while not stop:
                await b.cycles(b.r.randrange(1, 60))
                if int(dut.in_all.value) - int(dut.in_n.value) < 100: b.send(Pkt("ADD", addr=put(ADDR["ADD"], counter=0, value=b.r.getrandbits(8)), **b.me()), 0)       # counter 0 always reads 0
        t = cocotb.start_soon(noise())
        a, tr, m = await stress(b, dut, 450, None, k & 1, f"all{k}")
        stop.append(1)
        await t
        n += a
        packets += len(m.sent)
        for w, c in m.seen.items(): kinds[w] = kinds.get(w, 0) + c
    dut._log.info(f"NUMBER everything: {n} instructions in lockstep, {packets} packets by SEND, {kinds}")
    b.check()


@cocotb.test()
async def by_hand(dut):
    """The places can be set by hand, also byte by byte (docs/design/ctl.md); what is not named stays. After a reset no line of the interface is up, whatever the masks were before it."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    for n in b.r.sample(list(QUEUES), 6) + [(0, 4)]:
        a = PLACES + 4 * n[0] + 64 * n[1]
        v = sum(k << 8 * q for q, k in QUEUES[n].items())
        for op in ("sb", "sh", "sw", "sb"):
            at = b.r.randrange(0, 4, {"b": 1, "h": 2, "w": 4}[op[1]])
            new = sum(b.r.randrange(32) << 8 * i for i in range(4))
            m = ((1 << 8 * {"b": 1, "h": 2, "w": 4}[op[1]]) - 1) << 8 * at
            _, e, _ = await p.do(op, a + at, new >> 8 * at)
            v = (v & ~m | new & m) & sum(31 << 8 * q for q in QUEUES[n])
            got = await p.rd(a)
            assert e == 0 and got == v, f"{op} to the places of {n}, byte {at}: fault {e}, places {got:08x}, expected {v:08x}"
    xm, ym = to((3, 2))
    await p.run([("sw", XM, xm), ("sw", YM, ym)])
    await p.start(quiet=False)
    assert (await p.do("lw", 0x0300001C))[0] & 0x7FFF == 0, "a line of the packet interface is up after a reset: ROOMQ must start as `none`"
    b.check()


@cocotb.test()
async def silent_port(dut):
    """A port of the HBM that never answers: every access ends with a fault after the limit, events can be read all the time, and when the port lives again everything works again."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    lim = int(dut.p_read.value)
    await p.wr(WINDOW, 0)
    silent = lambda q: q.kind == KIND["REQ"]
    for what in ("load", "byte", "take"):
        b.hooks = [silent]
        if what == "load": v, e, c = await p.do("lw", HBM + 0x1040)
        elif what == "take": v, e, c = await p.do("sw", TAKE, HBM + 0x3080)
        else:
            assert (await p.do("sb", HBM + 0x2041, 0x77))[1] == 0
            v, e, c = await p.do("sw", SYNC, 1)
        assert e == (5 if what == "load" else 7) and lim - 10 < c < lim + 60, (what, e, c)
        if what == "load": assert await p.rd(ERR) == 1 << 6, (what, hex(await p.rd(ERR)))     # SYNC and TAKE leave no mark there, only the fault
        await p.wr(ERR, 0xFFFFFFFF)
        ev = [b.r.getrandbits(32) for _ in range(16)]
        ev[0] = ev[0] & 0xFF00000F | 1 << 4 | 6 << 8
        b.event((1, 6), ev, wait=0)
        await idle(b)
        r = await p.run([("lw", PKT + 0xCC, 0), ("lw", RX, 0), ("lw", RX + 60, 0), ("sw", PKT + 0xCC, 0)])
        assert [x[1] for x in r] == [0, 0, 0, 0] and r[1][0] == ev[0] and r[2][0] == ev[15], f"after a {what} without an answer the events cannot be read: {r}"
        b.hooks = []
        # the port lives again: another line works; the line whose answer was lost may stay blocked until the next reset, but every access to it ends in time and none gives a wrong value
        w = b.r.getrandbits(32)
        a = HBM + 0x7654
        r = await p.run([("sw", a, w), ("lw", a, 0), ("sw", SYNC, 1)])
        assert [x[1] for x in r[:2]] == [0, 0] and r[1][0] == w, (what, hex(a), r)
        assert r[2][1] == 0 or what != "load", (what, r)
        a = HBM + 0x1000 * (2 if what == "byte" else 1) + 0x40
        r = await p.run([("sw", a, w), ("lw", a, 0), ("sw", SYNC, 1)])
        assert all(x[2] < lim + 60 for x in r) and (r[1][1] or r[0][1] or r[1][0] == w), (what, hex(a), r)
        await p.start()
    b.check()


@cocotb.test()
async def silent_mesh(dut):
    """The network takes nothing any more: every access ends in time, nothing is lost or changed that was already at the socket, and afterwards all goes on."""
    b = Bench(dut)
    p = Puppet(b)
    await p.start()
    lim = max(int(dut.p_read.value), int(dut.p_send.value))
    xm, ym = to((2, 6))
    await p.run([("sw", TX, 1)] + sends(xm, ym, 0, 3, 0)[:2])
    dut.si_p.value = 0
    await b.cycles(3)
    seen = len(b.out)
    r = await p.run([("sw", SEND, 3 << 28), ("sw", SEND, 3 << 28), ("sw", TX, 2), ("sw", NODE | 5 << 25 | 6 << 20 | 0x40, 7), ("sw", NODE | 5 << 25 | 6 << 20 | 0x44, 8), ("lw", NODE | 5 << 25 | 6 << 20, 0), ("lw", RAM, 0)], 10 ** 7)
    assert [x[1] for x in r[1:3]] == [7, 7] and r[0][1] == 0 and r[3][1] == 0 and r[5][1] == 5 and r[6][1] == 0, r
    assert all(x[2] < lim + 60 for x in r), r
    dut.si_p.value = 256
    await idle(b)
    got = pushes(b, seen, ("REC", "REG"))
    assert [q.data & 0xFFFFFFFF for q in got if q.kind == 3] == [1] and [q.data for q in got if q.kind == 4 and q.a("op") == 1][0] == 7, got
    r = await p.run([("sw", TX, 3), ("sw", SEND, 3 << 28), ("lw", TX, 0)])
    assert not any(x[1] for x in r) and r[2][0] == 3
    await idle(b)
    b.check()
    # loads that are given up while their request still stands at the socket: it does not change (assertion a_hold), and its answer is taken for nothing else
    line = lambda k: HBM + 0x1000 * k + 0x240                               # all of them use the same one of the 16 lines
    value = lambda a: int.from_bytes(b.hbm.read(0, 0, (a - HBM) // 64, 64)[a & 63:][:4], "little")
    await p.wr(WINDOW, 0)
    for first in ("window", "node", "take", "node", "window"):
        dut.si_p.value = 0
        c = {"window": [("lw", line(1), 0), ("lw", line(2), 0)], "node": [("lw", NODE | 5 << 25 | 6 << 20 | 0x80, 0), ("lw", NODE | 5 << 25 | 6 << 20 | 0x84, 0)], "take": [("sw", TAKE, line(3)), ("lw", line(4) + 4, 0)]}[first]
        r = await p.run(c, 10 ** 7)
        assert [x[1] for x in r] == [7 if op == "sw" else 5 for op, _, _ in c] and all(x[2] < lim + 60 for x in r), (first, r)
        dut.si_p.value = 256
        if b.r.random() < 0.5: await idle(b)
        for k in (2, 1, 4, 3, 5):
            v, e, _ = await p.do("lw", line(k))
            assert e == 0 and v == value(line(k)), f"after {first} without a network: line {k} brings {v:08x}, fault {e}, expected {value(line(k)):08x}"
        for o in (0x84, 0x80, 0x40):
            v, e, _ = await p.do("lw", NODE | 6 << 25 | 6 << 20 | o)
            assert e == 0 and v == (0x5EED0000 ^ o // 4 * 0x10001 ^ 6 << 24 ^ 6 << 16), (first, hex(o), hex(v), e)
        await idle(b)
        await p.wr(ERR, 0xFFFFFFFF)
        b.check()

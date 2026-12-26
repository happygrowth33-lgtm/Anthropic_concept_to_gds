"""The packet interface as the program sees it, in program order: data registers and SEND, registers of the nodes, own counters, window into HBM. Written from docs/design/ctl.md and soc.md
(sections 5, 6.1, 13). On top of frame_map.Map, for the comparison instruction by instruction: every load has one right value, every SEND one right packet or a fault."""
from functools import lru_cache
import random

from frame_map import CNT, HBM, NODE, PKT, RAM, Map
from iss import Fault
from packets import ADDR, CTL, KIND, NODES, PORTS, QUEUES, Hbm, Pkt, get, place_of, put

TX, EXTRA, XM, YM, SEND, STATE, RX, WINDOW, AHEAD, SYNC, TAKE, WATCH, ERR, ROOMQ, PLACES = (PKT + o for o in (0, 0x40, 0x48, 0x4C, 0x50, 0x54, 0x80, 0xD0, 0xD4, 0xD8, 0xDC, 0xE0, 0xE4, 0xE8, 0x800))


@lru_cache(4096)
def targets(xm, ym):
    return [(x, y) for x in range(10) if xm >> x & 1 for y in range(17) if ym >> y & 1]


@lru_cache(4096)
def legal(kind, addr, xm, ym, far):
    """What SEND may send (docs/design/ctl.md, SEND; soc.md 5.3, 5.5): records to nodes that have the queue, counters and register writes to nodes that exist, 64 bytes to one port.
    Records for the other die go to its controller only: nobody counts places for the rest."""
    t = targets(xm, ym)
    if not t or any(n not in NODES for n in t): return False
    if kind == KIND["REC"]:
        q = addr & 7
        if far: return t == [CTL] and q == 0
        return all(q in QUEUES.get(n, {}) for n in t)
    if kind == KIND["ADD"]: return True
    if kind == KIND["REG"]: return addr >> 18 & 3 == 1
    if kind == KIND["HWQ"]: return len(t) == 1 and t[0] in PORTS
    return False


class PacketMap(Map):
    def __init__(self, die=0, **k):
        super().__init__(pkt=True, strap=k.pop("strap", 0) | die << 4, **k)
        self.die, self.tx, self.xm, self.ym, self.window, self.cnt = die, [None] * 18, None, None, 0, [0] * 64
        self.hbm, self.node, self.sent, self.nodes = Hbm(), {}, [], []
        self.plain = {AHEAD: 0, ROOMQ: 0}
        self.live = {STATE, ERR, WATCH}

    def has(self, a):
        return super().has(a)

    # window: address of the processor -> die, half, 64-byte word of the half
    def far_place(self, a):
        return self.window >> 7, self.window >> 6 & 1, (self.window & 63) << 25 | (a & 0x7FFFFFFF) >> 6

    def read(self, a, n):
        w, sh, m = a & ~3, 8 * (a & 3), (1 << 8 * n) - 1
        if a >= HBM:
            self.note("window read")
            d, h, p = self.far_place(a)
            port, word, q = place_of(p)
            b = self.hbm.word(d, h, port, word)
            i = 64 * q + (a & 63)
            return int.from_bytes(b[i:i + n], "little")
        if NODE <= a < NODE + (1 << 30):
            x, y, d = a >> 25 & 15, a >> 20 & 31, a >> 29 & 1
            if (x, y) not in NODES or d != self.die or (x, y) == CTL:
                self.note("node hole")
                raise Fault()
            self.note("node read")
            off = (a & 0xFFFFF) >> 2
            v = self.node.get((d, x, y, off), (0x5EED0000 ^ off * 0x10001 ^ x << 24 ^ y << 16) & 0xFFFFFFFF)
            return v >> sh & m
        if CNT <= a < CNT + 0x1000000:
            if a >= CNT + 0x100: raise Fault()
            self.note("counter read")
            return self.cnt[(w - CNT) >> 2] >> sh & m
        if PKT <= a < PKT + 0x1000000:
            o = w - PKT
            if o < 0x48:
                v = self.tx[o >> 2]
                v = self.live_value() << sh if v is None else v
            elif w == XM: v = self.xm if self.xm is not None else self.live_value() << sh
            elif w == YM: v = self.ym if self.ym is not None else self.live_value() << sh
            elif w == WINDOW: v = self.window
            elif w in self.plain: v = self.plain[w]
            elif w in self.live or w in (SEND, SYNC, TAKE) or RX <= w < RX + 0x50:
                self.note("live read")
                return self.live_value() & m
            elif 0x800 <= o < 0x1000:
                x, y = o >> 2 & 15, o >> 6 & 31
                if (x, y) not in NODES: raise Fault()
                return self.live_value() & m
            else:
                self.note("packet hole")
                raise Fault()
            self.note("packet read")
            return v >> sh & m
        return super().read(a, n)

    def write(self, a, n, v):
        w, sh, m = a & ~3, 8 * (a & 3), (1 << 8 * n) - 1
        if a >= HBM:
            self.note("window write")
            d, h, p = self.far_place(a)
            port, word, q = place_of(p)
            i = 64 * q + (a & 63)
            self.hbm.word(d, h, port, word)[i:i + n] = (v & m).to_bytes(n, "little")
            return
        if NODE <= a < NODE + (1 << 30):
            x, y, d = a >> 25 & 15, a >> 20 & 31, a >> 29 & 1
            if (x, y) not in NODES or (x, y) == CTL and d == self.die:
                self.note("node hole")
                raise Fault()
            self.note("node write")
            off = (a & 0xFFFFF) >> 2
            k, mm = (d, x, y, off), m << sh
            self.node[k] = self.node.get(k, 0) & ~mm | v << sh & mm
            self.nodes.append((k, mm, v << sh & mm))
            return
        if CNT <= a < CNT + 0x1000000:
            if a >= CNT + 0x100 or n != 4: raise Fault()
            self.note("counter write")
            if w > CNT: self.cnt[(w - CNT) >> 2] = v & 0xFFFF
            return
        if PKT <= a < PKT + 0x1000000:
            o = w - PKT
            if n != 4 and o < 0x800: raise Fault()                               # only the places take single bytes
            if o < 0x48: self.tx[o >> 2] = v
            elif w == XM: self.xm = v & 0x800003FF
            elif w == YM: self.ym = v & 0x1FFFF
            elif w == SEND: return self.send(v)
            elif w == WINDOW: self.window = v & 0xFF
            elif w == AHEAD: self.plain[w] = v & 7
            elif w == ROOMQ: self.plain[w] = v & 3
            elif w == TAKE:                                                       # 64 bytes of the window into the data registers
                d, h, p = self.far_place(v & 0x7FFFFFFF)
                port, word, q = place_of(p)
                b = self.hbm.word(d, h, port, word)[64 * q:64 * q + 64]
                for i in range(16): self.tx[i] = int.from_bytes(b[4 * i:4 * i + 4], "little")
                self.note("take")
                return
            elif 0x800 <= o < 0x1000:
                if (o >> 2 & 15, o >> 6 & 31) not in NODES: raise Fault()                # places of a node that does not exist: also for a write
            elif w in self.live or w == SYNC or w == PKT + 0xCC: pass
            else:
                self.note("packet hole")
                raise Fault()
            self.note("packet write")
            return
        super().write(a, n, v)

    def send(self, v):
        kind, addr, far = v >> 28, v & 0x1FFFFFF, self.xm >> 31
        xm, ym = self.xm & 0x3FF, self.ym
        if not legal(kind, addr, xm, ym, far):
            self.note("send refused")
            raise Fault()
        self.note("send " + {v: k for k, v in KIND.items()}[kind])
        data = sum(t << 32 * i for i, t in enumerate(self.tx[:16]))
        extra = self.tx[16] | self.tx[17] << 32
        if kind == KIND["HWQ"]:                                                   # sender, collector and its word are made by the circuit
            t = targets(xm, ym)[0]
            half, port = PORTS[t]
            q = extra & 3
            self.hbm.word(self.die ^ far, half, port, addr)[64 * q:64 * q + 64] = data.to_bytes(64, "little")
            self.sent.append((kind, xm, ym, far, addr, q, data))
        else:
            self.sent.append((kind, xm, ym, far, addr, extra, data))
            if kind == KIND["REG"]:
                for x, y in targets(xm, ym):
                    s = extra >> 10 & 15
                    mm = sum(255 << 8 * i for i in range(4) if s >> i & 1)
                    k = (self.die ^ far, x, y, addr & 0x3FFFF)
                    self.node[k] = self.node.get(k, 0) & ~mm | data & mm


def program(seed, n, die, done, mix=None):
    """Random traffic over everything the interface has, dense: windows into HBM in two or three places, records, counters, registers, takes."""
    r = random.Random(seed)
    TILE = [x for x in NODES if x in QUEUES and x[0]]
    mix = mix or dict(window=50, send=14, node=10, take=4, move=3, ram=8, sync=3, bad=4)
    kinds, weight = zip(*mix.items())
    o = [".option norelax", ".globl _start", ".section .text", ".balign 256", "vec: .option push", ".option norvc", "j trap"] + ["1: j 1b"] * 31 + [".option pop", "_start:", "la x5, vec", "csrw mtvec, x5", "csrsi 0x744, 8", f"li x3, {RAM + 0x18000}", f"li x4, {PKT}",
         "li x20, 0", f"li x5, {r.choice([0, 0, 1, 3, 7])}", f"sw x5, {AHEAD - PKT}(x4)"]
    windows = [r.getrandbits(8) for _ in range(2)] + [die << 7]
    o += [f"li x5, {windows[0]}", f"sw x5, {WINDOW - PKT}(x4)"]
    for i in range(18): o += [f"li x5, {r.getrandbits(32)}", f"sw x5, {4 * i}(x4)"]
    o += [f"sw x0, {XM - PKT}(x4)", f"sw x0, {YM - PKT}(x4)"]
    hot = [r.getrandbits(31) & ~0xFF for _ in range(4)]
    hot += [hot[0] ^ 0x1000, hot[1] + 0x100 & 0x7FFFFFFF, 0, 0x7FFFFF00]                 # another line with the same number, the next line, both ends of the window
    def reg(v, x=5): return [f"li x{x}, {v & 0xFFFFFFFF}"]
    def spot(): return 0x80000000 | r.choice(hot) + r.randrange(256)
    for _ in range(n):
        k = r.choices(kinds, weight)[0]
        if k == "window":
            for _ in range(r.randrange(1, 8)):
                a = spot()
                op = r.choice(["lw", "lw", "lhu", "lb", "lbu", "sw", "sw", "sw", "sh", "sb"])
                if a % 256 > 252: a &= ~3
                b, d = r.sample([6, 7, 8, 9, 10, 11], 2)
                o += reg(a, b) + [f"{op} x{d}, 0(x{b})"]
            if r.random() < 0.3:                                                       # a whole line, in order: 64 bytes at a time leave by themselves
                a = 0x80000000 | r.choice(hot) + 64 * r.randrange(4)
                o += reg(a, 6)
                for i in range(16): o += [f"sw x{r.choice([7, 8, 9, 10, 11])}, {4 * i}(x6)"]
        elif k == "send":
            for i in r.sample(range(18), r.randrange(0, 5)): o += reg(r.getrandbits(32)) + [f"sw x5, {4 * i}(x4)"]
            kind = r.choice(["REC"] * 5 + ["ADD", "REG", "HWQ"])
            far = 0
            if kind == "REC":
                c = r.randrange(5)
                if c == 0: t = [r.choice(TILE)]
                elif c == 1: t = [x for x in NODES if x in QUEUES and x[1] == 6 and x[0]]
                elif c == 2:
                    x0, y0 = r.choice([1, 3, 5, 7]), r.choice([1, 3, 8, 10])
                    t = [(x0 + i, y0 + j) for i in range(2) for j in range(2)]
                elif c == 3: t = r.choice([[(0, 4)], [(0, 8)], [(0, 4), (0, 8)]])
                else: t, far = [CTL], 1
                addr = r.randrange(3) if c == 3 else 0
            elif kind == "ADD": t, addr, far = [r.choice([x for x in NODES if x != CTL])], r.getrandbits(14), r.randrange(2)
            elif kind == "REG": t, addr, far = [r.choice([x for x in NODES if x != CTL])], 1 << 18 | r.randrange(8), r.randrange(2)
            else:
                h, p = r.randrange(2), r.randrange(16)                                  # words that no window of this program shows: the lines read before are not kept in step with these writes
                t, addr, far = [next(q for q, v in PORTS.items() if v == (h, p))], 0x0AAAAA0 | r.randrange(16), r.randrange(2)
            xm, ym = 0, 0
            for x, y in t: xm, ym = xm | 1 << x, ym | 1 << y
            o += reg(xm | far << 31) + [f"sw x5, {XM - PKT}(x4)"] + reg(ym) + [f"sw x5, {YM - PKT}(x4)"] + reg(KIND[kind] << 28 | addr) + [f"sw x5, {SEND - PKT}(x4)"]
        elif k == "node":
            x, y = r.choice(NODES)
            a = NODE | r.choice([die, die, 1 - die]) << 29 | x << 25 | y << 20 | r.choice([4 * r.randrange(8), 4 * r.randrange(1 << 18)])
            op = r.choice(["lw", "sw", "sw", "sh", "lbu", "sb"])
            o += reg(a, 6) + [f"{op} x{r.choice([7, 8, 9])}, 0(x6)"]
        elif k == "take":
            o += reg(0x80000000 | r.choice(hot) + 64 * r.randrange(4)) + [f"sw x5, {TAKE - PKT}(x4)"]
            for i in r.sample(range(16), 3): o += [f"lw x{r.choice([7, 8, 9, 10, 11])}, {4 * i}(x4)"]
        elif k == "move": o += reg(r.choice(windows)) + [f"sw x5, {WINDOW - PKT}(x4)"]
        elif k == "sync": o += reg(r.choice([1, 2, 3])) + [f"sw x5, {SYNC - PKT}(x4)"]
        elif k == "ram": o += [f"{r.choice(['lw', 'sw'])} x{r.choice([7, 8, 9, 10, 11])}, {4 * r.randrange(500)}(x3)" for _ in range(3)]
        elif k == "bad":
            c = r.randrange(5)
            if c == 0: o += reg(r.getrandbits(10) | r.getrandbits(1) << 31) + [f"sw x5, {XM - PKT}(x4)"] + reg(r.getrandbits(13)) + [f"sw x5, {YM - PKT}(x4)"] + reg(r.choice([0, 2, 6, 7, 8, 9, 15, 3]) << 28 | r.getrandbits(25)) + [f"sw x5, {SEND - PKT}(x4)"]
            elif c == 1: o += reg(NODE | r.getrandbits(30), 6) + ["lw x7, 0(x6)"]
            elif c == 2: o += reg(r.getrandbits(32)) + [f"{r.choice(['sb', 'sh'])} x5, {r.choice([0, 4, 0x48, 0x50, 0xD0, 0xD8, 0xDC])}(x4)"]
            elif c == 3: o += reg(PKT + r.choice([0x58, 0x5C, 0x7C, 0xEC, 0x7FC, 0xFFC, 0x1000]), 6) + [f"{r.choice(['lw', 'sw'])} x7, 0(x6)"]
            else: o += reg(CNT + 4 * r.randrange(64), 6) + ["sw x7, 0(x6)", "lw x8, 0(x6)"]
    o += reg(1) + [f"sw x5, {SYNC - PKT}(x4)", f"li x5, {done}", "li x6, 1", "sw x6, 0(x5)", "1: j 1b", ".balign 4", "trap: csrr x31, mcause", "csrr x30, mtval", "csrr x29, mepc", "addi x20, x20, 1", "lhu x28, 0(x29)", "andi x28, x28, 3", "addi x29, x29, 2", "li x27, 3",
              "bne x28, x27, 1f", "addi x29, x29, 2", "1: csrw mepc, x29", "mret"]
    return "\n".join(o) + "\n"

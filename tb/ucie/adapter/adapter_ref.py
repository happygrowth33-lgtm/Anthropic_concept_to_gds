"""What a flit of format 6, its CRC, its number and a sideband packet have to look like, written from the
rules in the design note without looking at the RTL.

CRC by long division of polynomials over GF(2), with whole numbers as polynomials: bit k is the coefficient of
x^k. Checked against a division bit by bit in test_ucie_adapter.py::reference.

Layout, parity and codes of the sideband packets come from the UCIe generator of UC Berkeley (files and commit in
rtl/ucie/ucie_adapter_pkg.sv):
  Copyright (c) 2026, The Regents of the University of California (Regents)
  BSD 3-Clause License, see third_party/ucb-ucie/LICENSE
"""
import numpy as np

POLY = (1 << 16) | (1 << 15) | (1 << 2) | 1         # x^16 + x^15 + x^2 + 1
EXPL, ACK, NAK = 0, 1, 2
WAYS = 255                                          # numbers 1..255


def mod(m):
    """m mod POLY"""
    while m.bit_length() > 16:
        m ^= POLY << (m.bit_length() - 17)
    return m


def crc(body, number=0):
    """CRC of 126 bytes. Byte i, bit b is the coefficient of x^(8i+b); the number stands where byte 126 would."""
    assert len(body) == 126
    return mod((int.from_bytes(bytes(body), "little") | number << 1008) << 16)


SHIFT = [mod(1 << (1008 + 16 + b)) for b in range(8)]       # what one bit of the number does to the CRC
NUMBER = {}                                                 # remainder -> number
for _n in range(256):
    _r = 0
    for _b in range(8):
        _r ^= SHIFT[_b] if _n >> _b & 1 else 0
    NUMBER[_r] = _n
assert len(NUMBER) == 256

# CRC of many halves at once: TABLE[place][value] = remainder of one byte; the CRC itself (bytes 126, 127) counts as it is
_TABLE = np.zeros((128, 256), np.uint16)
for _i in range(126):
    _bit = [mod(1 << (16 + 8 * _i + _b)) for _b in range(8)]
    for _v in range(1, 256):
        _low = (_v & -_v).bit_length() - 1
        _TABLE[_i, _v] = _TABLE[_i, _v & _v - 1] ^ _bit[_low]
_TABLE[126] = np.arange(256)
_TABLE[127] = np.arange(256) << 8
_PLACE = np.arange(128)


def remainders(flits):
    """[n][256] bytes -> [n][2]: 0 for a plain flit without error, else what the number or an error leaves"""
    return np.bitwise_xor.reduce(_TABLE[_PLACE, np.asarray(flits, np.uint8).reshape(-1, 2, 128)], axis=2)


class Flit:
    """Fields of one flit. number is None if the CRC is wrong or the flit does not tell."""

    def __init__(self, raw, rem=None):
        self.raw = bytes(raw)
        r = remainders(np.frombuffer(self.raw, np.uint8))[0] if rem is None else rem
        h0, h1 = self.raw[0], self.raw[1]
        self.pid, self.kind = h0 >> 6, h1 >> 6
        self.spare = (h0 >> 4 & 3) << 2 | (h1 >> 4 & 3)
        self.s = (h0 & 15) << 4 | (h1 & 15)
        self.nop = self.pid == 0
        self.ok = int(r[0]) == int(r[1]) and int(r[0]) in NUMBER
        self.plain = self.ok and r[0] == 0
        self.zero = self.s == 0                             # does not exist, neither as an acknowledgement nor as an own number
        self.number = None if not self.ok else NUMBER[int(r[0])] if not self.plain else self.s if self.kind == EXPL else None

    @property
    def useful(self):
        return self.raw[2:126] + self.raw[128:254]


def after(n, k=1):
    """k numbers after n, 1..255 round"""
    return (n - 1 + k) % WAYS + 1


def steps(a, b):
    """from b forward to a"""
    return (a - b) % WAYS


def number_of(count):
    """number of the count-th payload flit, first one is 0"""
    return count % WAYS + 1


# ---------------------------------------------------------------- a whole run, from the files of the bench
class Fault(AssertionError):
    pass


def need(ok, *what):
    if not ok:
        raise Fault(" ".join(map(str, what)))


def load(path):
    """records of 2048 bits data, 32 bits flags, 32 bits cycle -> data[n][256], flags[n], cycle[n]; flags: see the bench"""
    raw = np.fromfile(path, np.uint8).reshape(-1, 264)
    words = raw[:, :8].copy().view("<u4")
    return raw[:, 8:], words[:, 1], words[:, 0].astype(np.int64)


class Wire:
    """All flits of one direction at one place, with number and, for payload flits, how many came before them."""

    def __init__(self, path):
        self.data, self.flags, self.cycle = load(path)
        rem = remainders(self.data)
        self.flit = [Flit(d, r) for d, r in zip(self.data, rem)]


def receive(wire):
    """What a receiver has to do with the flits of `wire`: list of (index, keep) of the flits it shows, reports of a loss,
    and for each flit the count of those kept so far."""
    want, step, asked, newest = 0, False, False, None       # counts, not numbers
    shown, asks, kept = [], 0, []
    for i, f in enumerate(wire.flit):
        if wire.flags[i] & 12:                              # the link was stopped: anew, out of step; or nobody listens
            if wire.flags[i] & 4:
                step, asked, newest = False, False, None
            kept.append(want)
            continue
        valid, err = wire.flags[i] & 1, wire.flags[i] >> 1 & 1
        num = f.number
        good = bool(valid and not err and f.ok and num != 0)
        if good and num is None:                            # plain Ack flit: counted on
            num = (number_of(want - 1) if f.nop else number_of(want)) if step else None
        fits = good and not f.nop and num == number_of(want)
        first = f.kind == EXPL and f.s == number_of(want)
        show = bool(valid and not err and not f.nop and (step or first))
        same = good and num == number_of(want - 1)
        if show:
            shown.append((i, bool(fits)))
        if show and fits:
            want += 1
            step, asked, newest = True, False, None
        elif same:
            step, asked, newest = True, False, None
        else:
            step = False
            ahead = steps(num, number_of(want)) if good and num else None
            gap = ahead is not None and ahead < 127
            again = gap and newest is not None and (ahead < newest or (ahead == newest and not f.nop))
            if (not asked and (gap or not good)) or again:
                asks += 1
                asked = True
            if gap:
                newest = ahead
        kept.append(want)
    return shown, asks, np.array(kept, np.int64)


def check_run(work, slots, steady=True, trdy=True):
    """The files of one run from the first flit on. steady: no Retrain and no pause; trdy: the PHY took every flit at once.
    Returns what the counters of the two adapters have to show."""
    acc = [load(f"{work}/acc{s}.bin") for s in range(2)]
    out = [load(f"{work}/out{s}.bin") for s in range(2)]
    tx = [Wire(f"{work}/rtx{s}.bin") for s in range(2)]
    rx = [Wire(f"{work}/rrx{s}.bin") for s in range(2)]
    model = [receive(rx[s]) for s in range(2)]
    res = [{} for _ in range(2)]
    useful = np.r_[2:126, 128:254]
    # what each side has got acknowledged, by time
    news = []
    for s in range(2):
        count, when, upto = 0, [], []
        for i, f in enumerate(rx[s].flit):
            if rx[s].flags[i] == 1 and f.ok and f.kind in (ACK, NAK) and not f.zero:
                k = steps(f.s, number_of(count - 1))        # 0: nothing new; more than were accepted by then: not true, or old
                if count + k <= np.searchsorted(acc[s][2], rx[s].cycle[i], "left"):
                    count += k
                    when.append(rx[s].cycle[i]); upto.append(count)
        news.append((np.array(when, np.int64), np.array(upto, np.int64)))

    def acked(s, t):                                        # flits of side s known to have arrived, before cycle t
        when, upto = news[s]
        i = np.searchsorted(when, t, "left")
        return int(upto[i - 1]) if i else 0

    for s in range(2):
        o = 1 - s
        a_data, _, a_cycle = acc[s]
        # ---- what side s sends
        new, prev, nops, naks, again, told = 0, -1, 0, 0, 0, 0
        lag = []
        for i, f in enumerate(tx[s].flit):
            t, name = int(tx[s].cycle[i]), f"side {s}, flit {i} on the RDI:"
            need(f.ok and f.pid in (0, 3) and f.kind <= NAK and f.spare == 0, name, "header or CRC wrong")
            if f.kind != EXPL:                              # Ack, Nak: never more than has come, never less than before
                k = steps(f.s, number_of(told - 1))
                told = told + k if k <= 127 else -1
                have = model[s][2][:np.searchsorted(rx[s].cycle, t, "left")]
                need(0 <= told <= (have[-1] if len(have) else 0), name, "acknowledges", told, "of", have[-1:])
            naks += f.kind == NAK
            if f.nop:
                nops += 1
                need(not any(f.useful) and f.kind != EXPL, name, "NOP")
                if f.number is not None:                    # that of the last payload flit; after a stop one that has arrived
                    count = new - steps(number_of(new), f.number)
                    need(count == prev or (not steady and count < acked(s, t)), name, "NOP with number", f.number)
                continue
            num = f.number if f.number is not None else number_of(prev + 1)
            back = steps(number_of(new), num)
            count = new - back
            need(0 <= count < len(a_data) and back <= slots, name, "number", num)
            need(f.useful == a_data[count][useful].tobytes(), name, "content is not that of flit", count)
            if count != prev + 1:                           # a repeat; also forward, if it cuts one short that was partly heard
                need(count <= new and f.kind == EXPL, name, "jump from", prev, "to", count)
                need(count <= acked(s, t), name, "repeat begins with", count, "but flits from", acked(s, t), "on are missing")
                need(not trdy or not steady or count >= acked(s, t - 9), name, "repeat begins too early", count, acked(s, t - 9))
            if count == new:
                lag.append(t - int(a_cycle[count]))
                need(count - acked(s, t) < slots, name, "window")
                new += 1
            else:
                again += 1
            prev = count
        # ---- what side s hands over
        shown, asks, kept = model[s]
        flag, cyc = out[s][1], out[s][2]
        need(not (rx[s].flags & 8).any(), f"side {s}: flits come before the protocol layer listens")
        need(len(shown) == len(cyc), f"side {s}: {len(cyc)} flits on the FDI, expected {len(shown)}")
        for (i, keep), g, t, d in zip(shown, flag, cyc, out[s][0]):
            need(rx[s].cycle[i] + 2 == t and bool(g) != keep, f"side {s}: cycle {t}, cancel {g}, expected {not keep} for flit {i}")
            need((d == rx[s].data[i]).all(), f"side {s}: cycle {t}, flit altered")
        need(naks <= asks, f"side {s}: {naks} Naks for {asks} losses")
        got = out[s][0][flag == 0][:, useful]
        sent = acc[o][0][:, useful]
        need(got.shape == sent.shape and (got == sent).all(), f"side {s}: {len(got)} flits handed over, {len(sent)} sent to it, or not the same")
        need(new == len(a_data), f"side {s}: {new} of {len(a_data)} accepted flits sent")
        bad = sum(1 for g, f in zip(rx[s].flags, rx[s].flit) if not g & 12 and (g != 1 or not f.ok or f.zero))
        res[s] = {"tx": len(a_data), "rx": len(got), "nops": nops, "repeated": again, "crc": bad, "naks": naks, "asks": asks,
                  "lag": (min(lag), max(lag)) if lag else None, "cancel": int(flag.sum())}
    return res


# ---------------------------------------------------------------- sideband packets
def packets(words):
    """list of 32-bit words -> list of (header, data or None)"""
    out, i = [], 0
    while i < len(words):
        has = words[i] & 31 == 0b11011
        w = [int(x) for x in words[i:i + (4 if has else 2)]]
        out.append((w[0] | w[1] << 32, w[2] | w[3] << 32 if has else None))
        i += len(w)
    return out


def message(header, data):
    """name of a packet of the adapter after a check of everything in it"""
    def ones(x):
        return bin(x).count("1") & 1
    assert ones(header & (1 << 62) - 1) == header >> 62 & 1, "header parity"
    assert ones(data or 0) == header >> 63, "data parity"
    code, sub, info = header >> 14 & 255, header >> 32 & 255, header >> 40 & 0xFFFF
    assert header >> 29 & 7 == 1 and header >> 56 & 7 == 5, "source and destination"
    assert header & 0x18000000 == 0 and header >> 5 & 0x1FF == 0 and header >> 22 & 31 == 0 and header >> 59 & 7 == 0, "fields that are not used"
    assert (header & 31 == 0b11011) == (data is not None)
    name = {(1, 0): "cap", (3, 1): "req", (4, 1): "rsp", (0xFF, 0x51): "own", (4, 2): "no power state", (8, 1): "no parity test"}[code, sub]
    if name == "rsp" and info == 0xFFFF:
        return "wait", None
    if name == "own":
        return "own", info
    assert info == 0
    return name, data

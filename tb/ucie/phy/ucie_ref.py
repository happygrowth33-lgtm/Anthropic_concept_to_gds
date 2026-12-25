"""What the main band and the sideband of UCIe must look like, written without looking at the RTL.

The scrambler sequence comes from the polynomial alone, in long steps: the square of a polynomial over
GF(2) has the same terms at twice the distance, so a sequence that obeys P(x) obeys P(x^64) as well.
Bits of a lane are numpy arrays, first bit on the wire first. Lanes 0-63 data, 64-67 spare, 68 valid.
"""
import numpy as np

LANES, RED, UI, FLIT = 64, 4, 32, 256
VALID = LANES + RED                     # index of the valid lane
ALL = VALID + 1
TERMS = (0, 2, 5, 8, 16, 21, 23)        # x^23 + x^21 + x^16 + x^8 + x^5 + x^2 + 1
SEEDS = (0x1DBFBC, 0x0607BB, 0x1EC760, 0x18C0DB, 0x010F12, 0x19CFC9, 0x0277CE, 0x1BB807)
BURST, PERIOD = 8, 24                   # training pattern: words with data, words in all
NONE = 0xFF


def _slow(seed, n):
    """Register with feedback after stage 23, output there: bit by bit, as the drawing in the book has it."""
    d, out = [(seed >> i) & 1 for i in range(23)], np.zeros(n, np.uint8)
    for k in range(n):
        o = out[k] = d[22]
        d = [d[i - 1] ^ (o if i in TERMS else 0) if i else o for i in range(23)]
    return out


def sequence(lane, bits):
    """The first bits of the scrambler sequence of a lane."""
    step = 64
    first = _slow(SEEDS[lane % 8], 23 * step)
    o = np.zeros(max(bits, len(first)) + step, np.uint8)
    o[:len(first)] = first
    for n in range(len(first), bits, step):
        for t in TERMS[:-1]:
            o[n:n + step] ^= o[n - 23 * step + t * step:][:step]
    return o[:bits]


def scramble_table(words):
    """[lane 0-7][word][bit]"""
    return np.stack([sequence(k, words * UI).reshape(words, UI) for k in range(8)])


def flits_to_lanes(flits, scr):
    """flits: [n][256] bytes. Bits [64 lanes][n][32]: byte i of every 64 on lane i, scrambled with words 0..n-1."""
    n = len(flits)
    by_lane = flits.reshape(n, 4, LANES).transpose(2, 0, 1)                      # lane, flit, group
    bits = np.unpackbits(by_lane, axis=2, bitorder="little")
    return bits ^ np.stack([scr[l % 8][:n] for l in range(LANES)])


def repaired_pins(bad):
    """Which logical lane each pin carries. bad: lane numbers of broken pins. Returns {pin: lane} and the
    four entries of the map; None if there are more than two in one half. Spare pins are 64..67."""
    carry, table = {}, [NONE] * 4
    for h in range(2):
        b = sorted(x for x in bad if x // 32 == h)
        if len(b) > 2:
            return None
        base, top = 32 * h, 32 * h + 31
        order = [64 + 2 * h, *range(base, top + 1), 65 + 2 * h]                  # pins from left to right
        if not b:
            use = order[1:-1]
        elif len(b) == 1:                                                        # everything left of it one to the left
            use = [p for p in order[:-1] if p not in b]
        else:
            use = [p for p in order if p not in b]
        for lane, pin in zip(range(base, top + 1), use):
            carry[pin] = lane
        for k, x in enumerate(b):
            table[2 * h + k] = x
    return carry, table


def to_int(bits):
    """Bits, first one lowest, as an integer."""
    return int.from_bytes(np.packbits(np.asarray(bits, np.uint8).reshape(-1), bitorder="little").tobytes(), "little")


def to_bits(value, n):
    return np.unpackbits(np.frombuffer(int(value).to_bytes((n + 7) // 8, "little"), np.uint8), bitorder="little")[:n]


# ---------------------------------------------------------------- sideband
WITH_DATA = {0b00001, 0b00011, 0b00101, 0b01001, 0b01011, 0b01101, 0b10001, 0b11001, 0b11011, 0b11000}
WITHOUT = {0b00000, 0b00010, 0b00100, 0b01000, 0b01010, 0b01100, 0b10000, 0b10010, 0b10111}
PHY, ADAPTER = 0b110, 0b101             # destinations in the other die


def parity(x):
    return bin(x).count("1") & 1


def with_parity(header, data=None):
    """Fills bits 62 (header) and 63 (data) so that each group with its bit is even."""
    header &= (1 << 62) - 1
    return header | parity(header) << 62 | (parity(data) if data is not None else 0) << 63


def message(code, sub, info=0, data=None, src=0b010, dst=PHY):
    h = (0b11011 if data is not None else 0b10010) | code << 14 | src << 29 | sub << 32 | info << 40 | dst << 56
    return with_parity(h, data)


# Codes and names as in SidebandMessageEncodings.scala of the Berkeley stack. An answer has the code of its request
# with A instead of 5 as the last digit, for the messages of the RDI 02 instead of 01.
CLOCK = 0x5555555555555555
NAMES = {
    (0x91, 0x00): "SBINIT out of reset", (0x95, 0x01): "SBINIT done", (0xA5, 0x00): "MBINIT.PARAM configuration",
    (0xA5, 0x02): "MBINIT.CAL done", (0xA5, 0x04): "MBINIT.REPAIRCLK result", (0xA5, 0x0A): "MBINIT.REPAIRVAL result",
    (0x85, 0x03): "point test results", (0xA5, 0x12): "MBINIT.REPAIRMB apply repair", (0xA5, 0x13): "MBINIT.REPAIRMB end",
    (0xB5, 0x04): "MBTRAIN.SPEEDIDLE done", (0xB5, 0x09): "MBTRAIN.VALTRAINCENTER done", (0xB5, 0x19): "MBTRAIN.LINKSPEED done",
    (0xB5, 0x1C): "MBTRAIN.REPAIR apply repair", (0xC5, 0x01): "PHYRETRAIN start", (0xE5, 0x00): "TRAINERROR entry",
    (0x01, 0x01): "RDI Active", (0x01, 0x0A): "RDI LinkError", (0x01, 0x0B): "RDI Retrain"}
SETUP = ["SBINIT done", "MBINIT.PARAM configuration", "MBINIT.CAL done", "MBINIT.REPAIRCLK result", "MBINIT.REPAIRVAL result",
         "point test results", "MBINIT.REPAIRMB apply repair", "point test results", "MBINIT.REPAIRMB end"]
AT_SPEED = ["MBTRAIN.SPEEDIDLE done", "MBTRAIN.VALTRAINCENTER done", "point test results", "MBTRAIN.LINKSPEED done", "RDI Active"]
RETRAIN = ["RDI Retrain", "PHYRETRAIN start"] + AT_SPEED
# fields of MBINIT.PARAM, from MBInitSM.scala: 32 GT/s, a forwarded clock that never stops, module 0
PARAMETERS = 5 << 0 | 1 << 9


def read_message(h):
    """(is it a request, name, info) of a header from PHY to PHY; everything that is fixed is checked."""
    code, sub, info = h >> 14 & 255, h >> 32 & 255, h >> 40 & 0xFFFF
    assert h & 31 in (0b10010, 0b11011) and h >> 29 & 7 == 0b010 and h >> 56 & 7 == PHY, f"header {h:016x}"
    assert not h & (0x1FF << 5 | 0x7F << 22 | 7 << 59), f"reserved bits of {h:016x}"
    request = code == 0x01 or code & 15 in (1, 5)
    return request, NAMES[code if request else 0x01 if code == 0x02 else code - 5, sub], info

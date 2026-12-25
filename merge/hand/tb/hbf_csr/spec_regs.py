"""Registers of a channel for the tests: table 16 and sections 5.9.2.1 to 5.9.2.20 of the OCP HBF specification v0.7.0,
typed from its text. The design has a table of its own (rtl/hbf/gen_csr.py); neither is made from the other.

A field: (high bit, low bit, access, reset value, allowed values, line of the text version of the specification).
Access as printed there. Reset value None: "implementation specific", then PRODUCT below says what this base die shows.
Allowed values None: all.
"""

TABLE16 = [     # first byte, last byte, bytes, access of the host, symbol; lines 2882 to 2924
    (0x0000, 0x0007, 8, "R", "BUCCAP"),
    (0x0008, 0x000B, 4, "R", "VS"),
    (0x000C, 0x000F, 4, "R/W", "BUCC"),
    (0x0010, 0x0013, 4, "R", "BUCSTS"),
    (0x0014, 0x0017, 4, "R", "BUCR"),           # "R" here, but RW in 5.9.2.5, and it could not reset anything otherwise
    (0x0018, 0x001B, 4, "R", "TMON"),           # "R" here, RW in 5.9.2.6
    (0x001C, 0x0023, 8, "R", "SMEMSA"),
    (0x0024, 0x0033, 16, "R", "SMEMSZ"),
    (0x0034, 0x003B, 8, "R", "FIOSA"),
    (0x003C, 0x004B, 16, "R", "FIOSZ"),
    (0x004C, 0x0053, 8, "R", "SMSZ"),
    (0x0054, 0x005B, 8, "R", "VSTSZ"),          # "R" here, two fields are RW in 5.9.2.12
    (0x005C, 0x0063, 8, "R", "ESZ"),
    (0x0064, 0x0067, 4, "R", "ENC"),
    (0x0068, 0x00FF, 152, "R", "RSVD"),
    (0x0100, 0x013F, 64, "R/W", "TMR"),
    (0x0140, 0x0143, 4, "R", "LOCKOUT"),        # "R", but 8.3.4 lets the host write 0x01 to byte 0
    (0x0144, 0x0147, 4, "R", "MAXPEC"),
    (0x0148, 0x014B, 4, "R", "AVGPEC"),
    (0x014C, 0x014F, 4, "R", "REDCAP"),
    (0x0150, 0x0153, 4, "R/W", "TTTEMP"),
    (0x0154, 0x02FF, 428, "R", "RSVD"),
]
MOCS = [0x0, 0x7, 0x8, 0x9, 0xA, 0xB, 0xC, 0xD]
FIELDS = {
    "BUCCAP": [
        (63, 44, "RO", 0x0, None, 2932),
        (43, 40, "RO", None, [0, 1, 2, 3, 4], 2933),            # NCDU
        (39, 36, "RO", 0x1, [1], 2945),                         # NCBB
        (35, 32, "RO", None, MOCS, 2954),
        (31, 24, "RO", 0x0, range(1, 256), 2967),               # TO; its reset value is a reserved one
        (23, 16, "RO", None, range(1, 8), 2976),                # SSG, one bit per grade
        (15, 10, "RO", 0x0, None, 2983),
        (9, 8, "RO", None, None, 2984),                         # BCS
        (7, 6, "RO", None, [1, 2, 3], 2998),                    # WLS
        (5, 5, "RO", None, None, 3006),                         # SECS
        (4, 4, "RO", None, None, 3010),                         # SMEMS
        (3, 0, "RO", None, None, 3013),                         # VER
    ],
    "VS": [(31, 16, "RO", None, None, 3020), (15, 0, "RO", None, None, 3025)],
    "BUCC": [
        (31, 28, "RO", None, None, 3036),
        (27, 24, "RW", None, MOCS, 3038),
        (23, 16, "RW", None, [1, 2, 4], 3055),
        (15, 8, "RO", None, None, 3066),
        (7, 6, "RW", None, [1, 2], 3067),
        (3, 1, "RO", 0x0, None, 3074),
        (0, 0, "RW", 0x0, None, 3075),
    ],
    "BUCSTS": [
        (31, 4, "RO", 0x0, None, 3081),
        (3, 2, "RO", 0x0, [0, 1, 2], 3082),                     # SHST
        (1, 1, "RO", None, None, 3088),                         # BUCFS
        (0, 0, "RO", 0x0, None, 3094),                          # RDY
    ],
    "BUCR": [
        (31, 8, "RW", 0x0, None, 3111),                         # reads 0 always
        (7, 2, "RO", 0x0, None, 3116),
        (1, 0, "RW", 0x0, [0, 1, 2], 3117),
    ],
    "TMON": [(31, 2, "RO", 0x0, None, 3128), (1, 1, "RW", 0x0, None, 3129), (0, 0, "RW", 0x0, None, 3132)],
    "SMEMSA": [(63, 6, "RO", 0x0, None, 3145), (5, 0, "RO", 0x0, None, 3148)],
    "SMEMSZ": [(127, 96, "RO", 0x0, None, 3154), (95, 64, "RO", 0x0, None, 3163), (63, 32, "RO", 0x0, None, 3166),
               (31, 0, "RO", 0x0, None, 3169)],
    "FIOSA": [(63, 12, "RO", None, None, 3178), (11, 0, "RO", 0x0, None, 3182)],
    "FIOSZ": [(127, 96, "RO", None, None, 3189), (95, 64, "RO", None, None, 3192), (63, 32, "RO", None, None, 3195),
              (31, 0, "RO", None, None, 3198)],                 # "0x0" in the text, but these are the capacities
    "SMSZ": [(63, 32, "RO", None, None, 3206), (31, 16, "RO", 0x0, None, 3207), (15, 0, "RO", None, None, 3209)],
    "VSTSZ": [
        (63, 40, "RO", None, None, 3220),
        (39, 32, "RO", None, None, 3222),
        (31, 18, "RW", None, None, 3224),                       # printed as 31:16, but 17:16 is the unit
        (17, 16, "RW", None, [0, 1, 2], 3225),
        (15, 0, "RO", None, None, 3233),
    ],
    "ESZ": [(63, 48, "RO", None, None, 3241), (47, 32, "RO", None, None, 3243), (31, 16, "RO", None, None, 3245),
            (15, 0, "RO", None, None, 3248)],
    "ENC": [(31, 16, "RO", None, None, 3256), (15, 0, "RO", None, None, 3259)],
    "TMR": [(31, 8, "RW", None, None, 3266), (7, 0, "RW", None, [0, 1, 2, 3, 4, 5], 3270)],     # sixteen of them
    "LOCKOUT": [(31, 0, "RO", None, None, 3288)],
    "MAXPEC": [(31, 0, "RO", None, None, 3295)],
    "AVGPEC": [(31, 0, "RO", None, None, 3303)],
    "REDCAP": [(31, 1, "RO", 0x0, None, 3309), (0, 0, "RO", None, None, 3311)],
    "TTTEMP": [
        (31, 24, "RO", 0x0, None, 3319),
        (23, 23, "RW", None, None, 3321),
        (22, 16, "RW", None, None, 3322),
        (15, 15, "RW", None, None, 3329),
        (14, 8, "RW", None, None, 3331),
        (7, 7, "RO", 0x0, None, 3333),
        (6, 0, "RW", None, None, 3335),
    ],
}

# What this base die shows where the specification leaves it open, field by field in the order of FIELDS (None: given
# there), for 2**pl planes, 2**lb blocks of a plane, 2**bk pages of a block and 2**zb blocks of a plane in a zone.
# Sources: hbf_die.md 3.5 and errata.
PRODUCT = {
    "BUCCAP": [None, 2, None, 0x7, 1, 7, None, 3, 3, 0, 0, 1],      # 4 core dies, 256 commands (64 reads of each port), 500 ms, grades 1 to 3
    "VS": [0, 7],
    "BUCC": [0, 0x7, 4, 0, 1, None, None],                          # as BUCCAP; grade 3, wear levelling by the base die
    "BUCSTS": [None, None, 0, None],
    "FIOSA": [0, None],
    "SMSZ": [128, None, 1],
    "VSTSZ": [64, 16, 1, 1, 1],                                     # a snapshot of 64 bytes every minute, 16 are kept
    "ESZ": [16, 16, 1, 1],
    "ENC": [32, 64],
    "LOCKOUT": [0],
    "MAXPEC": [50_000],
    "TTTEMP": [None, 1, 80, 1, 48, None, 40],                       # 100, 84 and 80 C (errata 25 Dec 18:20)
}
TIMERS = {0: 1000 << 8 | 1, 1: 0}                                   # 1,000 us; the others are not used and read 0

VENDOR = [      # offset, name, bits that can be written, value after reset (None: from the hardware), what may be written
    (0x300, "VID", 0, 0x42460001, None),
    (0x304, "GEO_R1", 0, lambda pl, lb, bk, zb: 4, None),
    (0x308, "GEO_R2", 0, lambda pl, lb, bk, zb: 2 ** pl // 4, None),
    (0x30C, "GEO_R3", 0, lambda pl, lb, bk, zb: 2 ** bk, None),
    (0x310, "GEO_R4", 0, 64, None),
    (0x314, "GEO_R5", 0, lambda pl, lb, bk, zb: 2 ** pl, None),
    (0x318, "MAXDLU", 0, 64, None),
    (0x31C, "ZONES", 0, lambda pl, lb, bk, zb: 2 ** (lb - zb), None),
    (0x320, "ZONESZ", 0, lambda pl, lb, bk, zb: 2 ** (pl + bk + zb), None),
    (0x324, "ADMID", 0, 0x3FFF, None),
    (0x330, "RDCFG", 0x00000771, 0x530, None),
    (0x334, "BLKCFG", 0x00000031, 0x20, None),
    (0x338, "RDLIM", 0x000FFFFF, 500_000, None),
    (0x33C, "WRCFG", 0x00FFFFFF, 0x108040, [(23, 16, range(1, 256)), (15, 8, range(1, 256)), (7, 0, range(1, 65))]),
    (0x340, "THCFG", 0x00FFFFFF, 0xAD80D2, None),
    (0x344, "THPER", 0x00FFFFFF, 100_000, None),
    (0x348, "THGAP", 0xFFFFFFFF, 2048 << 16 | 21, None),
    (0x350, "STAT", 0, None, None),
    (0x354, "TEMP", 0, None, None),
    (0x358, "COPY", 0, None, None),
    (0x35C, "JOB", 0, None, None),
    (0x360, "PECNOW", 0, None, None),
    (0x364, "BLOCKS", 0, None, None),
    (0x368, "SPARE", 0, None, None),
    (0x370, "ISTAT", 0, None, None),
    (0x374, "IMASK", 0x00007FFF, 0, None),
    (0x378, "LOGKIND", 0x000007FF, 0x6EE, None),
    (0x37C, "CTRL", 0, 0, None),
    (0x380, "NERR", 0, None, None),
    (0x384, "NLINK", 0, None, None),
    (0x388, "NSNAP", 0, None, None),
    (0x38C, "NLOST", 0, None, None),
    (0x390, "TIME", 0, None, None),
    (0x394, "JOBZ", 0xFFFFFFFF, 0, None),
    (0x3F8, "SCRATCH", 0xFFFFFFFF, 0, None),
]
ACTS = {0x370, 0x37C}                   # a write does something although nothing is stored


class Word:
    """One 32-bit register: name, bits that can be written, value after reset (None: from the hardware), rules for the
    values of fields."""
    def __init__(self, off, name, mask, reset, rules, there=True, acts=False):
        self.off, self.name, self.mask, self.reset, self.rules = off, name, mask, reset, rules
        self.there = there                      # False: "reserved" in table 16
        self.acts = acts                        # writing it is not "access denied" although the mask is 0

    def write(self, old, new):
        """Value after a Register Write: every field that gets a value it may have is changed."""
        keep = 0
        for hi, lo, good in self.rules:
            if (new >> lo) & ((1 << hi - lo + 1) - 1) not in good:
                keep |= ((1 << hi - lo + 1) - 1) << lo
        m = self.mask & ~keep
        return old & ~m | new & m

    def clean(self, new):
        """Nothing in it is reserved: Set Feature takes it."""
        return not new & ~self.mask and self.write(0, new) == new


def words(pl=7, lb=6, bk=10, zb=1):
    """{offset: Word} for all of the first 1,024 bytes that exist."""
    out = {}
    for start, end, size, access, sym in TABLE16:
        assert end - start + 1 == size and start % 4 == 0
        if sym == "RSVD":
            for off in range(start, end, 4):
                out[off] = Word(off, sym, 0, 0, [], there=False)
            continue
        if sym == "TMR":
            for n in range(16):
                rule = [(7, 0, FIELDS["TMR"][1][4])] if n in TIMERS else []
                out[start + 4 * n] = Word(start + 4 * n, f"TMR{n}", 0xFFFFFFFF if n in TIMERS else 0, TIMERS.get(n, 0), rule)
            continue
        fields, given = FIELDS[sym], PRODUCT.get(sym)
        assert given is None or len(given) == len(fields), sym
        for w in range(size // 4):
            mask = value = 0
            rules, known = [], True
            for i, (hi, lo, acc, rst, good, line) in enumerate(fields):
                if hi < 32 * w or lo > 32 * w + 31:
                    continue
                n = hi - lo + 1
                v = given[i] if given and given[i] is not None else rst
                if sym == "FIOSZ":
                    v = 2 ** (pl + lb + bk) // 4
                if v is None:
                    known = False
                    v = 0
                assert acc == "RO" or rst is not None or v in (good or [v]), (sym, hi)
                bits = ((v << lo) >> (32 * w)) & 0xFFFFFFFF
                value |= bits
                if acc == "RW" and sym not in ("TMON",) and (sym, hi) != ("BUCR", 31):
                    mask |= (((1 << n) - 1) << lo) >> (32 * w) & 0xFFFFFFFF
                    if good:
                        rules.append((hi - 32 * w, lo - 32 * w, good))
            out[start + 4 * w] = Word(start + 4 * w, sym if size == 4 else f"{sym}+{4 * w}", mask, value if known else None, rules,
                                      acts=sym in ("BUCR", "TMON", "LOCKOUT"))
    for off, name, mask, reset, rules in VENDOR:
        assert off not in out
        out[off] = Word(off, name, mask, reset(pl, lb, bk, zb) if callable(reset) else reset, rules or [], acts=off in ACTS)
    return out


def check():
    """The table itself: no gap and no overlap below 0x300, sizes as printed."""
    at = 0
    for start, end, size, *_ in TABLE16:
        assert start == at, hex(start)
        at = end + 1
    assert at == 0x300
    for sym, fields in FIELDS.items():
        used = 0
        for hi, lo, *_ in fields:
            bits = ((1 << hi - lo + 1) - 1) << lo
            assert not used & bits, (sym, hi)
            used |= bits


check()
if __name__ == "__main__":
    for o, w in sorted(words().items()):
        if w.there:
            print(f"0x{o:03X} {w.name:10} rw {w.mask:08X} reset {'-' if w.reset is None else f'{w.reset:08X}'}")

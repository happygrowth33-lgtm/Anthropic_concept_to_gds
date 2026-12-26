"""Common to all tests of the firmware: the box, where things stand in memory, what has to come out. Used on the virtual controller (fw_virt.py) and in the simulation (test_firmware.py, test_care.py)."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from packets import CTL, KIND, Pkt, to
from tables import Table, expect

BOX = 0x1001FC00
MAGIC, AUTO = 0x31584F42, 0x4F545541
WORDS = ["magic", "version", "autorun", "cmd", "arg0", "arg1", "arg2", "arg3", "state", "done", "result", "stop", "step", "good", "repeated", "records", "waits", "step_cycles", "step_worst", "late", "tokens", "lost", "wishes", "blocks", "pages", "redone",
         "windows", "behind", "hot", "drops", "barks", "n_faults"]
AT = {n: BOX + 4 * i for i, n in enumerate(WORDS)}
FAULT, LOST = BOX + 0x80, BOX + 0x180
IDLE, PLAYS, LOADS, FAILED = 1, 2, 3, 4
PLAY, LOAD, FLASH_UP, WANT, RAW, RESET = 1, 2, 3, 4, 5, 6
E = dict(none=0, table=1, places=2, step=3, bad_step=4, dma=5, flash=6, trap=7, watchdog=8, pkt=9, tile=10, cmd=11, tokens=12)
WINDOW = 0x80000000
TABLE, NUMBERS, REQUESTS, LIST = 0x100000, 0x200000, 0x210000, 0x300000      # byte addresses in the window of half 0
CARE = 0x10000                                                               # first word of the buffers of the flash care in every port


def put_table(hbm, die, table, at=TABLE, care=0, requests=None, **k):
    """Table and request tables into memory, as a loader would do it; -> arguments of PLAY."""
    img = table.image(care=care, numbers=(WINDOW | NUMBERS) if requests else 0, requests=(WINDOW | REQUESTS) if requests else 0)
    hbm.write(die, 0, at // 64, img + bytes(-len(img) % 64))
    if requests: hbm.write(die, 0, REQUESTS // 64, requests.start_image())
    return WINDOW | at, die << 7


def packets_of(table, numbers):
    """Records of the steps with these numbers, in their order."""
    return [expect(e, n) for n in numbers for e in table.entries]


def same(sent, want, what=""):
    """Compares records; the extra bits of a record mean nothing (soc.md 5.3)."""
    a, b = [p for p in sent if p.kind == KIND["REC"]], want
    for i, (x, y) in enumerate(zip(a, b)):
        if (x.xm, x.ym, x.far, x.addr, x.data) != (y.xm, y.ym, y.far, y.addr, y.data):
            d = x.data ^ y.data
            raise AssertionError(f"{what} record {i} is wrong: masks {x.xm:x} {x.ym:x} queue {x.addr}, expected {y.xm:x} {y.ym:x} {y.addr}; words that differ {[k for k in range(16) if d >> 32 * k & 0xFFFFFFFF]}, there {[hex(x.data >> 32 * k & 0xFFFFFFFF) for k in range(16) if d >> 32 * k & 0xFFFFFFFF]}"
                                 f" expected {[hex(y.data >> 32 * k & 0xFFFFFFFF) for k in range(16) if d >> 32 * k & 0xFFFFFFFF]}")
    assert len(a) == len(b), f"{what} {len(a)} records were sent, expected {len(b)}"


def add_packet(counter, value, masks):
    from packets import ADDR, put
    return Pkt("ADD", masks[0], masks[1], put(ADDR["ADD"], counter=counter, value=value))


def zero_all():
    """Packets that set the counters of all nodes to 0: the first ones of a table that is played after another."""
    from tables import ALL_ENG, ALL_TILES, ALL_VECS
    return [reg_packet(4 * k, 0, m) for m in (ALL_TILES, ALL_VECS, ALL_ENG) for k in range(1, 64)]


def reg_packet(offset, value, masks, die=0):
    from packets import ADDR, EXTRA, put
    return Pkt("REG", masks[0], masks[1], put(ADDR["REG"], offset=offset >> 2, op=1), put(EXTRA["REG"], x=0, y=6, far=0, strobe=15), value)

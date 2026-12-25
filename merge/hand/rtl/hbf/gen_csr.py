#!/usr/bin/env python3
"""Registers of one HBF channel as data, and the constants of hbf_csr_pkg.sv made from it.

  python rtl/hbf/gen_csr.py           write rtl/hbf/hbf_csr_pkg.sv
  python rtl/hbf/gen_csr.py --check   exit 1 if the package is not up to date
  python rtl/hbf/gen_csr.py --table   print the register list for people who write firmware
  python rtl/hbf/gen_csr.py --json    the same for programs

Offsets are byte offsets in the MMIO space (table 16 of the OCP HBF specification v0.7.0), `line` is the line of the
text version of the specification (0: a register of this product). A field is
(high bit, low bit, name, access, reset value, line, meaning). Access: RO, RW, W1C (write 1 to clear),
W1S (write 1 to set, nothing clears it), WO (acts, reads 0). A reset value of None comes from the hardware.
The table that the tests use was typed separately (tb/hbf_csr/spec_regs.py); nothing in here is read by them.
"""
import json
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parent / "hbf_csr_pkg.sv"

REGS = [
    # offset, bytes, name, line, fields
    (0x000, 8, "BUCCAP", 2929, [
        (43, 40, "NCDU", "RO", 2, 2933, "core dies per channel, power of 2: 4"),
        (39, 36, "NCBB", "RO", 1, 2948, "2 page buffers per bank"),
        (35, 32, "MOCS", "RO", 7, 2954, "256 commands under way: the link hands on 64 reads of each port at a time, the others wait; writes: see MAXDLU"),
        (31, 24, "TO", "RO", 1, 2968, "longest wait for RDY in 500 ms; a stop ends a running Secure Erase early"),
        (23, 16, "SSG", "RO", 0x07, 2976, "speed grades 1, 2 and 3"),
        (9, 8, "BCS", "RO", 3, 2984, "bursts for reads and writes"),
        (7, 6, "WLS", "RO", 3, 2998, "wear levelling by the base die or by the host"),
        (5, 5, "SECS", "RO", 0, 3006, "no security functions"),
        (4, 4, "SMEMS", "RO", 0, 3010, "no scratchpad"),
        (3, 0, "VER", "RO", 1, 3014, "version of this structure"),
    ]),
    (0x008, 4, "VS", 3017, [
        (31, 16, "MJR", "RO", 0, 3020, "version 0.7"),
        (15, 0, "MNR", "RO", 7, 3025, ""),
    ]),
    (0x00C, 4, "BUCC", 3033, [
        (27, 24, "MOCS", "RW", 7, 3038, "commands under way; kept for the host, sets no limit here"),
        (23, 16, "SSG", "RW", 0x04, 3055, "speed grade: turns times into cycles of the channel clock"),
        (7, 6, "WLS", "RW", 1, 3067, "01 wear levelling by the base die, 10 by the host"),
        (0, 0, "EN", "RW", 0, 3074, "1: flash commands are taken. 1 -> 0: orderly stop, the tables are saved. What a stop has saved serves for one "
                                    "start: before the power goes again, write 1 and then 0, also if nothing was read or written (STAT.SAFE)"),
    ]),
    (0x010, 4, "BUCSTS", 3078, [
        (3, 2, "SHST", "RO", 0, 3082, "stop: 0 none, 1 under way, 2 done"),
        (1, 1, "BUCFS", "RO", None, 3088, "the core dies do not answer"),
        (0, 0, "RDY", "RO", None, 3094, "core dies and tables are ready, no stop, no severe throttling"),
    ]),
    (0x014, 4, "BUCR", 3107, [
        (31, 8, "BUCRC", "WO", 0, 3111, "0x484246 starts the reset"),
        (1, 0, "UCRST", "RW", 0, 3117, "00 PHY and adapter, 01 and AXI over UCIe, 10 channel"),
    ]),
    (0x018, 4, "TMON", 3125, [
        (1, 1, "LTMS", "RO", 0, 3130, "light throttling now; writes have no effect"),
        (0, 0, "CES", "W0C", None, 3133, "CATTRIP was high since power-up; write 0 to clear"),
    ]),
    (0x01C, 8, "SMEMSA", 3141, [(63, 6, "SMEMSA", "RO", 0, 3145, "no scratchpad")]),
    (0x024, 16, "SMEMSZ", 3150, [(127, 0, "SMEMSZA", "RO", 0, 3154, "no scratchpad")]),
    (0x034, 8, "FIOSA", 3174, [(63, 12, "FIOSA", "RO", 0, 3178, "flash starts at address 0")]),
    (0x03C, 16, "FIOSZ", 3184, [
        (127, 96, "FIOSZA4", "RO", None, 3189, "quarter of the channel in 4 KiB; every port reaches the whole channel"),
        (95, 64, "FIOSZA3", "RO", None, 3192, ""),
        (63, 32, "FIOSZA2", "RO", None, 3195, ""),
        (31, 0, "FIOSZA1", "RO", None, 3198, ""),
    ]),
    (0x04C, 8, "SMSZ", 3202, [
        (63, 32, "SIZE", "RO", 128, 3206, "bytes of the smart log"),
        (15, 0, "REV", "RO", 1, 3209, "its format"),
    ]),
    (0x054, 8, "VSTSZ", 3216, [
        (63, 40, "SIZE", "RO", 64, 3220, "bytes of a telemetry snapshot"),
        (39, 32, "COUNT", "RO", 16, 3222, "snapshots kept"),
        (31, 18, "VALUE", "RW", 1, 3224, "time between two snapshots, 0: none"),
        (17, 16, "UNIT", "RW", 1, 3225, "0 seconds, 1 minutes, 2 hours"),
        (15, 0, "REV", "RO", 1, 3233, "format"),
    ]),
    (0x05C, 8, "ESZ", 3237, [
        (63, 48, "UCIE_SIZE", "RO", 16, 3241, "bytes of an entry of the UCIe error log"),
        (47, 32, "HBF_SIZE", "RO", 16, 3243, "bytes of an entry of the HBF error log"),
        (31, 16, "UCIE_REV", "RO", 1, 3246, ""),
        (15, 0, "HBF_REV", "RO", 1, 3248, ""),
    ]),
    (0x064, 4, "ENC", 3252, [
        (31, 16, "UCIE", "RO", 32, 3257, "entries of the UCIe error log"),
        (15, 0, "HBF", "RO", 64, 3259, "entries of the HBF error log"),
    ]),
    (0x100, 4, "TMR0", 3261, [
        (31, 8, "VALUE", "RW", 1000, 3267, "time limit for the 64 parts of a 4 KiB write, 0: none. Counted in steps of 1,024 cycles, rounded "
                                           "up; at most 2^32 - 1 of them, 73 minutes at 1 GHz"),
        (7, 0, "UNIT", "RW", 1, 3272, "0 ns, 1 us, 2 ms, 3 s, 4 min, 5 h"),
    ]),
    (0x104, 4, "TMR1", 3261, [
        (31, 8, "VALUE", "RW", 0, 3267, "regular reads may wait so long for each other; at most 65,535 cycles"),
        (7, 0, "UNIT", "RW", 0, 3272, "as TMR0"),
    ]),
    (0x108, 56, "TMRX", 3261, [(447, 0, "RSVD", "RO", 0, 3267, "timers 2 to 15 are not used")]),
    (0x140, 4, "LOCKOUT", 3285, [
        (0, 0, "LOCK", "W1S", None, 3290, "write 1: the direct access port is dead until power goes (l. 3766)"),
    ]),
    (0x144, 4, "MAXPEC", 3292, [(31, 0, "PEC", "RO", None, 3295, "rated erase cycles of a block (l. 4621)")]),
    (0x148, 4, "AVGPEC", 3299, [(31, 0, "PEC", "RO", None, 3304, "average erase cycles of all blocks in use")]),
    (0x14C, 4, "REDCAP", 3306, [
        (0, 0, "REDUCED", "RO", None, 3310, "blocks have been retired: read the bitmap (ADMIN 0x0A). It is kept in the flash; if the stack may be without "
                                            "power for so long that the flash forgets (STAT.START = 5), keep a list of your own"),
    ]),
    (0x150, 4, "TTTEMP", 3316, [
        (23, 23, "SEV_EN", "RW", 1, 3320, "severe throttling on"),
        (22, 16, "STT", "RW", 80, 3322, "60 C + n/2: 100 C"),
        (15, 15, "LIGHT_EN", "RW", 1, 3329, "light throttling on"),
        (14, 8, "LTT", "RW", 48, 3331, "84 C"),
        (6, 0, "RTT", "RW", 40, 3334, "80 C"),
    ]),
    # ------------------------------------------------------------ this product
    (0x300, 4, "VID", 0, [
        (31, 16, "MARK", "RO", 0x4246, 0, "these registers are there"),
        (15, 0, "REV", "RO", 1, 0, "their version"),
    ]),
    (0x304, 4, "GEO_R1", 2557, [(31, 0, "DIES", "RO", None, 2557, "core dies (address calculation of 5.7)")]),
    (0x308, 4, "GEO_R2", 2558, [(31, 0, "BANKS", "RO", None, 2558, "banks (planes) of a die")]),
    (0x30C, 4, "GEO_R3", 2559, [(31, 0, "PAGES", "RO", None, 2559, "pages of a block")]),
    (0x310, 4, "GEO_R4", 2560, [(31, 0, "PIECES", "RO", 64, 2560, "64-byte pieces of a page")]),
    (0x314, 4, "GEO_R5", 2561, [(31, 0, "STRIPE", "RO", None, 2561, "pages from one page of a block to the next")]),
    (0x318, 4, "MAXDLU", 5158, [(31, 0, "UNITS", "RO", 64, 5158, "4 KiB writes that may be under way in the channel, with 992 write commands at most: "
                                                           "15 pages if they are sent as single 64-byte writes. One more gets 0x4")]),
    (0x31C, 4, "ZONES", 4963, [(31, 0, "COUNT", "RO", None, 4963, "zones of the channel")]),
    (0x320, 4, "ZONESZ", 4964, [(31, 0, "PAGES", "RO", None, 4964, "4 KiB pages of a zone")]),
    (0x324, 4, "ADMID", 1461, [
        (13, 0, "ID", "RO", None, 1461, "keep this AXI ID for ADMIN commands: one with another ID may wait until the flash commands of its port are "
                                        "answered, also if none of them has its ID"),
    ]),
    (0x330, 4, "RDCFG", 0, [
        (10, 8, "CECC_THR", "RW", 5, 0, "so many corrected bits in 64 bytes: advise a refresh; 7: never"),
        (6, 4, "MAX_LVL", "RW", 3, 0, "last read-retry stage"),
        (0, 0, "RETRY_HOST", "RW", 0, 0, "1: the host repeats a failed read (0x6), 0: the base die. In both cases: if one beat of a page says "
                                         "0x4, throw the whole page away"),
    ]),
    (0x334, 4, "BLKCFG", 0, [
        (5, 4, "LOST_LIMIT", "RW", 2, 0, "a block with so many lost pages gets another physical block when page 0 is written next; 0: never"),
        (0, 0, "KEEP", "RW", 0, 0, "1: a block can be read while the same contents are written again (refresh): they go to another physical "
                                   "block, also with BUCC.WLS = 10. The rewrite has to go on to the last page, or be ended with CTRL.RELEASE. "
                                   "With new contents take care: when it starts again at page 0, all pages behind show the contents from before "
                                   "the rewrite once more, also those that were answered as written. Read first what is still needed"),
    ]),
    (0x338, 4, "RDLIM", 0, [(19, 0, "READS", "RW", 500_000, 0, "more reads of a block than this: refresh it")]),
    (0x33C, 4, "WRCFG", 0, [
        (23, 16, "MAX_ERASE", "RW", 16, 0, "planes that may erase at a time"),
        (15, 8, "MAX_PROG", "RW", 128, 0, "planes that may program at a time"),
        (7, 0, "MAX_UNITS", "RW", 64, 0, "4 KiB writes that may be under way, 1 to 64"),
    ]),
    (0x340, 4, "THCFG", 0, [
        (23, 16, "PROP", "RW", 173, 0, "proportional part: share per 0.5 C, 1/1024"),
        (15, 8, "STEP", "RW", 128, 0, "integral part: share per 0.5 C and period, 1/65536"),
        (7, 0, "SHUT", "RW", 210, 0, "shutdown at this temperature, 0.5 C from 0 C; 0: never"),
    ]),
    (0x344, 4, "THPER", 0, [(23, 0, "PERIOD", "RW", 100_000, 0, "cycles between two steps of the temperature control. A step takes 40: with less "
                                                                        "than that one follows right behind the other")]),
    (0x348, 4, "THGAP", 0, [
        (31, 16, "MAX", "RW", 2048, 0, "largest gap between two senses in light throttling, cycles"),
        (15, 0, "MIN", "RW", 21, 0, "gap at full rate"),
    ]),
    (0x350, 4, "STAT", 5125, [
        (19, 19, "DEAD_LOG", "RO", None, 0, "the log did not answer"),
        (18, 18, "DEAD_BLK", "RO", None, 0, "the block management did not answer"),
        (17, 17, "DEAD_AON", "RO", None, 0, "the always-on registers did not answer"),
        (16, 16, "RESET", "RO", None, 0, "a reset has been asked for with BUCR"),
        (13, 13, "SAFE", "RO", None, 0, "the contents would survive a loss of power now: a stop has saved the tables"),
        (12, 10, "START", "RO", None, 0, "last start: 0 not finished, 1 new device, 2 tables loaded, data lost, 3 tables loaded, data kept, "
                                         "4 without loss of power, 5 no copy could be read, tables made new: bad and retired blocks and wear "
                                         "counts are forgotten, too, the host has to use its own list"),
        (9, 8, "SHST", "RO", None, 0, "as BUCSTS"),
        (7, 7, "RDWAIT", "RO", None, 0, "new values of RDCFG or TMR1 wait until no flash command is under way"),
        (6, 6, "STOP", "RO", None, 0, "a stop is wanted"),
        (5, 5, "SHUTDOWN", "RO", None, 0, "too hot, link goes down"),
        (4, 4, "SEVERE", "RO", None, 0, "severe throttling"),
        (3, 3, "LIGHT", "RO", None, 0, "light throttling"),
        (2, 2, "FATAL", "RO", None, 0, "as BUCSTS.BUCFS"),
        (1, 1, "EN", "RO", None, 0, "as BUCC.EN"),
        (0, 0, "RUN", "RO", None, 0, "core dies and tables are ready"),
    ]),
    (0x354, 4, "TEMP", 0, [
        (31, 16, "SHARE", "RO", None, 0, "share of the full rate that is allowed, 65535: all"),
        (7, 0, "TJ", "RO", None, 0, "0.5 C from 0 C: lowest flash die, 2 to 3 mm behind the edge at the compute die"),
    ]),
    (0x358, 4, "COPY", 0, [(31, 0, "NUMBER", "RO", None, 0, "newest saved copy of the tables")]),
    (0x35C, 4, "JOB", 0, [
        (31, 31, "ERASE", "RO", None, 0, "a Secure Erase runs. With CT 00 or 01 it takes the whole channel, whichever port asked"),
        (30, 30, "REMAP", "RO", None, 0, "a zone remapping runs; flash reads wait until it is over, also those of other zones"),
        (29, 28, "SE", "RO", None, 0, "last Secure Erase since power-up (its answer 0x0 only says that it has begun): 0 there was none, 1 runs, "
                                      "2 all blocks erased, 3 not all of them: a block failed, or a stop or reset came in between"),
        (27, 26, "CJ", "RO", 0, 0, "last job started with CTRL: 0 none, 1 runs, 2 done, 3 failed, or refused: another job runs, or CLEAR and "
                                   "RELEASE in one write"),
        (15, 0, "LEFT", "RO", None, 0, "blocks still to erase"),
    ]),
    (0x360, 4, "PECNOW", 3295, [(15, 0, "PEC", "RO", None, 3295, "most erase cycles any block has had")]),
    (0x364, 4, "BLOCKS", 0, [
        (31, 16, "BAD", "RO", None, 0, "physical blocks out of use"),
        (15, 0, "RETIRED", "RO", None, 0, "blocks of the host without a physical one"),
    ]),
    (0x368, 4, "SPARE", 0, [(2, 0, "MIN", "RO", None, 0, "spare blocks of the plane that has the fewest, 7: or more")]),
    (0x370, 4, "ISTAT", 0, [(14, 0, "CAUSE", "W1C", None, 0, "see the causes of the interrupt")]),
    (0x374, 4, "IMASK", 0, [(14, 0, "CAUSE", "RW", 0, 0, "1: this cause raises the interrupt")]),
    (0x378, 4, "LOGKIND", 0, [(10, 0, "KIND", "RW", 0x6EE, 0, "which events go into the HBF error log")]),
    (0x37C, 4, "CTRL", 0, [
        (3, 3, "RELEASE", "WO", 0, 0, "write 1: end unfinished rewrites (KEEP) in the zones of JOBZ, free the old blocks. Not together with CLEAR"),
        (2, 2, "CLEAR", "WO", 0, 0, "write 1: forget the lost pages of the zones of JOBZ. Not together with RELEASE; JOB.CJ tells how it went"),
        (1, 1, "FORGET", "WO", 0, 0, "write 1: clear the refresh map"),
        (0, 0, "SNAP", "WO", 0, 0, "write 1: take a telemetry snapshot"),
    ]),
    (0x380, 4, "NERR", 0, [(31, 0, "NUMBER", "RO", None, 0, "newest entry of the HBF error log, 0: none. An entry for a page that was read names no physical "
                                                                "block: its field is 0, which is also the number of a real one")]),
    (0x384, 4, "NLINK", 0, [(31, 0, "NUMBER", "RO", None, 0, "newest entry of the UCIe error log")]),
    (0x388, 4, "NSNAP", 0, [(31, 0, "NUMBER", "RO", None, 0, "newest telemetry snapshot")]),
    (0x38C, 4, "NLOST", 0, [(31, 0, "NUMBER", "RO", None, 0, "events that could not be written down")]),
    (0x394, 4, "JOBZ", 0, [(31, 0, "ZONES", "RW", 0, 0, "zones for the jobs of CTRL, one bit each")]),
    (0x390, 4, "TIME", 0, [(31, 0, "US", "RO", None, 0, "microseconds since power-up, low half")]),
    (0x3F8, 4, "SCRATCH", 0, [(31, 0, "DATA", "RW", 0, 0, "for the host, no effect")]),
]
ACCESS = {"RO", "RW", "W1C", "W1S", "W0C", "WO"}


def words():
    """Every 32-bit word: offset, name, writable bits, reset value of the storage, all fields in it."""
    out = []
    for off, size, name, line, fields in REGS:
        assert off % 4 == 0 and size % 4 == 0
        used = 0
        for hi, lo, f, acc, rst, _, _ in fields:
            assert acc in ACCESS and 0 <= lo <= hi < 8 * size, (name, f)
            bits = ((1 << (hi - lo + 1)) - 1) << lo
            assert not used & bits, f"{name}.{f} overlaps"
            assert rst is None or 0 <= rst < 1 << (hi - lo + 1), (name, f)
            used |= bits
        for w in range(size // 4):
            mask = value = 0
            parts = []
            for hi, lo, f, acc, rst, ln, _ in fields:
                h, l = min(hi, 32 * w + 31), max(lo, 32 * w)
                if h < l:
                    continue
                bits = ((1 << (h - l + 1)) - 1) << (l - 32 * w)
                parts.append((h - 32 * w, l - 32 * w, f, acc))
                if acc == "RW":
                    mask |= bits
                if rst is not None:
                    value |= ((rst >> (l - lo)) << (l - 32 * w)) & bits
            out.append((off + 4 * w, name + (f"_{w}" if size > 4 and size != 56 else ""), mask, value, parts, size == 56 and w > 0))
    offs = [o for o, *_ in out]
    assert len(set(offs)) == len(offs), "two registers at one offset"
    return out


def package():
    s = ["// Constants of the MMIO registers, written by gen_csr.py from its table. Do not edit by hand.",
         "//   A_x byte offset, W_x bits that can be written, I_x value after reset (the constant part of it)",
         "`default_nettype none", "package hbf_csr_pkg;"]
    for off, name, mask, value, parts, skip in words():
        if skip:
            continue
        s.append(f"    localparam logic [11:0] A_{name:<9} = 12'h{off:03X};")
        if any(a == "RW" for *_, a in parts):
            s.append(f"    localparam logic [31:0] W_{name:<9} = 32'h{mask:08X}, I_{name:<9} = 32'h{value:08X};")
        elif all(a in ("RO",) for *_, a in parts) and value:
            s.append(f"    localparam logic [31:0] I_{name:<9} = 32'h{value:08X};")
    # one bit per word: is there a register, can anything in it be written
    there = wr = 0
    for off, _, _, _, parts, _ in words():
        there |= 1 << off // 4
        if any(a != "RO" for *_, a in parts):
            wr |= 1 << off // 4
    s.append("    // one bit per word of the first 1,024 bytes")
    s.append(f"    localparam logic [255:0] IS_REG = 256'h{there:064X};")
    s.append(f"    localparam logic [255:0] IS_RW  = 256'h{wr:064X};")
    s += ["endpackage", "`default_nettype wire", ""]
    return "\n".join(s)


def main():
    if "--json" in sys.argv:
        print(json.dumps([dict(offset=o, bytes=b, name=n, line=ln, fields=[
            dict(zip(("high", "low", "name", "access", "reset", "line", "meaning"), f)) for f in fs])
            for o, b, n, ln, fs in REGS], indent=1))
    elif "--table" in sys.argv:
        for o, b, n, ln, fs in REGS:
            print(f"0x{o:03X} {n} ({b} bytes{f', l. {ln}' if ln else ''})")
            for hi, lo, f, acc, rst, _, txt in fs:
                print(f"    [{hi}:{lo}] {f} {acc} {'-' if rst is None else hex(rst)}  {txt}")
    elif "--check" in sys.argv:
        if not PKG.exists() or PKG.read_text() != package():
            sys.exit("hbf_csr_pkg.sv is not up to date: python rtl/hbf/gen_csr.py")
    else:
        PKG.write_text(package())


if __name__ == "__main__":
    main()

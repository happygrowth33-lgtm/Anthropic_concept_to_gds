#!/usr/bin/env python3
"""Second calculation of the numbers behind docs/design/hbf_ctl.md, made without looking at that page: how much has to be written again because
of read disturb, what the way over the NPU costs (link, HBM, energy, time), and at which conditions a copy engine in the base die would pay.

Everything per stack unless it says otherwise. Every input names its source; nothing here is measured."""
import json, sys
from pathlib import Path

# ------------------------------------------------------------------ inputs
CH, PLANES, PAGE, LINK = 16, 128, 4096, 192e9           # channels, planes per channel, bytes per page, B/s per channel and direction (OCP HBF 0.7.0)
BLOCK, SPARE_OF, BLOCKS = 1024, 4, 64                   # pages per block, spare blocks and blocks of the host per plane (rtl/hbf after a reset)
READS = 500e3                                           # reads of a block until it is written again (hbf_csr_regs after a reset; published: 1 million, 2611.36929)
TR, TP, TE = 2e-6, 75e-6, 3e-3                          # s: read a page, program a page (2607.10186), erase a block (assumed)
UNITS, ERASES = 64, 16                                  # pages of a channel that may be programmed, blocks that may be erased at a time (hbf_wr_core, WRCFG)
CAPACITY = BLOCKS * PLANES * CH * BLOCK * PAGE          # bytes of a stack for the host: 512 GiB
CYCLES = 100e3                                          # writes that a block stands (2611.36929)
HBM_PORT = 200e9                                        # B/s of the HBM port of a channel that only reads (docs/hbm_model.md); writes 256e9, taken as 200e9 here
PJ_READ, PJ_LINK, PJ_HBM_W, PJ_HBM_R, PJ_PHY = 8.0, 0.3, 2.9, 5.0, 0.9      # pJ per bit: flash read (2607.10186), link (2510.06513), HBM (docs/npu_hbf_design.md)
STACK_W = 197 + 30                                      # W of a stack at 3.07 TB/s
DAY = 86400.0
# mean rate of the reads over a whole step, TB/s per stack; length of a step and of the pause at its end, ms (results/whole_step.json, 16 dies, 4 stacks)
CASES = [("M4, full speed", 2.76, 138.31, 7.03), ("M4, heat limit, pinned experts", 0.596, 593.87, 7.81), ("V4.1-Flash, full speed", 2.243, 32.32, 2.06),
         ("V4.1-Flash, heat limit, pinned experts", 0.508, 38.65, 2.06), ("link full all the time", 3.072, 100.0, 5.0)]


def row(name, tbs, step, end, block=BLOCK, reads=READS, tp=TP, units=UNITS):
    senses = tbs * 1e12 / PAGE                          # page reads per s; a page that is read in two parts counts twice, that is not in here
    pages = senses * block / reads                      # pages to write per s
    r = dict(case=name, reads_tbs=tbs, share=block / reads, pages_s=pages, gbs=pages * PAGE / 1e9, blocks_s=pages / block)
    r["link_pct"] = 100 * pages * PAGE / (CH * LINK)    # of one direction; the same again in the other one
    r["hbm_pct"] = 100 * 2 * pages * PAGE / (CH * HBM_PORT)                 # once in, once out
    r["planes"] = pages * tp + pages / block * TE       # planes that are away because of it, of 2,048
    r["planes_pct"] = 100 * r["planes"] / (CH * PLANES)
    way = (2 * PJ_LINK + PJ_HBM_W + PJ_HBM_R + 2 * PJ_PHY) * 8e-12          # J per byte that a copy inside the base die does not need
    r["watt"] = pages * PAGE * way
    r["watt_no_hbm"] = pages * PAGE * 2 * PJ_LINK * 8e-12                   # if the page waits in a buffer of the NPU instead
    r["watt_flash_read"] = pages * PAGE * PJ_READ * 8e-12                   # both ways need this one
    per_ch = pages / CH * step * 1e-3                   # pages per channel and step
    r["pages_ch_step"] = per_ch
    r["window_need_ms"] = 1e3 * max(per_ch * tp / min(units, PLANES), per_ch / block * TE / ERASES)
    r["window_has_ms"] = end
    r["step_ms"] = step
    # one block, only in the pauses at the end of a step
    in_window = int(end * 1e-3 // (tp + 0.5e-6))        # one after the other on one plane
    r["steps_per_block"] = block / in_window if in_window else float("inf")
    r["life_years"] = CAPACITY * CYCLES / (pages * PAGE) / (365.25 * DAY)   # writes spread evenly over all blocks, whatever their size
    return r


def show(rows, keys):
    for k, text, f in keys:
        print(f"{text:66s}" + "".join(f"{f.format(r[k]):>16s}" for r in rows))


def main():
    rows = [row(*c) for c in CASES]
    print(f"{'':66s}" + "".join(f"{c[0][:15]:>16s}" for c in CASES))
    print(f"{'':66s}" + "".join(f"{c[0][15:30]:>16s}" for c in CASES))
    show(rows, [("reads_tbs", "read, TB/s, mean over a step", "{:.3f}"), ("gbs", "write again, GB/s", "{:.2f}"), ("pages_s", "pages per s", "{:,.0f}"), ("blocks_s", "blocks per s", "{:,.0f}"),
                ("link_pct", "link, % of each direction", "{:.3f}"), ("hbm_pct", "HBM port, % (once in, once out)", "{:.3f}"),
                ("planes", "planes that program or erase, of 2,048", "{:.1f}"), ("planes_pct", "  the same in %", "{:.2f}"),
                ("watt", "W that a copy inside the base die saves (link and HBM)", "{:.2f}"), ("watt_no_hbm", "  if the NPU keeps the page in a buffer instead of HBM", "{:.3f}"),
                ("watt_flash_read", "W for reading the pages in the flash (needed both ways)", "{:.2f}"),
                ("pages_ch_step", "pages per channel and step", "{:,.0f}"), ("window_need_ms", "ms of a step that the programs need, 64 at a time", "{:.2f}"),
                ("window_has_ms", "ms that the end of a step has", "{:.2f}"), ("steps_per_block", "steps until one block is through (end of a step only)", "{:.0f}"),
                ("life_years", "years until every block has had 100,000 writes", "{:.2f}")])
    print()
    # what the link and HBM take per page, against the time of a program
    one = PAGE / LINK * 1e9
    print(f"one page: {one:.1f} ns on the link per direction, {2 * PAGE / HBM_PORT * 1e9:.1f} ns of the HBM port, {TP * 1e9:,.0f} ns program. One channel's link can feed {TP * 1e9 / one:,.0f} planes, it has {PLANES}; "
          f"the write path lets {UNITS} program at a time = {UNITS * PAGE / TP / 1e9:.2f} GB/s per channel, all planes {PLANES * PAGE / TP / 1e9:.2f}")
    # most that can ever be written while the link is full with reads: planes that the reads leave over
    free = CH * PLANES - CH * LINK / PAGE * TR
    print(f"with the link full of reads {CH * LINK / PAGE * TR:,.0f} of {CH * PLANES:,} planes read; the other {free:,.0f} could program {free / TP * PAGE / 1e9:.1f} GB/s = {100 * free / TP * PAGE / (CH * LINK):.2f} % of a direction of the link: "
          "no number of reads per block makes copies a load for the link")
    need = CH * LINK / PAGE * BLOCK / (free / TP)
    print(f"  that is reached at {need:,.0f} reads per block of 1,024 pages; below that the flash itself is too slow, whoever copies")
    for tp in (75e-6, 30e-6, 10e-6, 3e-6):
        print(f"  program {tp * 1e6:4.0f} us: most {free / tp * PAGE / 1e9:7.1f} GB/s = {100 * free / tp * PAGE / (CH * LINK):5.2f} % of the link")
    print(f"writes that a stack stands in 5 years, evenly: {CAPACITY * CYCLES / (5 * 365.25 * DAY) / 1e9:.3f} GB/s on average = reads of "
          f"{CAPACITY / BLOCK * CYCLES * READS / (5 * 365.25 * DAY) / 1e12:.3f} TB/s")
    cap = CAPACITY
    print(f"refresh for retention: {cap / 2**30:.0f} GiB in 24 h = {cap / DAY / 1e6:.1f} MB/s, {cap / DAY / PAGE * TP:.3f} planes on average, {1e3 * cap / DAY * (2 * PJ_LINK + PJ_HBM_W + PJ_HBM_R + 2 * PJ_PHY) * 8e-12:.2f} mW over the NPU")
    print("\nrewriting rates named in the task, turned round: " + ", ".join(f"{g} GB/s = reads of {g / (BLOCK / READS) / 1e3:.2f} TB/s" for g in (0.8, 3.4)))
    print("\nwhat changes the picture (M4 at full speed):")
    for text, kw in (("as built", {}), ("1 million reads per block", dict(reads=1e6)), ("256 pages per block, 1 million reads", dict(block=256, reads=1e6)), ("128 pages at a time", dict(units=128)),
                     ("100,000 reads per block", dict(reads=1e5)), ("20,000 reads per block", dict(reads=2e4))):
        r = row(*CASES[0], **kw)
        print(f"  {text:40s} {r['gbs']:7.2f} GB/s, link {r['link_pct']:.2f} %, planes away {r['planes_pct']:6.2f} %, window needed {r['window_need_ms']:7.2f} of {r['step_ms']:.0f} ms, saved {r['watt']:.2f} W, {r['life_years']:.2f} years")
    if "json" in sys.argv[1:]:
        Path(sys.argv[2]).write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()

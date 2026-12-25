#!/usr/bin/env python3
"""Clock, area and power of the HBF base die, added up from its blocks: finished layout where there is one, else the calibrated quick estimate
(quick.py), else the size from synthesis.  ppa.py [--json file] [--md file]

The tree below says how often every block is there. Power is that of the flow's standard activity at 1 GHz: "mw" the logic, "mem_mw" the
memories, whose stand-ins charge one access in every cycle, used or not: an upper limit. It compares blocks with each other and is no statement on a
real load. For a block without any run the logic is taken from its cell area with the median of all others. The clock of the die is that of its slowest block."""
import json, re, statistics as st, sys
from pathlib import Path
LAY = Path(__file__).resolve().parent.parent
RD, WR = "read path", "write path"
# (block, how often in one channel, group, memories um2 when not in the run, cells um2 from synthesis or None, words)
CHANNEL = [
    ("ucie_adapter_wrap", 1, "link", 16 * 19.008 * 31.104, 7798, "UCIe adapter, CRC and retry"),
    ("hbf_link_dev", 1, "link", 0, None, "AXI over UCIe"),
    ("hbf_route", 1, "commands", 0, 9795, "Command routing"),
    ("hbf_rd_dir", 4, RD, 0, None, "Page lookup"),
    ("hbf_rd_port", 4, RD, 0, None, "Read port"),
    ("hbf_ecc_dec", 4, RD, 0, None, "ECC decoder"),
    ("hbf_rd_core", 1, RD, 575083, 2364 + 123 + 4 * 1283, "Crossbar, senses, fills, page buffers"),
    ("hbf_wr_ctl", 1, WR, 0, None, "Write path, control"),
    ("hbf_dat", 1, WR, 0, None, "Write path, data; command arbiter"),
    ("hbf_blk", 1, "management", 0, None, "Block management"),
    ("hbf_mgt", 1, "management", 35.424 * 58.752, 5938, "Registers, log, heat control"),
    ("hbf_boot", 1, "management", 0, 16052 - 9615 + 9615 / 8, "Start-up, saved tables"),
    ("hbf_base_die_ch", 1, "strip", 0, None, "Registers and repeaters between the blocks, sideband, crossings"),
    ("hbf_die_band", 0.5, "die", 0, None, "Wires between PHY and channel"),
    ("hbf_die_pins", 1, "die", 0, None, "Registers at the pins of the core dies"),
]
MEM_MW = {"ucie_adapter_wrap": 16 * 2 * 1.535, "hbf_mgt": 2 * 1.547}           # memories of blocks without a run: how many x energy of one cycle in the stand-in (pJ) x 1 GHz
INSIDE = {"hbf_wr_ctl": ["hbf_wr_dir"]}                     # macros that a block holds: their cells are added, their outline is no memory
DIE = [("hbf_die_aon", 1, "die", 0, None, "Always-on part, resets, power-up")]
STRIP, NCH, DIE_UM2 = 643.68 * 2488.32, 16, 10975 * 16000


def main():
    a = sys.argv[1:]; opt = lambda k: a[a.index(k) + 1] if k in a else None
    q = json.loads((LAY / "plan/quick.json").read_text())["blocks"]
    done = {}                                                # run -> last line "done" of the queue
    for l in (LAY / "events.log").read_text().splitlines():
        if m := re.match(r"\S+ (\S+): done: cells (.*)", l): done[m[1]] = dict((k, float(v)) for k, v in (x.rsplit(" ", 1) for x in ("cells " + m[2]).split(", ")) if re.fullmatch(r"-?[\d.]+", v))
    best = {}
    for x in q:                                              # in the order of time: the newest finished layout wins; without one the newest run with a clock tree or more
        f = x.get("finished") or {}
        if not (f.get("cell_um2") or x["cell_um2"]): continue            # just begun
        if x["step"] in ("synthesis",) and x["block"] in best: continue
        if x["step"] == "placement" and x["block"] in best and best[x["block"]]["step"] not in ("synthesis", "placement"): continue
        d = done.get(x["run"]) if f else None
        if not d and best.get(x["block"], {}).get("step") == "layout": continue        # a measured layout stays until a newer one is finished
        e = dict(run=x["run"], step="layout" if d else x["step"], cells=x["cells"], cell=f.get("cell_um2") or x["cell_um2"], macro=x["macro_um2"] or 0,
                 mw=f.get("mw") or x["mw"], mem_mw=x["mem_mw"], tt=(d or {}).get("fmax_mhz_TT") or x["mhz"], ss=(d or {}).get("fmax_mhz_SS"))
        best[x["block"]] = e
    last = {r["block"]: r for r in json.loads((LAY / "plan/ppa.json").read_text())["rows"]} if (LAY / "plan/ppa.json").exists() else {}
    ratio = st.median(v["mw"] / v["cell"] for v in best.values() if v["mw"] and v["cell"])
    slow = st.median(d["fmax_mhz_SS"] / d["fmax_mhz_TT"] for d in done.values() if "fmax_mhz_SS" in d)
    rows = []
    for block, n, group, mem, size, words in CHANNEL + DIE:
        if block not in best and size is None and block in last:                                  # its run was taken away to start anew: the last value stays
            o = last[block]; best[block] = dict(run=o.get("run"), step=o["state"], cells=o["cells"], cell=o["cell_um2"], macro=o["memory_um2"] - mem, mw=o["mw"], mem_mw=o.get("mem_mw", 0), tt=o["mhz_typical"], ss=None)
        e = dict(best[block]) if block in best else dict(run=None, step="size", cells=None, cell=size, macro=0, mw=None, mem_mw=MEM_MW.get(block, 0), tt=None, ss=None)
        if block in ("hbf_base_die_ch", "hbf_rd_core"): e["macro"] = 0                            # their blocks are counted one by one, the memories of hbf_rd_core stand in the list
        if e["step"] == "synthesis" and e["mw"] and e["mw"] > 3 * ratio * e["cell"]: e["mw"] = None  # wires of a core with macros are unknown before the placement
        for k in INSIDE.get(block, []):
            i = best[k]; e["cell"] += i["cell"]; e["mw"] += i["mw"]; e["macro"] -= 130.896 * 70.2; e["cells"] += i["cells"]
        if e["mw"] is None: e["mw"] = e["cell"] * ratio
        rows.append(dict(block=block, words=words, group=group, per_channel=n if (block, n, group, mem, size, words) in CHANNEL else 0, per_die=n * NCH if (block, n, group, mem, size, words) in CHANNEL else n,
                         state=e["step"], cells=e["cells"], cell_um2=e["cell"], memory_um2=e["macro"] + mem, mw=e["mw"], mem_mw=e["mem_mw"], mhz_typical=e["tt"], mhz_slow=e["ss"] or (e["tt"] and e["tt"] * slow), slow_measured=bool(e["ss"])))
    add = lambda k, f: sum((r[k] or 0) * r[f] for r in rows)
    ch = {k: add(k, "per_channel") for k in ("cell_um2", "memory_um2", "mw", "mem_mw")}; die = {k: add(k, "per_die") for k in ("cell_um2", "memory_um2", "mw", "mem_mw")}
    known = [r for r in rows if r["mhz_typical"] and r["block"] != "hbf_die_aon"]; worst = min(known, key=lambda r: r["mhz_typical"])
    out = dict(rows=rows, channel={**ch, "strip_um2": STRIP}, die={**die, "die_um2": DIE_UM2}, slowest=worst["block"], mhz_typical=worst["mhz_typical"], mhz_slow=min(r["mhz_slow"] for r in known), slow_factor=slow, mw_per_um2=ratio,
               share_of_channel_mw=dict(layout=sum(r["mw"] * r["per_channel"] for r in rows if r["state"] == "layout") / ch["mw"], estimate=sum(r["mw"] * r["per_channel"] for r in rows if r["state"] not in ("layout", "size")) / ch["mw"]))
    if opt("--json"): Path(opt("--json")).write_text(json.dumps(out, indent=1))
    md = ["| Block | in a channel | from | clock MHz, typical / slow corner | cells mm² | memories mm² | power of the logic mW | of the memories, upper limit mW |", "|---|---|---|---|---|---|---|---|"]
    n1 = lambda v, d=0: "" if v is None else f"{v:,.{d}f}"
    for r in rows:
        k = r["per_channel"] or 0; t = k or 1
        md.append(f"| {r['words']} (`{r['block']}`) | {n1(k, 0) if k != 0.5 else '½'} | {r['state']} | " + (f"{n1(r['mhz_typical'])} / {n1(r['mhz_slow'])}{'' if r['slow_measured'] else ' est.'}" if r["mhz_typical"] else "") + f" | {n1(r['cell_um2'] * t / 1e6, 4)} | {n1(r['memory_um2'] * t / 1e6, 3) if r['memory_um2'] else ''} | {n1(r['mw'] * t, 1)} | {n1(r['mem_mw'] * t, 1) if r['mem_mw'] else ''} |")
    md += [f"| **One channel** | | | {n1(out['mhz_typical'])} / {n1(out['mhz_slow'])} | **{ch['cell_um2'] / 1e6:.3f}** | **{ch['memory_um2'] / 1e6:.3f}** | **{ch['mw']:.0f}** | **{ch['mem_mw']:.0f}** |",
           f"| **Base die, 16 channels** | | | | **{die['cell_um2'] / 1e6:.2f}** | **{die['memory_um2'] / 1e6:.2f}** | **{die['mw'] / 1e3:.2f} W** | **{die['mem_mw'] / 1e3:.2f} W** |"]
    text = "\n".join(md)
    if opt("--md"): Path(opt("--md")).write_text(text + "\n")
    print(text); print(f"\nstrip {STRIP / 1e6:.3f} mm², cells and memories fill {100 * (ch['cell_um2'] + ch['memory_um2']) / STRIP:.0f} %; die {DIE_UM2 / 1e6:.1f} mm², of it {100 * (die['cell_um2'] + die['memory_um2']) / DIE_UM2:.0f} %; slowest: {out['slowest']}; slow corner = {slow:.3f} x typical; "
          f"{ratio * 1e3:.1f} uW per um2; share of the channel's power from finished layouts {100 * out['share_of_channel_mw']['layout']:.0f} %, quick estimates {100 * out['share_of_channel_mw']['estimate']:.0f} %")


main()

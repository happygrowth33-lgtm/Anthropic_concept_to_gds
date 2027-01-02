#!/usr/bin/env python3
"""The parts of the package simulator against the runs of the circuits: channel with staging and tiles, port of HBM with its controller, expert engine.

    python3 model/sim/check_parts.py            prints every row with its error and writes results/package_sim_parts.json

Nothing is fitted per row. The pipelines of the link are fitted once (15 cycles), and two values of the port to results of tb/hbm: what a change from writes to attention blocks costs on top of the
turn-around (k_turn), and that a write phase ends with a whole row. The row "settings of then" uses equal phases of 128 pairs, as the controller had them
when results/hbm_efficiency.json was measured.
"""
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import ROOT, sim  # noqa: E402

RES = ROOT / "results"
START = {"m4": dict(start=2800, live_lead=1), "v41f": dict(start=2800, live_lead=2)}      # start of the experts as in the first runs of tb/perf: tile B begins 2.8 us after the last choice; cfg_lead of the two models
M4 = dict(pages=[158, 79], grps=[20, 14], words=[504, 360], rows=2)
V41F = dict(pages=[48, 24], grps=[9, 10], words=[340, 153], rows=2)
CCDL4 = dict(g_rr=4, g_turn_rw=33 - 2)                                          # reads of one bank group without the longer distance
OUT = []


def add(part, source, what, measured, simulated, unit="GB/s"):
    OUT.append(dict(part=part, source=source, what=what, unit=unit, measured=measured, simulated=round(simulated, 4), off=round(simulated / measured - 1, 4) if measured else None))


def layer_words(m, n):
    return n * sum(m["pages"]) * 64


def rows(name):
    d = json.loads((RES / name).read_text())
    return d if isinstance(d, list) else [r for v in d.values() if isinstance(v, list) for r in v]


def channel(r, m, **more):
    n = r["experts"]
    k = dict(m, ne=n, pins=r.get("res", 0) or 0, layers=r["layers"], att=r["att"] * r["layer_us"], first=r["first"] * r["layer_us"], stage=r["stage"], simple=1, hrate=r["hbm_gbs"], hlat=150,
             part_slots=r.get("slots") or 64, ring=round(r["ring_mb"] * 1e6 / 256), tr=r["tr_ns"] + r["tr_wl"] + r["tr_blk"] / 50, planes=r["planes"], rows=max(r["tokens"], 1))
    if r.get("hot"):
        k.update(hot=r["hot"], lots=r["lots"])
    if r.get("nil"):
        k["nil"] = r["nil"]
    return sim("channel", **{**k, **more})


def channels():
    files = [("m4_ROWS2_HA_W17_gap_a", M4), ("m4_ROWS2_HA_W17_gap_b", M4), ("m4_ROWS2_HA_W17_hbm", M4), ("m4_ROWS2_HA_W17_ring", M4), ("m4_ROWS2_HA_W17_first", M4), ("m4_ROWS2_HA_W17_first_big", M4),
             ("m4_ROWS2_HA_W17_v41f", V41F), ("m4_ROWS2_HA_W17_res_v41f", V41F), ("m4_ROWS2_HA_W17_res_v41f_half", V41F), ("m4_ROWS2_HA_W18_PART_LG6_slots6", V41F),
             ("m4_ROWS2_HA_W18_PART_LG7_slots7", V41F), ("m4_ROWS2_HA_W17_skew_a", M4), ("m4_ROWS2_HA_W17_MEM_LG21_3us_seq0", M4), ("m4_ROWS2_HA_W17_MEM_LG21_3us_seq1", M4)]
    for f, m in files:
        for r in rows(f + ".json"):
            more = dict(seq=0) if f.endswith("seq0") else {}
            if "slots6" in f or "slots7" in f:
                more["part_slots"] = 64 if "slots6" in f else 128
            s = channel(r, m, **more)
            name = f"{r['model']} {r['case']}" + (f" first {r['first']}" if r["first"] else "") + (f" {r['res']} of {r['experts']} experts in HBM" if r.get("res") else "")
            if "slots" in f:
                name += f" {more['part_slots']} part slots"
            if r["tr_ns"] != 2000:
                name += f" read time {r['tr_ns'] / 1000:g} us" + (", every expert in one piece" if more.get("seq") == 0 else "")
            add("channel", f, name, r["hbf_gbs"], s["gbs"])
            if r["staged_share"] > .02:
                add("channel", f, name + ": part through the ring", r["staged_share"], s["staged"], "of the weights")


def full():
    """One channel with all its circuits, controller, attention and flash cells: results/perf_channel.json of tb/perf (the runs that are there)."""
    if not (RES / "perf_channel.json").exists():
        return
    for r in json.loads((RES / "perf_channel.json").read_text()):
        if not r["layer_us"]:                                                             # a run of one layer: no layer before it from whose end its time could count
            continue
        s, m, n = r["setting"], M4 if r["setting"]["model"] == "m4" else V41F, len(r["layer_us"])
        k = dict(m, ne=s["experts"], pins=s["resident"], all_experts=384, tokens=s["tokens"], choices=s["choices"], choose=s["tokens"] * s["choices"], rows=32, simple=0, share=s["k_share"] / 256, tr=s["tr"], planes=s["planes"],
                 ring=s["ring_words"], pauses=[p / 1000 for p in s["pause_cycles"]], blocks=s["attention_blocks"], layers=s["layers"], retry=s["shift_pm"] / 1000)
        name = f"{r['name']}: {s['experts']} experts of {s['model']}" + (f", {s['resident']} in HBM" if s["resident"] else "") + (f", read time {s['tr'] / 1000:g} us" if s["tr"] != 2000 else "") + (
            f", second read for {s['shift_pm']} of 1,000 pages" if s["shift_pm"] else "")
        for how, more in (("", START[s["model"]]), (" (every part live at once)", dict(start=300))):
            got = [sim("channel", **k, **more, seed=i) for i in range(1, 6)]
            mean = lambda f: statistics.mean(f(g) for g in got)
            add("full channel", "perf_channel", name + ": time of a layer" + how, r["layer_us_mean"], mean(lambda g: (g["ends_us"][-1] - g["ends_us"][-1 - n]) / n), "us")
            add("full channel", "perf_channel", name + ": part through the ring" + how, r["staged"], mean(lambda g: g["staged"]), "of the weights")


def with_controller():
    d = json.loads((RES / "hbm_m4.json").read_text())
    for key, v in d.items():
        if "RATE9375" not in key or "try" in key:
            continue
        r, h = v["m4"][0], v["hbm"]
        s = channel(r, M4, simple=0, kload=int(h["k_load"] > 0), share=h["k_share"] / 256, **(CCDL4 if h["preset"] else {}))
        name = f"{'fast' if h['preset'] else 'slow'} columns, {r['case'].split('_')[0]}" + (", attention as fast as possible" + (", rows in order" if h["k_seq"] else "") if h["k_load"] else "")
        name += f", share {h['k_share']}/256" if h["k_share"] else ""
        add("channel with HBM4 controller", "hbm_m4", name, r["hbf_gbs"], s["gbs"])
        if h["words_attention"]:
            add("channel with HBM4 controller", "hbm_m4", name + ": blocks of attention", round(h["words_attention"] * 256 / h["cycles"], 1), s["k_gbs"])


def port():
    d = json.loads((RES / "hbm_efficiency.json").read_text())
    cases = dict(write_only=dict(w=1), read_only=dict(r=1), write_read_1_1=dict(w=1, r=1), blocks_only=dict(k=32), ring_205=dict(w=.4004, r=.4004), ring_205_blocks=dict(w=.4004, r=.4004, k=32),
                 ring_205_blocks_share_20=dict(w=.4004, r=.4004, k=32, share=51 / 256), write_205_blocks=dict(w=.8008, k=32), read_205_blocks=dict(r=.8008, k=32), all_as_fast_as_possible=dict(w=1, r=1, k=32))
    for preset, more in (("9375_slow", {}), ("9375_ccdl4", CCDL4)):
        for name, k in cases.items():
            m, s = d[preset][name], sim("port", r_len=128, **k, **more)
            for what in ("write", "read", "attention"):
                if m[what]:
                    add("port, settings of then", "hbm_efficiency", f"{preset[5:]} {name}: {what}", m[what], s[what])
    for r in json.loads((ROOT / "model/step/hbm_share.json").read_text()):
        if not r["k_seq"] and r["w_rate"] == 192:
            s = sim("port", w=.75, k=32, share=r["k_share"] / 256)
            for what in ("write", "attention"):
                add("port, settings of today", "model/step/hbm_share", f"write 192, share {r['k_share']}/256: {what}", r[what], s[what])


def link():
    """Flits and credits of a module, and planes with a link in front of them. One value is fitted: 15 cycles in the pipelines of both ends; a lost flit costs 17 cycles."""
    d = json.loads((RES / "link_bandwidth.json").read_text())["cases"]
    for n in (1, 2, 3, 4):
        name = f"read_bursts_{n}_port" + "s" * (n > 1)
        add("link", "link_bandwidth", f"bursts of 4 KiB on {n} ports", d[name]["read_GBps"], sim("link", ports=n)["gbs"])
    for w in (5, 11, 20, 30, 40, 50, 60, 83):
        add("link", "link_bandwidth", f"wires of {w} cycles", d[f"read_bursts_wire_{w}"]["read_GBps"], sim("link", wire=w)["gbs"])
    for n in (1000, 200):
        add("link", "link_bandwidth", f"one flit in {n} lost", d[f"read_bursts_one_flit_in_{n}_lost"]["read_GBps"], sim("link", lost=n, again=17)["gbs"])
    for r in rows("link_stack.json"):
        if r["modules"] == 16 or r["gts"] == 8:
            s = sim("channel", **M4, nl=4, ne=4, layers=3, stage=0, simple=1, link=d["read_bursts_4_ports"]["read_GBps"] * r["gts"] / 32, tr=r["tr_ns"], planes=r["planes_per_channel"])
            add("planes and link", "link_stack", f"{r['modules']} modules, {r['gts']} GT/s, tR {r['tr_ns'] / 1000:.0f} us: a module", r["module_gbs"], s["gbs"])


def engine():
    for r in json.loads((RES / "engine_speed.json").read_text()):
        if not r["model"] in ("m4", "v41f"):
            continue
        m = {**(M4 if r["model"] == "m4" else V41F), "rows": r["rows"]}
        lay = layer_words(m, r["experts"])
        got = [sim("channel", **m, ne=r["experts"], layers=r["layers"] + 1, att=r["pause"] * r["layer_us"], first=r["pause"] * r["layer_us"], simple=1, hrate=205, hlat=150, part_slots=r["part_slots"], ring=round(r["ring_layers"] * lay),
                   channels=r["channels"], tokens=r["tokens"], choices=r["choices"], all_experts=384, seed=s) for s in (1, 2, 3)]
        us = statistics.mean((g["ends_us"][-1] - g["ends_us"][0]) / (len(g["ends_us"]) - 1) for g in got)
        name = f"{r['model']} {r['experts']} experts, {r['tokens']} tokens, {r['route']}"
        add("expert engine", "engine_speed", name + ": time of a layer", r["measured_layer_us"], us, "us")
        for a, b in (("through_ring", "staged"), ("hbm_gbs", "hbm_gbs"), ("tile_a", "tile_a"), ("tile_b", "tile_b"), ("most_ring_mb", "ring_mb")):
            add("expert engine", "engine_speed", f"{name}: {a}", r[a], statistics.mean(g[b] for g in got), "GB/s" if a == "hbm_gbs" else "MB" if a == "most_ring_mb" else "of the time" if "tile" in a else "of the weights")


def everything():
    channels(), with_controller(), full(), port(), link(), engine()
    return OUT


if __name__ == "__main__":
    for r in everything():
        print(f"{r['part'][:30]:30s} {r['source'][:34]:34s} {r['what'][:86]:86s} {r['measured']:9.3f} {r['simulated']:9.3f} {100 * r['off']:+7.1f} % {r['unit']}")
    for p in dict.fromkeys(r["part"] for r in OUT):
        e = sorted(abs(r["off"]) for r in OUT if r["part"] == p and r["unit"] in ("GB/s", "us"))
        print(f"{p}: {len(e)} rates or times, error in the middle {100 * statistics.median(e):.1f} %, nine of ten below {100 * e[min(len(e) - 1, int(.9 * len(e)))]:.1f} %, worst {100 * e[-1]:.1f} %")
    (RES / "package_sim_parts.json").write_text("[\n" + ",\n".join(" " + json.dumps(r) for r in OUT) + "\n]\n")

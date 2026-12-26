"""rounds.py: more numbers for docs/design/dma.md, on the program of `run.py rates` (128 planes, 1,024 pages per block, real strip, models of flash and HBM).

    python tb/soc/dma/rounds.py windows     weights while blocks are written again in windows with several pages per plane          ROUNDS=4 W=1 UNITS=128
    python tb/soc/dma/rounds.py times       weights while single pages are written again at random times, so that programs overlap  W=0.2,1,2,4 N=30
    python tb/soc/dma/rounds.py kv          a list of 12 scattered pages (keys and values of a layer), alone and beside the weights  SHARES=4,16,64,255

W: pages written for 100 pages of weights read. UNITS: pages that the base die holds at a time (today 64, planned 128). Results also go to $RATES."""
import json, math, os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ref_dma as ref, run, test_dma as t

UNITS, RING, FAR = int(os.environ.get("UNITS", 128)), 1 << 13, 1 << 20


def say(**x):
    print(f"{x['what']}: {x['value']} {x['unit']}  " + str({k: v for k, v in x.items() if k not in ("what", "value", "unit")}), flush=True)
    if os.environ.get("RATES"):
        f = Path(os.environ["RATES"])
        f.write_text(json.dumps((json.loads(f.read_text()) if f.exists() else []) + [x], indent=1) + "\n")


def percents(some):
    return [float(x) for x in os.environ.get("W", some).split(",")]


def windows(sim):
    for r in [int(x) for x in os.environ.get("ROUNDS", "1,4").split(",")]:
        for w in percents("1"):
            n = t.PLANES * r
            step = int(n / w * 100)                             # pages of weights per window
            long = r * (90_000 if UNITS >= t.PLANES else 180_000) + 60_000
            half = -(step // 2) * 16
            m = t.measure(sim, f"rounds_{UNITS}_{r}_{w}", [ref.Command(1, FAR + t.PLANES, RING, n, win=1, at=half)], t.weights(step), [(half, long, long)], units=UNITS, open=UNITS)
            a, z = m["opens"][0][0], max(p[2] for p in m["prog"])
            say(what=f"weights while {w:g} % as many pages are written again, windows of {r} pages per plane, {UNITS} at a time", value=round(t.gbs(m["words"], m["last"] - m["first"]), 2), unit="GB/s", words=m["words"],
                cycles=m["last"] - m["first"], pages=len(m["prog"]), window_us=round((z - a) / 1000, 1), us_per_page_of_a_plane=round((z - a) / 1000 / r, 1), command=f"UNITS={UNITS} ROUNDS={r} W={w:g} python tb/soc/dma/rounds.py windows")


def times(sim):
    """The commands come at random times, as many as w asks for at the rate that is expected: x of 192 GB/s, the share of the time in which no plane programs, x = exp(-w R T x)."""
    full, last, n = 192 / 4096, 77_000, int(os.environ.get("N", 30))         # pages of weights in a cycle, cycles of a page with its program
    for w in percents("0.2,1,2,4"):
        a, x, y = w / 100 * full * last, 0.0, 1.0
        for _ in range(60):
            m = (x + y) / 2
            x, y = (m, y) if m < math.exp(-a * m) else (x, m)
        span = int(n / (w / 100 * full * x))
        g = t.rng(int(w * 10), 11)
        at = sorted(int(v) for v in g.integers(3000, span, n))
        cmds = [ref.Command(1, FAR + (2 + 2 * i << 7) + int(g.integers(t.PLANES)), RING + 16 * i, 1, tag=i, at=v) for i, v in enumerate(at)]
        m = t.measure(sim, f"times_{w}", cmds, t.weights(int(n / w * 100)), share=255)
        done = sum(p[1] < m["last"] for p in m["prog"])
        say(what=f"weights while pages are written again at random times, aim {w:g} % of the pages read", value=round(t.gbs(m["words"], m["last"] - m["first"]), 2), unit="GB/s", expected=round(192 * x, 2),
            really_percent=round(100 * done * 16 / m["words"], 3), words=m["words"], cycles=m["last"] - m["first"], pages=done, command=f"N={n} W={w:g} python tb/soc/dma/rounds.py times")


def kv(sim):
    """From the command to the answer."""
    def order(i, at):
        its = [(FAR + 128 * (2 + 12 * i + j) + 37 * j % 128, RING + 16 * (12 * i + j), 0, 0) for j in range(12)]
        return ref.Command(0, 0, (1 << 21) + i, 12, tag=i, items=its, at=at), ref.list_words((1 << 21) + i, its, 12)
    c, hbm = order(0, 300)
    m = t.measure(sim, "kv_alone", [c], hbm=hbm, share=255)
    say(what="12 scattered pages as one list, flash -> HBM, no stream", value=round((m["ends"][0][1] - m["given"][0]) / 1000, 2), unit="us", command="python tb/soc/dma/rounds.py kv")
    for share in [int(x) for x in os.environ.get("SHARES", "4,16,64,255").split(",")]:
        cs, hbm, pages = [], {}, 4800
        for i in range(3):                                      # after a quarter, a half, three quarters of the weights
            c, h = order(i, -(pages // 4 * (i + 1)) * 16)
            cs.append(c); hbm |= h
        m = t.measure(sim, f"kv_{share}", cs, t.weights(pages), hbm=hbm, share=share)
        us = [(m["ends"][i][1] - m["given"][i]) / 1000 for i in range(3)]
        say(what=f"12 scattered pages as one list beside the stream, share {share}", value=round(max(us), 2), unit="us", all=[round(u, 2) for u in us], stream=round(t.gbs(m["words"], m["last"] - m["first"]), 1),
            command=f"SHARES={share} python tb/soc/dma/rounds.py kv")


if __name__ == "__main__":
    dict(windows=windows, times=times, kv=kv)[sys.argv[1]](run.build(dict(PL_LG=7, BLK_LG=10), []))

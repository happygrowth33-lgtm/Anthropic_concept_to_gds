#!/usr/bin/env python3
"""What it costs to write worn blocks again the way the circuits do it now: python3 model/sim/care.py

The package simulator (rows "no writes" of results/package_sim.json) gives the length of a step and its window: the time from the end of the last experts of a step to the moment
when the ring of the next one has to begin to fill. This script plays the writes of one channel into such windows, step after step, by the rules of the controller program and of the
copy engine (docs/design/ctl.md section 7, docs/design/dma.md, sw/ctl/care.c). All channels read the same number of pages, so they all do the same at the same time.

  - A row of 128 blocks, one per plane, is written in chunks of 8 pages per block; one chunk is under way at a time, the next one follows when it has been answered.
  - 64 pages at a time take 77 us, the first ones of a chunk are 21 us on their way. Page 0 of a block needs an erase before it: 3 ms, 16 planes at a time.
  - A page starts only if 78 us of the window are left, a page 0 only if 3.08 ms are left. Nothing overtakes a page 0 that waits.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from package_sim import BEST, FILE, M4, V41F, duties, load, save  # noqa: E402
from dataclasses import replace  # noqa: E402
from model.step import modelfile as mf  # noqa: E402

PLANES, PAGES, CHUNK = 128, 1024, 8
PROGRAM, WAY, ERASE = 77.0, 21.0, 3000.0                        # us: a round of programs, the way of the first 64 pages (4 KiB at 12.5 GB/s), an erase
PAUSE = {M4: 8000, V41F: 500}                                   # us: longest pause that costs least (tried from 0.2 to 200 ms)
T_PROG, T_ERASE = 1220 * .064, 46875 * .064                     # us that must be left for a page, and beside that for a page 0 (`dma_regs`)


def windows(first, later, at_once=64, erases=16, beside=False, rows=6):
    """How many windows a row of 128 blocks takes on average, and how many of them begin with a page 0. first, later: us of a window that begins with a page 0, and of all others.
    beside: the program begins the blocks 16 planes at a time and writes pages of the planes that are open already beside the erases (proposed in dma.md)."""
    n, zeros, t, left, way = 1, 1, WAY * at_once / 64, first, WAY * at_once / 64
    for _ in range(rows):
        done = zero = 0                                         # pages that are written, pages 0 among them
        while zero < PLANES:
            if t + T_ERASE + T_PROG > left:
                n, zeros, left, t = n + 1, zeros + 1, first, way
                if t + T_ERASE + T_PROG > left:
                    return float("inf"), 0                      # no window is long enough for an erase
                continue
            t += ERASE + PROGRAM
            if beside and zero:                                 # other planes take pages in the time of the erase, as many as buffers are left
                done += (at_once - erases) * int((ERASE + PROGRAM) // PROGRAM)
            zero += erases
            done += erases
        while done < PLANES * PAGES:
            if t + T_PROG > left:
                n, left, t = n + 1, later, way
                if t + T_PROG > left:
                    return float("inf"), 0
                continue
            t += PROGRAM
            done += at_once
            if done % (PLANES * CHUNK) < at_once:
                t += way                                        # the next chunk
    return (n - 1 + min(1, t / left)) / rows, zeros / rows      # the last window goes on with the next row


def pause(window, steps, **k):
    """The smallest pause per step, us, with which a row is done in so many steps. (average, pause of a window that begins with a page 0, pause of the others)"""
    best = None
    need = T_ERASE + T_PROG + WAY * k.get("at_once", 64) / 64 + 1
    for groups in range(0, 9):                                  # windows with pages 0: as they are, or just long enough for so many groups of 16 planes
        first, low, high = max(window, need + (groups - 1) * (ERASE + PROGRAM)) if groups else window, window, 60e3
        if windows(first, high, **k)[0] > steps:
            continue
        if windows(first, low, **k)[0] > steps:
            for _ in range(30):
                mid = (low + high) / 2
                low, high = (low, mid) if windows(first, mid, **k)[0] <= steps else (mid, high)
        else:
            high = window
        n, zero = windows(first, high, **k)
        us = (zero * (first - window) + max(0, n - zero) * (high - window)) / steps
        if best is None or us < best[0]:
            best = us, first - window, high - window
    return best


def program(window, lead, steps, most, may_wait, at_once=64, rows=40):
    """The pause as the controller program takes it (`pause` in sw/ctl/play.c): if more rows of blocks wait in a channel than allowed, the next step begins later, until fewer wait or `most` us
    are over (head word 20 = lead + most). lead: the last part of the window, after the step has begun. Returns the us per step that this costs, the longest pause, how many rows waited at most."""
    extra, longest, wait, high, zero, done, due = 0.0, 0.0, 0, 0, 0, 0, 0.0
    total = int(rows * steps)
    for step in range(total):
        due += 1 / steps
        if due >= 1:
            due, wait = due - 1, wait + 1
        high = max(high, wait)
        held = wait > may_wait                                  # decided when the step before is over
        left, t, over = window + (most if held else 0), WAY * at_once / 64, 0.0
        while wait:
            if zero < PLANES:
                if t + T_ERASE + T_PROG > left:
                    break
                t, zero, done = t + ERASE + PROGRAM, zero + 16, done + 16
            elif done < PLANES * PAGES:
                if t + T_PROG > left:
                    break
                t, done = t + PROGRAM, done + at_once
                t += WAY * at_once / 64 if done % (PLANES * CHUNK) < at_once else 0
            if done >= PLANES * PAGES:
                wait, zero, done = wait - 1, 0, 0
                if held and wait <= may_wait:                   # the step begins now, the window stays open as long as without a pause
                    held, over = False, min(most, max(0.0, t - (window - lead)))
                    left = window + over
        if held:
            over = most
        if step >= total // 2:                                  # the first half is there to reach the lasting state
            extra, longest = extra + over, max(longest, over)
    return extra / (total - total // 2), longest, high


def table():
    d = json.loads(FILE.read_text())
    out = []
    for model in (M4, V41F):
        for ctx in (114, 294):
            r = next((r for r in d["rows"] if r["name"] == "no writes" and r["model"] == model and r["ctx"] == ctx and r["steps"] == 1 and r["seed"] == 1), None)
            if r is None:
                continue
            c = replace(BEST[model], ctx=dict([(114, 114688), (294, 294912)])[ctx])
            m, _, _ = load(c)
            accept, _ = mf.accepted(m)
            stripes = 96 * {M4: 237, V41F: 72}[model]
            read = stripes * 4 * r["layers"]
            due = duties(c, m, stripes, r["layers"], accept) * read
            keys = c.requests * accept * (m.get("kv") or {}).get("flash", 0) / 4096 / 64
            steps = PLANES * PAGES / due
            first = next(iter(r["kinds"].values()))
            fill = c.ring * stripes * 16384 / c.link / 1000
            end, whole = 1000 * r["end_ms"] - fill, 1000 * r["end_ms"] + first["gap_us"] - fill
            t0 = 1000 * r["step_ms"]
            speed = lambda us: round(accept / (t0 + us) * 1e6, 1)
            line = dict(model=model, ctx=ctx, due_pages=round(due), of_them_keys_and_values=round(keys), steps_per_row_due=round(steps, 1), tok_s_user_without_writes=speed(0))
            price = lambda us: dict(pause_ms=round(us / 1000, 2), tok_s_user=speed(us), tok_s=round(accept / (t0 + us) * 1e6 * c.requests), loss_pct=round(100 * us / (t0 + us), 1))
            for name, w in (("only the end of a step", end), ("up to the first read of the next step", whole)):
                for way, k in (("64 at a time, as built", {}), ("128 at a time", dict(at_once=128)), ("64 at a time, erases beside programs", dict(beside=True)), ("128 at a time, erases beside programs", dict(at_once=128, beside=True))):
                    n = windows(w, w, **k)[0]
                    done = PLANES * PAGES / n
                    p = pause(w, steps, **k)
                    out.append(line | price(p[0]) | dict(window=name, window_ms=round(w / 1000, 2), way=way, done_pages=round(min(done, due)), undone_pages=round(max(0, due - done)),
                                                         steps_per_row_needed=round(n, 1) if n < 1e9 else None, pause_with_pages_0_ms=round(p[1] / 1000, 2), pause_other_ms=round(p[2] / 1000, 2)))
            for most, may in ((PAUSE[model], 1), (PAUSE[model], 0), (20000, 1), (20000, 0)):
                us, longest, high = program(whole, first["gap_us"], steps, most, may)
                n = windows(whole, whole)[0]
                out.append(line | price(us) | dict(window="up to the first read of the next step", window_ms=round(whole / 1000, 2), done_pages=round(min(PLANES * PAGES / n, due)),
                                                   way=f"pause of the program: at most {most / 1000:g} ms, {'one row' if may else 'no row'} may wait in a channel", undone_pages=round(max(0, due - PLANES * PAGES / n)),
                                                   steps_per_row_needed=round(n, 1) if n < 1e9 else None, longest_pause_ms=round(longest / 1000, 2), rows_waited_at_most=high,
                                                   head_word_20=round(1000 * (first["gap_us"] + most))))
    return out


if __name__ == "__main__":
    rows = table()
    d = json.loads(FILE.read_text())
    d["care"] = rows
    save(d)
    for r in rows:
        print(f"{r['model'][:12]:12s} {r['ctx']}K {r['window']:38s} {r['window_ms']:5.2f} ms {r['way']:38s} due {r['due_pages']:6d} undone {r['undone_pages']:6d}  row due in {r['steps_per_row_due']:5.1f} steps, takes "
              f"{r['steps_per_row_needed']}  pause {r['pause_ms']:5.2f} ms ({r.get('pause_with_pages_0_ms', r.get('longest_pause_ms')):.2f} / {r.get('pause_other_ms', 0):.2f})  {r['tok_s_user_without_writes']:.1f} -> {r['tok_s_user']:.1f} tok/s per user, {r['tok_s']} package, -{r['loss_pct']} %")

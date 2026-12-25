#!/usr/bin/env python3
"""The rules by which hbf_boot saves the tables, searched through completely: two pairs of table blocks (TP_LG = 2), every
operation may fail, the power may go and a reset may come at any moment, in any order and as often as it likes.

  python tb/hbf_boot/protocol.py              all rules as they are, then each old rule: that one must be found out
  python tb/hbf_boot/protocol.py <rule> [damage]   with one old rule ("" for none), prints the shortest way to an error

What a block of the array may hold: nothing, a last page that cannot be read, or a copy (number, "stopped", true, damaged).
"true", for the copy of a stop: the contents of the blocks are still what it says. It is lost with the first cycle of `run`.
  - An erase that fails or is cut short leaves the old copy, an unreadable page or an empty block.
  - The last page of a copy whose program fails or is cut short may be readable or not. Then it is a good copy.
  - With `damage` an earlier page of one copy may be lost at any loss of power, and be readable again after a later one.
  - After a loss of power hbf_boot knows any part of the bad table blocks that it knew before: that depends on the copy it finds.
Looked for: a start that believes a copy which is not true; st_safe = 1, a whole copy is there, and the next start gives the
contents up. Counted: how a channel can end in `fatal`. Not in here: planes that do not answer, a last page that is lost later.
States that differ only in the order of the pairs or of the two planes of a pair count as one; what the circuit does in a
fixed order (which pair next, which of two copies with the same number first) is free here.
"""
import json
import sys
import time
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "results/hbf_boot_protocol.json"
EMPTY, TORN, COPY = range(3)
PICK, ERASE, PAGES, LAST, CLEAR, RUN, STOPPED, FATAL = range(8)
NAMES = ("pick", "erase", "first pages", "last page", "clear", "run", "stopped", "fatal")
# old rule: (what it does, does it take a damaged page to see it)
OLD = {"last pair by turns of the number": ("on the last pair the side comes from the number of the copy (review 1.7)", False),
       "half a copy forgotten": ("a stop whose copy fails at the last page goes on without a newer one (review 1.6)", False),
       "last plane overwritten": ("the only plane is overwritten though a copy of an earlier stop cannot be erased", False),
       "last plane overwritten at a start": ("the same, but only before run", False),
       "newest copy may stay": ("after a stop the old copy is erased without a newer one", False),
       "damaged copy takes its twin along": ("after a damaged copy only smaller numbers are looked at", True),
       "damaged copy forgotten": ("no newer copy before run though the newest one is damaged and one of a stop is there", True),
       "damaged copy overwritten": ("the next copy may go where the newest one is, because that is damaged", True)}


class Ctl(tuple):
    """What hbf_boot knows; names as in the RTL. sd: planes of pair pr that are worked on."""
    F = ("pc", "t_bad", "stale", "held", "lies", "ended", "whole", "has_last", "last", "on", "live", "stopping", "pr", "sd", "top")
    AT = {f: i for i, f in enumerate(F)}

    def __getattr__(self, f):
        return self[Ctl.AT[f]]

    def but(self, **kw):
        x = list(self)
        for f, v in kw.items():
            x[Ctl.AT[f]] = v
        return Ctl(x)


class Swap:
    """Pairs change places, or the planes of a pair."""
    def __init__(self, p, *sides):
        to = [2 * (j // 2 ^ p) + (j % 2 ^ sides[j // 2]) for j in range(4)]
        self.p, self.back = p, [to.index(i) for i in range(4)]
        self.mask = [sum(1 << to[j] for j in range(4) if m >> j & 1) for m in range(16)]
        self.two = [[m >> 1 | (m & 1) << 1 if s else m for m in range(4)] for s in sides]

    def __call__(self, cells, c):
        pc, t_bad, stale, held, lies, ended, whole, has_last, last, on, live, stopping, pr, sd, top = c
        m = self.mask
        return (tuple([cells[i] for i in self.back]),
                (pc, m[t_bad], m[stale], m[held], lies, ended, whole, has_last, last ^ self.p if has_last else 0, self.two[last][on],
                 live, stopping, pr ^ self.p if sd else 0, self.two[pr][sd], top))


SWAPS = [Swap(p, a, b) for p in (0, 1) for a in (0, 1) for b in (0, 1)]


def tidy(cells, c):
    """Keeps only what matters from here on. Of the numbers that is their order: they become 1, 2, 3 ..."""
    c = c.but(stale=c.stale & ~c.t_bad, **{} if c.has_last else dict(last=0, on=3), **{} if c.pc == STOPPED else dict(whole=0),
              **dict(pr=0, sd=0) if c.pc in (PICK, RUN, STOPPED, FATAL) or not c.sd else {})
    if c.pc == FATAL:                                       # only a reset or the end of the power gets out of here
        c = Ctl((FATAL, c.t_bad, 0, 0, c.lies, 0, 0, 0, 0, 3, 0, 0, 0, 0, c.top))
    rank = {n: i + 1 for i, n in enumerate(sorted({x[1] for x in cells if x[0] == COPY} | {c.top}))}
    cells = tuple([(COPY, rank[x[1]], x[2], x[2] and x[3], x[4]) if x[0] == COPY else x for x in cells])
    c = c.but(top=rank[c.top])
    cells, c = min(s(cells, c) for s in SWAPS)
    return cells, Ctl(c)


def pair(mask, p):
    return mask >> 2 * p & 3


def of(pr, sd):
    return [2 * pr + s for s in (0, 1) if sd >> s & 1]


def results(cells, planes, kinds):
    """All ways in which the blocks of these planes may look: kinds(cell) for each of them."""
    out = [cells]
    for j in planes:
        out = [x[:j] + (y,) + x[j + 1:] for x in out for y in kinds(x[j])]
    return out


class Search:
    def __init__(self, old="", damage=False):
        self.old, self.damage, self.fatal, self.known = old, damage, set(), {}

    def state(self, cells, c):
        """One of the up to eight states that are the same."""
        key = cells, c
        if key not in self.known:
            self.known[key] = tidy(cells, c)
        return self.known[key]

    # ---------------------------------------------------------------- a start: which copies are there?
    def start(self, cells, t_bad, warm):
        """hbf_boot from S_SCAN to S_FIXED: [(state, contents kept, error)], one for each copy that it may take."""
        nums = {}
        for j, x in enumerate(cells):
            if x[0] == COPY:
                nums.setdefault(x[1], []).append(j)
        top = max(nums, default=0)
        stale = sum(1 << j for j, x in enumerate(cells) if x[0] == TORN or x[0] == COPY and x[2])
        held = sum(1 << j for j, x in enumerate(cells) if x[0] == COPY and x[2])
        lies = int(any(cells[j][2] for n in nums if n != top for j in nums[n]))
        found = nums.get(top, []) if warm else []
        for n in () if warm else sorted(nums, reverse=True):
            pairs = {j // 2 for j in nums[n]}
            whole = {j // 2 for j in nums[n] if not cells[j][4]}        # every page is there on one plane or the other
            found += [j for j in nums[n] if j // 2 in whole]
            if whole == pairs or whole and self.old != "damaged copy takes its twin along":
                break
        else:
            found = found or [None]
        out = []
        for j in found:
            best = cells[j] if j is not None else (COPY, 0, 0, 0, 0)
            kept = not warm and best[2] and best[1] == top
            damaged = best[1] != top                        # the newest copy had to be left aside
            ended = best[2] or damaged and held and self.old != "damaged copy forgotten"
            # the copy that must not be overwritten: the one with the highest number, even if it is damaged
            for k in nums[top] if damaged and self.old != "damaged copy overwritten" else [j]:
                c = Ctl((PICK if ended else CLEAR, t_bad, stale, held, lies, int(bool(ended)), 0, int(k is not None), k // 2 if k is not None else 0,
                         1 << k % 2 if k is not None else 3, 0, 0, 0, 0, top))
                out.append((self.state(cells, c), kept, "a copy that is not true was believed" if kept and not best[3] else ""))
        return out

    def cut(self, cells, c):
        """Loss of power or reset now: how the array may look."""
        if c.pc in (ERASE, CLEAR) and c.sd:
            return results(cells, of(c.pr, c.sd), lambda x: {x, (TORN,), (EMPTY,)})
        if c.pc == LAST:
            return results(cells, of(c.pr, c.sd), lambda x: {(EMPTY,), (TORN,), (COPY, c.top, c.stopping, 1, 0)})
        return [cells]

    # ---------------------------------------------------------------- one step
    def next(self, cells, c):
        """[(what happens, state, error)]"""
        out, old = [], self.old
        ok = 15 & ~c.t_bad
        go = lambda what, x, y: out.append((what, self.state(x, y), ""))
        if c.pc == PICK:
            rest = pair(ok, c.last)
            others = [p for p in (0, 1) if pair(ok, p) and not (c.has_last and p == c.last)]
            lies = c.lies and old != "last plane overwritten" and not (old == "last plane overwritten at a start" and not c.live and not c.stopping)
            alone = c.has_last and rest and not (lies and not rest & ~c.on and rest != 3)
            top = c.top + (not (c.stopping and c.ended))
            for p in others or ([c.last] if alone else []):
                use = pair(ok, p)
                if c.has_last and p == c.last and old != "last pair by turns of the number":
                    sides = [use if use != 3 else 2 if c.on & 1 else 1]
                else:
                    sides = [use] if not c.live else [s for s in (1, 2) if use & s]
                for sd in sides:
                    go(f"goes to pair {p}, sides {sd:02b}", cells, c.but(pc=ERASE, pr=p, sd=sd, top=top))
            if not others and not alone:                    # V_NONE
                pc = RUN if c.live else STOPPED if c.stopping else FATAL
                go("no block for it", cells, c.but(pc=pc, live=0, sd=0, top=top))
        elif c.pc in (ERASE, CLEAR) and c.sd:
            for bad in (b for b in range(4) if not b & ~c.sd):
                fine = (c.sd & ~bad) << 2 * c.pr
                y = c.but(t_bad=c.t_bad | bad << 2 * c.pr, stale=c.stale & ~fine, held=c.held & ~fine)
                y = y.but(pc=CLEAR, sd=0) if c.pc == CLEAR else y.but(pc=PICK if bad else PAGES)
                x = tuple((EMPTY,) if fine >> j & 1 else v for j, v in enumerate(cells))
                for z in results(x, of(c.pr, bad), lambda v: {v, (TORN,), (EMPTY,)}):
                    go(f"erase, sides that fail {bad:02b}", z, y)
        elif c.pc == CLEAR:
            left = [p for p in (0, 1) if pair(c.stale & ok, p)]
            for p in left:
                go(f"clears pair {p}", cells, c.but(pr=p, sd=pair(c.stale & ok, p)))
            if not left:                                    # run: from now on writes may change the contents
                x = tuple((*v[:3], 0, v[4]) if v[0] == COPY else v for v in cells)
                go("run", x, c.but(pc=RUN, lies=int(bool(c.held))))
        elif c.pc == PAGES:
            for bad in (b for b in range(1, 4) if not b & ~c.sd):
                go(f"first pages, sides that fail {bad:02b}", cells, c.but(pc=PICK, t_bad=c.t_bad | bad << 2 * c.pr))
            go("first pages", cells, c.but(pc=LAST))
        elif c.pc == LAST:
            mine = c.sd << 2 * c.pr
            y = c.but(stale=c.stale | mine, held=c.held | mine, ended=0 if old == "half a copy forgotten" else 1) if c.stopping else c
            copy = (COPY, c.top, c.stopping, 1, 0)
            for bad in (b for b in range(4) if not b & ~c.sd):
                x = tuple(copy if (c.sd & ~bad) << 2 * c.pr >> j & 1 else v for j, v in enumerate(cells))
                if bad:
                    for z in results(x, of(c.pr, bad), lambda v: {(TORN,), copy}):
                        go(f"last page, sides that fail {bad:02b}", z, y.but(pc=PICK, t_bad=c.t_bad | bad << 2 * c.pr))
                else:
                    z = y.but(has_last=1, ended=c.stopping, whole=c.stopping, last=c.pr, on=c.sd, sd=0, live=0)
                    go("last page", x, z.but(pc=RUN) if c.live else z.but(pc=STOPPED) if c.stopping else z.but(pc=CLEAR))
        elif c.pc == RUN:
            go("copy beside the traffic", cells, c.but(pc=PICK, live=1))
            go("stop", cells, c.but(pc=PICK, stopping=1))
        elif c.pc == STOPPED:
            go("on again", cells, c.but(stopping=0, pc=PICK if c.ended and old != "newest copy may stay" else CLEAR))
        else:
            self.fatal.add((bin(ok).count("1"), c.lies))
        # -------------------- the power goes, or a reset comes
        for x in self.cut(cells, c):
            out += [("reset", s, "") for s, _, _ in self.start(x, c.t_bad, True)]
            hurt = [x]
            if self.damage:
                hurt += [x[:j] + ((*v[:4], 1 - v[4]),) + x[j + 1:] for j, v in enumerate(x) if v[0] == COPY]
            for z in hurt:
                newest = max((v[1] for v in z if v[0] == COPY), default=0)
                safe = c.pc == STOPPED and c.whole and any(v[0] == COPY and v[1] == newest and not v[4] for v in z)
                for t_bad in (t for t in range(16) if not t & ~c.t_bad):
                    for s, kept, error in self.start(z, t_bad, False):
                        if safe and not kept:
                            error = "st_safe was 1, a whole copy is there, and the contents are given up"
                        out.append(("power lost" + (", a page is lost or back" if z is not x else "") + f", bad blocks known {t_bad:04b}", s, error))
        return out

    def run(self):
        """(way to the first error, states, steps)"""
        first = self.start(((EMPTY,),) * 4, 0, False)[0][0]
        came, todo = {first: None}, deque([first])
        steps = 0
        while todo:
            s = todo.popleft()                              # breadth first: the shortest way to an error
            for what, t, error in self.next(*s):
                steps += 1
                if error:
                    return self.way(came, s, what, error), len(came), steps
                if t not in came:
                    came[t] = (s, what)
                    todo.append(t)
        return [], len(came), steps

    @staticmethod
    def way(came, s, what, error):
        """One line for each step: the array after it, planes 0 to 3. From line to line pairs or planes may have changed places.
        1S: copy number 1, of a stop; !: the contents have changed since then; *: a page of it is lost; ?: last page not readable."""
        lines = [f"{what}: {error}"]
        while came[s]:
            before, how = came[s]
            show = " ".join("-" if x[0] == EMPTY else "?" if x[0] == TORN else
                            f"{x[1]}{'S' if x[2] else ''}{'!' if x[2] and not x[3] else ''}{'*' if x[4] else ''}" for x in s[0])
            lines.append(f"{how:52s} -> {NAMES[s[1].pc]:12s} [{show}]")
            s = before
        return lines[::-1]


def main():
    if len(sys.argv) > 1:
        way, n, _ = Search(sys.argv[1], "damage" in sys.argv[2:]).run()
        print("\n".join(way) or f"no error in {n} states")
        sys.exit(bool(way) != bool(sys.argv[1]))
    rows, wrong = {}, 0
    for old, damage in [("", False), ("", True)] + [(o, d) for o, (_, d) in OLD.items()]:
        t, s = time.time(), Search(old, damage)
        way, n, steps = s.run()
        wrong += bool(way) != bool(old)
        name = old or "rules as they are" + (", with damaged pages" if damage else "")
        rows[name] = {"what": OLD[old][0] if old else "all rules of hbf_boot", "damaged pages": damage, "states": n, "steps": steps,
                      "error": way[-1] if way else "none", "steps to it": len(way)}
        if not old:
            rows[name]["fatal, by [table blocks not known as bad, copy of an earlier stop there]"] = sorted(map(list, s.fatal))
        print(f"{name}: {n:,} states, {steps:,} steps, {rows[name]['error']} ({time.time() - t:.0f} s)", flush=True)
    RES.write_text("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(v)}" for k, v in rows.items()) + "\n}\n")
    sys.exit(wrong)


if __name__ == "__main__":
    main()

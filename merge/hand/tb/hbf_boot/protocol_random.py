#!/usr/bin/env python3
"""Random lives of the saved tables: the rules of hbf_boot in the order of the circuit, with all four pairs of table blocks.

  python tb/hbf_boot/protocol_random.py          all rows, results/hbf_boot_protocol_random.json
  python tb/hbf_boot/protocol_random.py show     also the shortest life that ended with an error, for every row that has one
  python tb/hbf_boot/protocol_random.py jump     only the rows whose name matches this regular expression, the others stay as they are
  LIVES=4000 python ...                          so many lives in a row instead of 20,000 or 40,000

protocol.py looks at every order of events, but with two pairs and without two things that are in here:
  - planes that do not answer at a start: nobody knows the number of a copy that lies there, and it is back at the next start;
  - the numbers themselves: a copy that is written before run while there are such planes gets one that is higher by JUMP.
A life is a row of sessions: start, run, some copies beside the traffic, a stop, perhaps taken back. At every erase and every copy the
power fails or a reset comes with 12 %. Looked for:
  wrong     a start believes contents which may have changed;
  given up  contents are given up although the newest copy in the array is that of the stop, can be read, and all planes answer; or
            although a start has already loaded them and only a reset came since;
  stuck     a start ends in `fatal` although all planes answer and every table block can be written.
"""
import json
import os
import random
import re
import sys
from pathlib import Path

NP, NT = 4, 8                   # pairs of planes with table blocks, planes
TORN = "?"                      # a block that can neither be read nor is erased
P_CUT = 0.12
JUMP = 4096


class Cut(Exception):
    pass


class Copy:
    __slots__ = ("num", "stop", "run", "bad", "lost")

    def __init__(self, num, stop, run, bad):
        self.num, self.stop, self.run, self.bad, self.lost = num, stop, run, bad, False


class Channel:
    def __init__(self, rng, dead=0, silent=0, times=0, often=0.3, lost=0, everyone=0, outage=0, rule="", keep_log=False):
        """dead: so many table blocks fail for good; silent: so many planes at once do not answer, a plane falls silent `times` times
        in a life, `often` is the chance for it at a start; lost: pages of so many copies cannot be read, others at every start;
        everyone: chance that none answers at a start, also after a reset, and a reset is enough for planes to come back;
        outage: chance that nothing can be erased or written from a start to the next one; rule: a change of the rules"""
        self.r, self.max_dead, self.max_silent, self.times, self.often = rng, dead, silent, times, often
        self.everyone, self.outage, self.out = everyone, outage, False
        self.max_lost, self.rule, self.keep_log = lost, rule, keep_log
        self.cell, self.dead, self.mute = [None] * NT, set(), set()
        self.runs = 0                                           # contents of a stop are true until the next run
        self.t_bad, self.told, self.log, self.safe = set(), set(), [], False      # told: the tables in the RAM call them bad
        self.good = self.remake = False                         # the RAM has the tables of true contents; the next start is cold
        self.count = dict(starts=0, kept=0, fatal=0, wrong=0) | {"given up": 0, "stuck": 0}

    def say(self, text):
        if not self.keep_log:
            return
        show = lambda x: "-" if x is None else x if x == TORN else f"{x.num}{'S' if x.stop else ''}{'*' if x.lost else ''}"
        self.log.append(f"{text:46s} [{' '.join(map(show, self.cell))}]" + (f" failed {sorted(self.t_bad)}" if self.t_bad else "")
                        + (f" silent {sorted(self.mute)}" if self.mute else ""))

    # ------------------------------------------------------------ the array
    def fails(self, j):
        if self.out:
            return True
        if j not in self.dead and len(self.dead) < self.max_dead and self.r.random() < 0.03:
            self.dead.add(j)
        return j in self.dead

    def erase(self, planes):
        cut, bad = self.r.random() < P_CUT, set()
        for j in planes:
            if cut or self.fails(j):
                bad.add(j)
                self.cell[j] = self.r.choice((self.cell[j], TORN, None))
            else:
                self.cell[j] = None
        self.say(f"erase {planes}" + (", cut" if cut else f", fails on {sorted(bad)}" if bad else ""))
        if cut:
            raise Cut
        return bad

    def write(self, planes, num, stop):
        """(planes on which a program has failed, the last page was tried)"""
        if self.r.random() < P_CUT:
            raise Cut
        bad = {j for j in planes if self.fails(j)}
        if bad and self.r.random() < 0.5:
            self.say(f"copy {num} on {planes}, an early page fails on {sorted(bad)}")
            return bad, False
        cut = self.r.random() < P_CUT
        for j in planes:                                        # a failed program can leave a page that is readable
            c = Copy(num, stop, self.runs, frozenset(self.t_bad))
            self.cell[j] = self.r.choice((c, TORN, None)) if cut else self.r.choice((c, TORN)) if j in bad else c
        self.say(f"copy {num}{' (stop)' if stop else ''} on {planes}" + (", cut" if cut else f", last page fails on {sorted(bad)}" if bad else ""))
        if cut:
            raise Cut
        return bad, True

    # ------------------------------------------------------------ hbf_boot
    def step(self, later):
        """The next number while planes do not answer. later: not the first copy after a start"""
        if self.rule.startswith("state of 13:08"):
            return NT + 1
        return 1 if later and self.rule != "both jump" or self.rule == "no jump of the numbers" else JUMP

    def save(self, live=False, stop=False, second=False):
        """V_PICK to V_PAGED. False: there is no block for the copy"""
        while True:
            use = lambda p: [j for j in (2 * p, 2 * p + 1) if j not in self.t_bad and j not in self.gone]
            to = next((p for p in ((self.pr + i) % NP for i in range(1, NP + 1)) if use(p) and not (self.has_last and p == self.last)), None)
            rest = use(self.last) if self.has_last else []
            if to is None and second:                           # it would not be on another plane than the first one
                return False
            if not (stop and self.ended):
                self.top += self.step(live or stop or second) if self.gone else 1
            if to is None:                                      # only the pair with the newest copy is left
                if not rest or self.lies and len(rest) == 1 and rest[0] in self.on and self.rule != "last copy overwritten":
                    return False
                to = self.last
                sd = rest if len(rest) == 1 else [2 * to + 1] if 2 * to in self.on else [2 * to]
            elif live:
                s = 2 * to + (self.top >> 2 & 1)                # takes turns
                sd = [s] if s in use(to) else [s ^ 1]
            else:
                sd = use(to)
            self.pr = to
            bad = self.erase(sd)
            self.stale -= set(sd) - bad
            self.held -= set(sd) - bad
            if not bad:
                if not live:
                    self.told = set(self.t_bad)
                bad, tried = self.write(sd, self.top, stop)
                if stop and tried:
                    self.stale |= set(sd)
                    self.held |= set(sd)
                    self.ended = True
            if not bad:
                self.has_last, self.last, self.on = True, to, set(sd)
                self.ended = self.whole = stop
                self.limited = False
                return True
            self.t_bad |= bad

    def clear(self):
        """S_CLEAR: blocks that must not be believed any more"""
        for p in range(NP):
            while sd := [j for j in (2 * p, 2 * p + 1) if j in self.stale and j not in self.t_bad and j not in self.gone]:
                bad = self.erase(sd)
                self.stale -= set(sd) - bad
                self.held -= set(sd) - bad
                self.t_bad |= bad

    def scan(self, reset):
        """S_SCAN to S_FIXED. reset: the power has stayed"""
        warm = reset and not self.remake
        self.gone = set(self.mute)
        see = {j: x for j, x in enumerate(self.cell) if j not in self.gone and isinstance(x, Copy)}
        self.stale = {j for j, x in enumerate(self.cell) if j not in self.gone and (x == TORN or isinstance(x, Copy) and x.stop)}
        self.held = {j for j, x in see.items() if x.stop}
        self.top = max((x.num for x in see.values()), default=0)
        self.lies = any(x.stop and x.num < self.top for x in see.values())
        self.whole = self.limited = self.has_last = False
        self.last, self.on, self.back = NP - 1, set(), NP - 1
        best = None
        for n, p in sorted({(-x.num, j // 2) for j, x in see.items()}):         # newest first, twins of a stop one after the other
            has = [j for j in (2 * p, 2 * p + 1) if j in see and see[j].num == -n]
            good = warm or any(not see[j].lost for j in has)    # a warm start needs nothing but the marks
            if not self.has_last or good and -n == self.top:
                self.has_last, self.last, self.on = True, p, {has[0]}
            self.back = p
            if good:
                best = see[has[0]]
                break
            self.limited = True
        self.ended = bool(best and best.stop or self.limited and self.held)
        kept = bool(not warm and best and best.stop and best.num == self.top)
        if len(self.gone) > 1 and self.rule == "two silent":
            kept = False
        self.count["starts"] += 1
        self.count["kept"] += kept
        self.say(f"start, {'no power lost' if warm else 'contents kept' if kept else 'contents given up'}")
        if kept and best.run != self.runs:
            self.count["wrong"] += 1
            self.say(f"WRONG: copy {best.num} is of a stop {self.runs - best.run} runs ago")
        there = any(x.num == self.top and x.stop and x.run == self.runs and not x.lost for x in see.values()) and not self.gone
        if (self.safe and not reset and not self.gone or there or reset and self.good) and not (self.good if warm else kept):
            self.count["given up"] += 1
            self.say("GIVEN UP")
        self.safe = False
        if not warm and self.outage:
            self.t_bad = set(best.bad if best else ())
        elif not warm:                                          # as the copy knows them: failures since then are forgotten
            self.t_bad = {j for j in self.t_bad if best and self.r.random() < 0.7}
        elif len(self.t_bad) == NT and self.rule != "failed blocks stay failed":
            self.t_bad = set(self.told)
        if not warm:
            self.good, self.told = kept, set(self.t_bad)
            doubt = {"failed starts believed": False, "only starts from the marks doubted": best is None,
                     "good starts doubted": True}.get(self.rule, not kept)
            self.remake = bool(self.gone) and doubt
        self.pr = self.back if self.limited else self.last

    def to_run(self):
        """V_PICK if a newer copy has to come first, S_CLEAR, S_WALK. False: fatal"""
        if self.ended or self.gone and self.rule != "no copy before run":
            if not self.save():
                self.count["fatal"] += 1
                self.count["stuck"] += not (self.gone or self.out or self.dead)
                self.say("fatal")
                return False
        self.clear()
        if (self.gone or self.held and self.rule != "second copy only for silent planes") and self.rule not in ("state of 13:08", "one new copy before run"):
            self.pr = self.back if self.limited else self.last
            self.save(second=True)                              # the copy of a stop may still be there
            self.clear()
        self.pr = self.back if self.limited else self.last
        if self.r.random() < P_CUT:
            raise Cut
        self.lies = bool(self.held or self.gone) and self.rule != "silent planes forgotten"
        self.runs += 1
        self.good, self.remake = True, False
        self.say("run")
        return True

    def session(self, warm):
        """False: nothing but a reset or a loss of power helps"""
        self.out = bool(self.outage) and self.r.random() < self.outage
        self.scan(warm)
        while self.to_run():
            for _ in range(self.r.randint(0, 5)):               # two after a start, two per piece of news; 0: the stop comes at once
                self.save(live=True)
                if self.r.random() < P_CUT:
                    raise Cut
            self.whole = False
            self.save(stop=True)
            self.safe = self.whole
            self.say(f"stopped, st_safe = {int(self.safe)}")
            if self.r.random() < 0.8:
                return
            self.say("stop taken back")
            self.safe = False

    def planes(self):
        """Some answer again, others do not any more"""
        self.mute = {j for j in self.mute if self.r.random() < 0.5}
        if self.times and len(self.mute) < self.max_silent and self.r.random() < self.often:
            self.mute.add(self.r.choice([j for j in range(NT) if j not in self.mute]))
            self.times -= 1
        if self.everyone and self.r.random() < 0.4:
            self.mute = set(range(NT)) if self.r.random() < self.everyone else set()

    def between(self):
        """A loss of power, or a reset: then True."""
        if self.r.random() < 0.35:
            self.safe = False                                   # it runs again, and nobody asks for st_safe
            if self.everyone:
                self.planes()
            self.say("reset")
            return True
        self.planes()
        lost = self.r.sample(range(NT), self.max_lost)
        for j, x in enumerate(self.cell):
            if isinstance(x, Copy):
                x.lost = j in lost and self.r.random() < 0.5
        self.say("power lost")
        return False

    def life(self, sessions):
        warm = False
        for _ in range(sessions):
            try:
                self.session(warm)
            except Cut:
                self.safe = False
            if self.count["wrong"]:
                return
            warm = self.between()


def one_life(seed, n, keep_log=False, **faults):
    rng = random.Random(seed * 1_000_003 + n)
    c = Channel(rng, keep_log=keep_log, **faults)
    c.life(rng.randint(4, 20))
    return c


def campaign(lives, seed, look="wrong", stop=False, **faults):
    """look: what is written down if it happens"""
    total, shortest = {}, None
    for n in range(1, lives + 1):
        c = one_life(seed, n, **faults)
        for k, v in c.count.items():
            total[k] = total.get(k, 0) + v
        if c.count[look]:                                       # once more, and now it is written down
            log = one_life(seed, n, True, **faults).log
            if shortest is None or len(log) < len(shortest):
                shortest = log
            if stop:
                break
    return {"lives": n} | total, shortest


NONE = dict(silent=1, times=99, everyone=0.5)
ANY = dict(silent=4, times=99, everyone=0.5)
ROWS = {                                                        # text: (faults, "wrong" has to be 0, "given up" has to be 0)
    "table blocks fail": (dict(dead=8), True, True),
    "one copy at a time is damaged": (dict(lost=1), True, True),
    "table blocks fail, two copies at a time are damaged": (dict(dead=8, lost=2), True, False),
    "one plane does not answer, at one start or some in a row": (dict(silent=1, times=1), True, True),
    "the same, and table blocks fail": (dict(silent=1, times=1, dead=8), True, True),
    "other planes do not answer at every third start, one at a time": (dict(silent=1, times=99), True, True),
    "the same, two at a time": (dict(silent=2, times=99), True, True),
    "at a start or a reset one plane does not answer, or none does": (NONE, True, True),
    "the same, and at every fifth start nothing can be written": (dict(**NONE, outage=0.2), False, False),
    "any number of planes does not answer": (ANY, False, True),
    "one at a time, and up to three table blocks fail": (dict(silent=1, times=99, dead=3), False, False),
    "two at a time, and up to three table blocks fail": (dict(silent=2, times=99, dead=3), False, False),
}
PLANTED = {                                                     # each has to be found
    "state of 13:08": dict(silent=1, times=99, often=0.9),      # one new copy before run, all numbers higher by 9
    "one new copy before run": dict(silent=1, times=99, often=0.9),
    "second copy only for silent planes": dict(silent=1, times=99, often=0.9, dead=3),
    "no jump of the numbers": dict(silent=2, times=99, often=0.9),
    "no copy before run": dict(silent=1, times=1),
    "silent planes forgotten": dict(silent=1, times=1, dead=8),
    "last copy overwritten": dict(dead=8),
    "failed starts believed": dict(**NONE, look="given up"),    # state of 19:26: tables of a start that did not see all planes
    "only starts from the marks doubted": dict(**ANY, outage=0.2, look="given up"),
    "good starts doubted": dict(**NONE, look="given up"),
    "failed blocks stay failed": dict(outage=0.2, look="stuck"),
}


def main():
    path = Path(__file__).resolve().parents[2] / "results/hbf_boot_protocol_random.json"
    show, want = "show" in sys.argv[1:], "|".join(a for a in sys.argv[1:] if a != "show")
    out, bad = json.loads(path.read_text()) if want else {}, []
    out = {k: v for k, v in out.items() if k in [*ROWS, *(f"planted: {rule}" for rule in PLANTED)]}
    for text, (faults, never, always) in ROWS.items():
        if not re.search(want, text):
            continue
        out[text], way = campaign(int(os.environ.get("LIVES", 40000 if faults.get("times") == 99 else 20000)), 1, **faults)
        print(f"{text}: {out[text]}", flush=True)
        if show and way:
            print("   " + "\n   ".join(way), flush=True)
        if never and out[text]["wrong"] or always and out[text]["given up"] or not faults.get("silent") and out[text]["stuck"]:
            bad.append(text)
    for rule, faults in PLANTED.items():
        text = f"planted: {rule}"
        if not re.search(want, text):
            continue
        out[text], way = campaign(300000, 1, stop=True, rule=rule, **faults)
        print(f"{text}: {out[text]}", flush=True)
        if show and way:
            print("   " + "\n   ".join(way), flush=True)
        if not way:
            bad.append(text)
    path.write_text("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(v)}" for k, v in out.items()) + "\n}\n")
    print("not as it should be: " + ", ".join(bad) if bad else "all as it should be")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()

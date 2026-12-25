#!/usr/bin/env python3
"""Random lives of the saved tables: the rules of hbf_boot in the order of the circuit, with all four pairs of table blocks.

  python tb/hbf_boot/protocol_random.py          all rows, results/hbf_boot_protocol_random.json
  python tb/hbf_boot/protocol_random.py show     also the shortest life that ended with an error, for every row that has one

protocol.py looks at every order of events, but with two pairs and without two things that are in here:
  - planes that do not answer at a start: nobody knows the number of a copy that lies there, and it is back at the next start;
  - the numbers themselves, which are raised by more than 1 while there are such planes.
A life is a row of sessions: start, run, some copies beside the traffic, a stop, perhaps taken back. At every erase and every copy the
power fails or a reset comes with 12 %. Looked for: a start that believes contents which may have changed ("wrong"), and contents given up
although st_safe was 1 and all planes answered ("given up").
"""
import json
import random
import sys
from pathlib import Path

NP, NT = 4, 8                   # pairs of planes with table blocks, planes
TORN = "?"                      # a block that can neither be read nor is erased
P_CUT = 0.12


class Cut(Exception):
    pass


class Copy:
    __slots__ = ("num", "stop", "run", "lost")

    def __init__(self, num, stop, run):
        self.num, self.stop, self.run, self.lost = num, stop, run, False


class Channel:
    def __init__(self, rng, dead=0, silent=0, times=0, lost=0, rule=""):
        """dead: so many table blocks fail for good; silent: so many planes at once do not answer, a plane falls silent `times` times
        in a life; lost: pages of so many copies cannot be read, others at every start; rule: a change of the rules"""
        self.r, self.max_dead, self.max_silent, self.times, self.max_lost, self.rule = rng, dead, silent, times, lost, rule
        self.cell, self.dead, self.mute = [None] * NT, set(), set()
        self.runs = 0                                           # contents of a stop are true until the next run
        self.t_bad, self.log, self.safe = set(), [], False
        self.count = dict(starts=0, kept=0, fatal=0, wrong=0) | {"given up": 0}

    def say(self, text):
        show = lambda x: "-" if x is None else x if x == TORN else f"{x.num}{'S' if x.stop else ''}{'*' if x.lost else ''}"
        self.log.append(f"{text:46s} [{' '.join(map(show, self.cell))}]" + (f" failed {sorted(self.t_bad)}" if self.t_bad else "")
                        + (f" silent {sorted(self.mute)}" if self.mute else ""))

    # ------------------------------------------------------------ the array
    def fails(self, j):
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
            c = Copy(num, stop, self.runs)
            self.cell[j] = self.r.choice((c, TORN, None)) if cut else self.r.choice((c, TORN)) if j in bad else c
        self.say(f"copy {num}{' (stop)' if stop else ''} on {planes}" + (", cut" if cut else f", last page fails on {sorted(bad)}" if bad else ""))
        if cut:
            raise Cut
        return bad, True

    # ------------------------------------------------------------ hbf_boot
    def save(self, live=False, stop=False):
        """V_PICK to V_PAGED. False: there is no block for the copy"""
        while True:
            use = lambda p: [j for j in (2 * p, 2 * p + 1) if j not in self.t_bad and j not in self.gone]
            if not (stop and self.ended):
                self.top += NT + 1 if self.gone and self.rule != "numbers not raised" else 1
            to = next((p for p in ((self.pr + i) % NP for i in range(1, NP + 1)) if use(p) and not (self.has_last and p == self.last)), None)
            rest = use(self.last) if self.has_last else []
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

    def scan(self, warm):
        """S_SCAN to S_FIXED"""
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
        self.count["starts"] += 1
        self.count["kept"] += kept
        self.say(f"start, {'no power lost' if warm else 'contents kept' if kept else 'contents given up'}")
        if kept and best.run != self.runs:
            self.count["wrong"] += 1
            self.say(f"WRONG: copy {best.num} is of a stop {self.runs - best.run} runs ago")
        if self.safe and not warm and not self.gone and not kept:
            self.count["given up"] += 1
        self.safe = False
        if not warm:                                            # as the copy knows them: failures since then are forgotten
            self.t_bad = {j for j in self.t_bad if best and self.r.random() < 0.7}
        self.pr = self.back if self.limited else self.last

    def to_run(self):
        """V_PICK if a newer copy has to come first, S_CLEAR, S_WALK. False: fatal"""
        if self.ended or self.gone and self.rule != "no copy before run":
            if not self.save():
                self.count["fatal"] += 1
                self.say("fatal")
                return False
            if self.rule == "second copy" and self.gone:        # not built
                self.pr = self.last
                self.save()
        self.clear()
        self.pr = self.back if self.limited else self.last
        if self.r.random() < P_CUT:
            raise Cut
        self.lies = bool(self.held or self.gone) and self.rule != "silent planes forgotten"
        self.runs += 1
        self.say("run")
        return True

    def session(self, warm):
        """False: nothing but a reset or a loss of power helps"""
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

    def between(self):
        """A loss of power, or a reset: then True."""
        if self.r.random() < 0.35:
            self.safe = False                                   # it runs again, and nobody asks for st_safe
            self.say("reset")
            return True
        self.mute = {j for j in self.mute if self.r.random() < 0.5}
        if self.times and len(self.mute) < self.max_silent and self.r.random() < 0.3:
            self.mute.add(self.r.choice([j for j in range(NT) if j not in self.mute]))
            self.times -= 1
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


def campaign(lives, seed, until_wrong=False, **faults):
    rng, total, shortest = random.Random(seed), {}, None
    for n in range(1, lives + 1):
        c = Channel(rng, **faults)
        c.life(rng.randint(4, 20))
        total = {k: total.get(k, 0) + v for k, v in c.count.items()}
        if c.count["wrong"] and (shortest is None or len(c.log) < len(shortest)):
            shortest = c.log
        if until_wrong and shortest:
            break
    return {"lives": n} | total, shortest


ROWS = {                                                        # text: (faults, "wrong" has to be 0, "given up" has to be 0)
    "table blocks fail": (dict(dead=8), True, True),
    "one copy at a time is damaged": (dict(lost=1), True, True),
    "table blocks fail, two copies at a time are damaged": (dict(dead=8, lost=2), True, False),
    "one plane does not answer, at one start or some in a row": (dict(silent=1, times=1), True, True),
    "the same, and table blocks fail": (dict(silent=1, times=1, dead=8), True, True),
    "planes that do not answer again and again, one at a time": (dict(silent=1, times=99), False, True),
    "the same, two at a time": (dict(silent=2, times=99), False, True),
    "not built: a second new copy before run, one plane at a time": (dict(silent=1, times=99, rule="second copy"), True, True),
    "not built: a second new copy before run, two at a time": (dict(silent=2, times=99, rule="second copy"), True, True),
}
PLANTED = {                                                     # each has to be found
    "numbers not raised": dict(silent=1, times=1),
    "no copy before run": dict(silent=1, times=1),
    "silent planes forgotten": dict(silent=1, times=1, dead=8),
    "last copy overwritten": dict(dead=8),
}


def main():
    show, out, bad = "show" in sys.argv[1:], {}, []
    for text, (faults, never, always) in ROWS.items():
        out[text], way = campaign(30000 if faults.get("times") == 99 else 20000, 1, **faults)
        print(f"{text}: {out[text]}", flush=True)
        if show and way:
            print("   " + "\n   ".join(way), flush=True)
        if never and out[text]["wrong"] or always and out[text]["given up"]:
            bad.append(text)
    for rule, faults in PLANTED.items():
        text = f"planted: {rule}"
        out[text], way = campaign(400000, 1, until_wrong=True, rule=rule, **faults)
        print(f"{text}: {out[text]}", flush=True)
        if show and way:
            print("   " + "\n   ".join(way), flush=True)
        if not way:
            bad.append(text)
    path = Path(__file__).resolve().parents[2] / "results/hbf_boot_protocol_random.json"
    path.write_text("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(v)}" for k, v in out.items()) + "\n}\n")
    print("not as it should be: " + ", ".join(bad) if bad else "all as it should be")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()

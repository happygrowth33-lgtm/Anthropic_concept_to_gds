"""The rule of section 6.5 played for one request: map per layer, owner per block, 16 pointers. Checks: every block of a list still holds its unit when the attention reads it (two layers after the choice),
a block to give away is always found, a repeated step gives the same lists, new units are kept until they are in flash. Misses against an exact LRU. The choices are invented (no trace is public).   python pool_rule.py"""
import random, sys
from collections import OrderedDict
LAY, CH, GROUPS, OLD = 66, 16, 1024 * 66 // 16, 3
def play(steps=24, units=7000, hot=.93, tokens=8, top=128, seed=1, one_channel=False, repeat=False, plant=0):
    rng = random.Random(seed)
    there = [dict() for _ in range(LAY)]                                # map: unit -> block (channel, group)
    owner = [[None] * GROUPS for _ in range(CH)]                        # block -> [unit, layer, last use, in flash]
    ptr = [0] * CH
    lru, lmiss = OrderedDict(), 0
    chosen_before = [[rng.randrange(units) for _ in range(300)] for _ in range(LAY)]
    miss = total = given = longest = 0
    waiting = []                                                        # lists whose attention has not read yet: (time, layer, [(unit, block)])
    length = units
    def read(now):
        while waiting and waiting[0][0] <= now - (OLD - 1):
            _, l, items = waiting.pop(0)
            for u, (c, g) in items: assert owner[c][g] and owner[c][g][:2] == [u, l], "block was given away before it was read"
    def plan(now, l, want, newest):
        nonlocal miss, longest
        out = []
        for u in want:
            c = (u + l) % CH
            b = there[l].get(u)
            if b is None:
                miss += 1; tries = 0
                while True:
                    g = ptr[c]; ptr[c] = (g + 1) % GROUPS; tries += 1
                    assert tries <= GROUPS, "no block to give away"
                    o = owner[c][g]
                    if o is None or (o[2] <= now - (0 if plant == 1 else OLD) and o[3] and o[0] != 0): break
                longest = max(longest, tries)
                if o: del there[o[1]][o[0]]
                owner[c][g] = [u, l, now, u < newest]; b = there[l][u] = (c, g)
            owner[b[0]][b[1]][2] = now
            out.append((u, b))
        return out
    for step in range(steps):
        grown = step % 4 == 3
        for l in range(LAY):
            now = step * LAY + l
            read(now)
            old = chosen_before[l]
            want = set()
            while len(want) < 300:
                u = rng.choice(old) if rng.random() < hot else min(int(length * rng.random() ** 2), length - 1)
                if one_channel: u = (u // CH * CH - l) % length
                want.add(u)
                if one_channel and len(want) >= min(300, length // CH - 2): break
            want = sorted(want | {0, length - 1})
            chosen_before[l] = want
            for u in want:
                k = (l, u); total += 1
                if k in lru: lru.move_to_end(k)
                else:
                    lmiss += 1; lru[k] = 1
                    if len(lru) > CH * GROUPS: lru.popitem(last=False)
            items = plan(now, l, want, length - 1)
            if repeat and l % 7 == 0:
                m0 = miss; again = plan(now, l, want, length - 1); assert again == items and miss == m0, "a repeated step differs"
            waiting.append((now, l, items))
            if grown:                                                   # the newest unit is full: it goes to flash, from now on it may be given away
                c, g = there[l][length - 1]; owner[c][g][3] = True
        if grown: length += 1
        if step == steps // 2: m1, t1, l1 = miss, total, lmiss
    for l in range(LAY):
        for u, (c, g) in there[l].items(): assert owner[c][g][:2] == [u, l]
    return (miss - m1) / (total - t1), (lmiss - l1) / (total - t1), longest
for name, kw in (("114K tokens", {}), ("294K tokens", dict(units=18000)), ("294K, choices jump more", dict(units=18000, hot=.8)), ("all units of a layer in one channel", dict(units=18000, one_channel=True)), ("steps repeated", dict(repeat=True))):
    a, b, n = play(**kw)
    print(f"{name:38s} missing {a:.3%} with the pointer rule, {b:.3%} with an exact LRU; longest search {n} blocks")
try: play(units=18000, one_channel=True, plant=1); print("PLANTED MISTAKE NOT FOUND")
except AssertionError as e: print("planted mistake (gives away without looking at the age):", e)

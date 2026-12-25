#!/usr/bin/env python3
"""Induction over k cycles, one assertion after the other: python goals.py model.smt2 k [solver [seconds [i/n]]]

Assumed: all assertions in the k cycles before, and in the last cycle those that have been shown already (nothing is assumed
for itself). So it proves the same as one large question, but the solver gets many small ones, and each has its own time.
One that takes longer than so many seconds, or does not hold yet, comes again when the others are shown and can help.
i/n: only every n-th assertion, from the i-th on; n such runs together are the whole proof.
It begins with a check that the assumptions do not contradict each other.
`SMTIO` names the folder with smtio.py of Yosys."""
import os, re, sys, time

sys.path.insert(0, os.environ["SMTIO"])
from smtio import SmtIo, SmtOpts                        # noqa: E402

name, k = sys.argv[1], int(sys.argv[2])
opts = SmtOpts()
opts.solver = sys.argv[3] if len(sys.argv) > 3 else "yices"
opts.timeout = int(sys.argv[4]) if len(sys.argv) > 4 else 0
i, n = map(int, sys.argv[5].split("/")) if len(sys.argv) > 5 else (0, 1)
opts.unroll, opts.timeinfo, opts.logic = True, False, None
smt = SmtIo(opts=opts)
goals = []
with open(name) as f:
    for line in f:
        smt.write(line)
        m = re.match(r"; yosys-smt2-assert (\d+) (\S+)", line)
        if m:
            goals.append((int(m[1]), m[2]))
top, goals = smt.topmod, goals[i::n]
for s in range(k + 1):
    smt.write(f"(declare-fun s{s} () |{top}_s|)")
for s in range(k, -1, -1):
    smt.write(f"(assert (|{top}_u| s{s}))")
    smt.write(f"(assert (|{top}_h| s{s}))")
    smt.write(f"(assert (not (|{top}_is| s{s})))")
    if s < k:
        smt.write(f"(assert (|{top}_t| s{s} s{s + 1}))")
        smt.write(f"(assert (|{top}_a| s{s}))")
if smt.check_sat(["sat", "unsat", "unknown"]) == "unsat":
    print("Status: EMPTY: no state satisfies what is assumed", flush=True)
    sys.exit(1)
while goals:
    rest = []
    for i, n in goals:
        t = time.time()
        smt.write("(push 1)")
        smt.write(f"(assert (not (|{top}_a {i}| s{k})))")
        r = smt.check_sat(["sat", "unsat", "unknown"])
        smt.write("(pop 1)")
        if r == "unsat":
            smt.write(f"(assert (|{top}_a {i}| s{k}))")
        else:
            rest.append((i, n))
        print(f"goal {n} {({'unsat': 'holds', 'sat': 'open'}).get(r, 'late')} {time.time() - t:.1f} s", flush=True)
    if len(rest) == len(goals):
        break
    goals = rest
print("Status: " + ("FAILED: " + " ".join(n for _, n in goals) if goals else "PASSED"), flush=True)
smt.write("(exit)")
smt.wait()

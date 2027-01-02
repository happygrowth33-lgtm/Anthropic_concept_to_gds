#!/usr/bin/env python3
"""Tests the reference and the checker before any RTL: the die of mini.cpp (nodes that replay the reference on a network that only delays).

  python test_check.py FOLDER [--bin mini] [--seeds 3] [--only NAME ..]        FOLDER as prep.py made it

1. Runs without a fault, other seeds and speeds of the nodes: the checker has to accept them.
2. Every planted fault, struck at two different moments: the checker has to find it, and it has to be one of the checks that this fault belongs to."""
import argparse
import contextlib
import io
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import check                                                            # noqa: E402

# fault: (what happens, checks that may find it, moments: the n-th chance)
FAULTS = {
    "add_too_early": ("an ADD leaves before the last acknowledgement", {"end"}, (0, 40)),
    "add_lost": ("an ADD is never sent", {"end"}, (0, 90)),
    "add_twice": ("an ADD is sent twice", {"end"}, (3, 90)),
    "add_value": ("an ADD counts one too many", {"end"}, (3, 60)),
    "no_wait": ("a record starts without waiting for its counter", {"start"}, (5, 400)),
    "answer_to_neighbour": ("the answer of a request goes to the tile beside", {"read"}, (3, 300)),
    "asks_neighbour": ("the word beside the right one is asked for", {"read"}, (3, 700)),
    "writes_neighbour": ("a result goes to the word beside its place", {"write"}, (3, 700)),
    "bit": ("one bit of a result is wrong", {"write"}, (3, 900)),
    "write_lost": ("a result is not sent", {"write"}, (3, 900)),
    "quarter": ("a sum of the engine goes to the wrong quarter", {"write", "place"}, (3, 200)),
    "act_word": ("activations go to the wrong word of the store", {"write"}, (3, 100)),
    "mark_lost": ("the last choice comes without its mark", {"write"}, (0, 3)),
    "token": ("one bit of a token is wrong", {"token"}, (0, 2)),
    "place_kept": ("a place of the record queue is not given back", {"place"}, (2, 60)),
    "place_twice": ("a place of the record queue is given back twice", {"place"}, (2, 60)),
    "too_many_fields": ("a node opens more requests than it may", {"place"}, (0, 60)),
    "old_word": ("the memory answers with a word as it was before its last write", {"read"}, (30, 400)),
    "memory_bit": ("one bit of an answer is wrong", {"read"}, (30, 9000)),
    "ack_lost": ("a write is not acknowledged", {"place", "end"}, (3, 900)),
    "ack_twice": ("a write is acknowledged twice", {"place"}, (3, 900)),
    "ack_to_neighbour": ("an acknowledgement goes to the node beside", {"place"}, (3, 900)),
    "copy_too_many": ("an answer goes to one tile too many", {"read"}, (30, 200)),
    "table_word": ("one bit of a record is wrong", {"table"}, (3, 60)),
    "request_word": ("one bit of a request table is wrong in all nodes", {"table"}, (0, 8)),
    "record_twice": ("a record is sent twice", {"table"}, (3, 60)),
    "record_missing": ("a record is left out", {"table"}, (3, 60)),
    "record_without_place": ("a record is sent although its queue is full", {"place"}, (0, 5)),
    "net_lost": ("the network loses a copy", {"net"}, (30, 5000)),
    "net_twice": ("the network delivers a copy twice", {"net"}, (30, 5000)),
    "net_bit": ("the network changes a bit", {"net"}, (30, 5000)),
    "net_order": ("a packet overtakes an older one of its sender", {"net"}, (2000, 5000)),
}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("folder")
    a.add_argument("--bin", default="mini")
    a.add_argument("--seeds", type=int, default=3)
    a.add_argument("--only", nargs="*")
    a = a.parse_args()
    ref = check.load_ref(a.folder)
    wrong = 0

    def go(**o):
        r = subprocess.run([a.bin, f"dir={a.folder}", *(f"{k}={v}" for k, v in o.items())], capture_output=True, text=True)
        c = check.Check(a.folder, keep=ref, limit=4).run()
        with contextlib.redirect_stdout(io.StringIO()): n = c.report(True)
        return r.stdout.strip().split("\n"), c, n

    for seed in range(1, a.seeds + 1):
        if a.only: break
        for slow in (0, 6):
            out, c, n = go(seed=seed, slow=slow)
            wrong += n > 0
            print(f"clean, seed {seed}, slow {slow}: {'accepted' if not n else 'REFUSED: ' + '; '.join(c.errors[:3])}  ({out[-1]})", flush=True)
    for name, (what, by, at) in FAULTS.items():
        if a.only and name not in a.only: continue
        for k in at:
            out, c, n = go(seed=7, plant=name, at=k)
            struck = next((l for l in out if l.startswith("fault ")), "")
            hit = set(c.count) & by
            if "never had" in struck: res = "NOT PLANTED"; wrong += 1
            elif not n: res = "NOT FOUND"; wrong += 1
            else: res = f"found by {', '.join(f'{k} {v}' for k, v in c.count.items() if v)}" + ("" if hit else "  BUT NOT BY " + "/".join(by)); wrong += not hit
            stop = " stop" if any(l.startswith("STOP") for l in out) else ""
            print(f"{name:20s} at {k:5d} ({struck.split(': ')[-1]}{stop}): {res} | {next((e for e in c.errors if e.split()[0] in by), (c.errors or ['-'])[0])[:170]}", flush=True)
    print(f"{'ALL AS EXPECTED' if not wrong else str(wrong) + ' WRONG'}")
    return wrong


if __name__ == "__main__": sys.exit(bool(main()))

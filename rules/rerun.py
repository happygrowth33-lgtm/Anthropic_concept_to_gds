#!/usr/bin/env python3
"""Which stored results did not run on the files of today, what hangs on them, and a safe way to repeat them.

  python rules/rerun.py --list [WORDS]             every stored row, result file and layout that is older than the files of today, with its command, the time it
                                                   takes on one core and the values that hang on it. What decides a verdict comes first
  python rules/rerun.py --run WORDS [--jobs N]     repeats the commands whose name or line contains WORDS (~ in front: a pattern), N at the same time
  python rules/rerun.py --check                    exit code 1 if a value of the ontology hangs on a row without a command, without a digest, or with
                                                   the digest of other files

--run works in a copy of the sources, so nobody can change a file during the run. The old rows of the command are taken out of the copy first: what
stands there afterwards was written by this run. It passed if the command ended well, wrote its rows, no test failed, at least one passed, at least one
result was compared, and no row speaks against itself.
  passed   the new rows replace the old ones, with date, digest of the sources and the time they took
  failed   the old rows do not stay as if nothing had happened: verdicts of tests are stored as failed, and other rows get a line `failed` in
           results/index.toml, with which none of their values counts any more, until a repeat has passed
Every repeat, good or bad, is one more line in results/reruns.jsonl; nothing is ever taken out there. Layouts are only listed.
"""
import argparse
import fcntl
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from queue import Empty, Queue

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
sys.path[:0] = [str(ROOT / "ontology"), str(ROOT / "rules")]
sys.dont_write_bytecode = True
import evidence                                             # noqa: E402
import index                                                # noqa: E402
from stored import Stored, Tree, Wrong, faults, signed      # noqa: E402

COPIED = ("rtl", "tb", "model", "flow", "wip", "rules", "ontology", "third_party", "results")
# simulated ns per second on one core of a busy machine, from the logs of 25 December. Only for rows that do not say how long they took
PACE = [(r"tb/run\.py m4 ", 2900), (r"tb/run\.py bandwidth", 48900), (r"tb/hbf/run\.py", 6300), (r"tb/hbf_wr/run\.py", 7300), (r"tb/hbf_blk/run\.py wear", 52600), (r"tb/hbf_blk/run\.py", 1380),
        (r"tb/hbf_boot/run\.py therm", 43800), (r"tb/hbf_boot/run\.py time", 18200), (r"tb/hbf_boot/run\.py", 6900), (r"tb/hbf_csr/run\.py", 5900), (r"tb/hbf_top/run\.py", 1130), (r"tb/hbf_die/run\.py", 4500),
        (r"tb/hbf_client/run\.py", 2240)]
HOURS = 6                                                   # after that a command counts as hanging
AGE = ("today", "older", "unknown")
RANKS = ["stands between a requirement and `confirmed`", "decides a requirement that is conditional", "belongs to a requirement that is missed or open", "only tests of rules, statements and findings", "nothing hangs on it"]


def key(command):
    """Two lines that ask for the same run have the same key, whatever the order of their settings."""
    front, back = evidence.words(command)
    script = re.search(r"\S+\.(?:py|sh)\b", command)
    return script[0] if script else command, tuple(sorted((k, v.strip("'")) for k, v in front.items() if k not in ("JOBS", "BUILD_ROOT", "RESULTS_DIR", "KEEP"))), tuple(back)


class Unit:
    """What one command wrote into one file."""
    def __init__(self, file, command, rows, state, why, where=None, part=False, tests=False, lost=""):
        self.file, self.command, self.rows, self.state, self.why = file, command, rows, state, why
        self.where, self.part, self.verdicts, self.lost = where, part, tests, lost      # `where`: its own lines in results/index.toml; `part`: other commands write into the file, too
        self.values, self.tests, self.rank = [], [], 4

    @property
    def name(self):
        return self.file + (f"#{self.command if self.verdicts or 'command' in (self.where or {}) else ' '.join(map(str, self.where.values()))}" if self.part else "")

    def seconds(self):
        """(time, is it measured?)"""
        rows = [r for r in self.rows if isinstance(r, dict)]
        if known := [r["seconds"] for r in rows if isinstance(r.get("seconds"), (int, float))]:
            return max(known), True
        ns = sum(r.get("simulated_ns") or r.get("simulated_cycles") or 1000 * (r.get("simulated_us") or r.get("finish_us") or 0) for r in rows)
        pace = next((p for sign, p in PACE if re.search(sign, self.command)), None)
        return (ns / pace, False) if ns and pace else (None, False)

    def stop(self):
        """Why nobody can type this command today, or nothing."""
        if self.lost or "<" in self.command:
            return self.lost or "the command is only a form: this layout has no line of its own"
        for f in re.findall(r"\b(?:tb|model|flow)/[\w/]+\.(?:py|sh)", self.command) or [self.command]:
            if not (ROOT / f).exists():
                return f"{f} is not in the repository"
            for d in re.findall(r"third_party/[\w-]+", (ROOT / f).read_text()):
                if not any((ROOT / d).glob("*")):
                    return f"{d} is empty: fetch the submodules first"
        return ""


def in_index(s):
    """One unit for every command that wrote into a file of results/index.toml."""
    worst = lambda file, rows: max((s.age(file, r if isinstance(r, dict) else None) for r in rows), key=lambda a: AGE.index(a[0]))      # noqa: E731
    for name, e in s.files.items():
        file, own, lost = f"results/{name}", e.get("row", []), e.get("lost", "")
        if not (ROOT / file).exists():
            yield Unit(name, e["command"], [], "missing", "no such file yet", lost=lost)
            continue
        data = s.load(file)
        rows = data if isinstance(data, list) else [data]
        lines = list(dict.fromkeys(x.get("command") for x in rows if isinstance(x, dict)))
        if all(lines) and lines and len(rows) == sum(isinstance(x, dict) for x in rows) and isinstance(data, list):
            for c in lines:
                mine = [x for x in rows if x["command"] == c]
                yield Unit(name, c, mine, *worst(file, mine), {"command": c} if len(lines) > 1 else None, len(lines) > 1, lost=lost)
        elif own:
            seen = []
            for r in own:
                mine = [x for x in rows if all(x.get(k) == v for k, v in r["where"].items())]
                seen += mine
                yield Unit(name, s.command(file, mine[0]) if mine else e["command"], mine, *(worst(file, mine) if mine else ("missing", "no such row")), r["where"], True, lost=lost)
            for x in (x for x in rows if not any(x is y for y in seen)):
                yield Unit(name, s.command(file, x), [x], *worst(file, [x]), {k: x[k] for k in own[0]["where"] if k in x}, True, lost=lost)
        else:
            yield Unit(name, e["command"], [{"seconds": e["seconds"]}] if e.get("seconds") else rows, *worst(file, rows), lost=lost)


def in_benches():
    """One unit for every command in a file with verdicts of tests."""
    for b in evidence.BENCHES:
        got = {}
        try:
            for cmd, path, verdicts, now, row in b.rows():
                u = got.setdefault(cmd, Unit(b.file.name, cmd, [], "today" if now else "older", "" if now else "the sources have changed since", part=True, tests=True))
                u.rows += [row] if not any(row is x for x in u.rows) else []
                u.tests += [(f"{path.relative_to(ROOT).as_posix()}::{t}", v) for t, v in verdicts.items()]
        except Exception as e:                              # a bench whose digest cannot be calculated
            print(f"{b.dir.relative_to(ROOT)}: {type(e).__name__}: {e}", file=sys.stderr)
        yield from got.values()


def units(graph=None):
    """All of them, with the values and tests that hang on each."""
    s = Stored()
    files, benches = list(in_index(s)), list(in_benches())
    if not graph:
        return files + benches
    objects = {o["id"]: o for o in graph["objects"]}
    for m in (o for o in objects.values() if o["type"] == "metric" and o.get("file")):
        try:
            rows = s.rows(m["file"], m.get("where", {}), m.get("at", ()))
        except Wrong:
            rows = []
        for u in (u for u in files if f"results/{u.file}" == m["file"]):
            if u.state == "missing" or not u.part or any(any(r is x for x in u.rows) for r in rows):
                u.values.append(m["id"])
                u.rank = min([u.rank, 3, *({"older": 0, "conditional": 1}.get(objects[r]["status"], 2) for r in m.get("measures", []))])
    needed = {x["to"].removeprefix("test/") for x in graph["links"] if x["link"] == "tested_by"}
    best = {}                                               # of several rows with the same test the one that build.py takes
    for u in benches:
        for t, v in u.tests:
            if t in needed:
                mark = (u.state != "today", v != "passed")
                if t not in best or mark < best[t][1]:
                    best[t] = u, mark
    for t, (u, _) in best.items():
        u.values.append(t)
        u.rank = 3
    return files + benches


def clock(seconds, sure=True):
    if seconds is None:
        return "time unknown"
    return ("" if sure else "about ") + (f"{seconds:.0f} s" if seconds < 90 else f"{seconds / 60:.0f} min" if seconds < 5400 else f"{seconds / 3600:.1f} h")


def fits(u, words):
    return bool(re.search(words[1:], u.name) or re.search(words[1:], u.command)) if words.startswith("~") else words in u.name or words in u.command


def graph_of_today():
    f = ROOT / "ontology/graph.json"
    if not f.exists():
        sys.exit("ontology/graph.json is missing: run python ontology/build.py")
    return json.loads(f.read_text())


def show(words):
    graph = graph_of_today()
    everything = units(graph)
    old = [u for u in everything if u.state != "today" and (not words or fits(u, words))]
    old.sort(key=lambda u: (u.rank, bool(u.stop()), -len(u.values), u.seconds()[0] or 9e9))
    more = lambda names, n: ", ".join(names[:n]) + (f" and {len(names) - n} more" if len(names) > n else "")     # noqa: E731
    total, unsure, last = 0, 0, None
    for u in old:
        if u.rank != last:
            print(f"\n=== {RANKS[u.rank]}")
            last = u.rank
            if u.rank == 4 and not words:
                rest = [x.name for x in old if x.rank == 4]
                print(f"{len(rest)} rows, for example {more([x[:70] for x in rest], 3)}. Nobody has to repeat them")
                break
        sec, sure = u.seconds()
        if not u.stop():
            total, unsure = total + (sec or 0), unsure + (sec is None)
        print(f"{u.state:8} {u.name}\n         {u.stop() or clock(sec, sure)}; {u.why}\n         {more([x.split('::')[-1] for x in u.values], 8) or 'no value'}\n         {u.command}")
    never = {}
    for o in graph["objects"]:
        if o["type"] == "test" and o["state"] == "not run":
            never.setdefault(o["name"].split("::")[0], []).append(o["name"].split("::")[1])
    if never and not words:
        print("\n=== tests of rules and statements that no stored row has")
        for f, names in sorted(never.items()):
            print(f"         {f}: {more(sorted(names), 9)}")
    needed = [u for u in old if u.rank < 4]
    print(f"\n{sum(u.state == 'today' for u in everything)} stored results ran on the files of today, {len(needed)} on which something hangs did not; {sum(bool(u.stop()) for u in needed)} of these cannot be repeated as they stand")
    print(f"known times add up to {clock(total, False)} on one core, without the builds; {unsure} have no time")


def check():
    """Every value of the ontology that comes from a file."""
    graph, s, bad, good = graph_of_today(), Stored(), [], 0
    for m in (o for o in graph["objects"] if o["type"] == "metric" and o.get("file") and not o.get("pending")):
        try:
            e, rows = s.entry(m["file"]), s.rows(m["file"], m.get("where", {}), m.get("at", ()))
            state, why = max((s.age(m["file"], r) for r in rows), key=lambda a: AGE.index(a[0]))
            why = ["no command"] * any("<" in s.command(m["file"], r) for r in rows) + [e.get("lost")] * bool(e.get("lost")) + [why] * (state != "today" and not e.get("lost")) + [f for f in s.faults(m["file"], rows[0]) if f.startswith("repeat of")]
        except Wrong as x:
            why = [str(x)]
        good += not why
        bad += [f"{m['id']:18} {Path(m['file']).name}: {'; '.join(why)}"] * bool(why)
    print(*bad, f"{good} values hang on a row of today's files, {len(bad)} do not", sep="\n")
    sys.exit(bool(bad))


# --------------------------------------------------------------------------------------- repeat
def like(old, data):
    """The text of `data` in the layout of the file it replaces, so that a difference shows only what has changed."""
    one = lambda x: json.dumps(x, ensure_ascii=False)       # noqa: E731
    lines = lambda d: ("{\n" + ",\n".join(f" {one(k)}: {one(v)}" for k, v in d.items()) + "\n}\n") if isinstance(d, dict) else "[\n" + ",\n".join(" " + one(r) for r in d) + "\n]\n"       # noqa: E731
    ways = [lines] + [lambda d, i=i, a=a, s=s, e=e: json.dumps(d, indent=i, ensure_ascii=a, sort_keys=s) + e for i in (1, 2, None) for a in (True, False) for s in (False, True) for e in ("\n", "")]
    ways.append(lambda d: "[" + ",\n ".join(json.dumps(r) for r in d) + "]\n")
    try:
        before = json.loads(old)
        return next((w for w in ways if w(before) == old), lines)(data)
    except ValueError:
        return lines(data)


def split(u, data):
    """(the file without the rows of this command, these rows). The first is None if the command writes the whole file."""
    same = lambda c: key(c) == key(u.command)               # noqa: E731
    if u.verdicts:
        of = lambda k, v: isinstance(v, dict) and same(v.get("command", k))       # noqa: E731
        rest = {k: v for k, v in data.items() if not of(k, v)}
        if isinstance(rest.get("tests"), dict):             # hbf_top_tests.json has the form of the first days, too
            rest["tests"] = {k: v for k, v in rest["tests"].items() if not of("", v)}
        return rest, {k: v for k, v in data.items() if of(k, v)}
    if u.part:
        return [r for r in data if not same(r.get("command", ""))], [r for r in data if same(r.get("command", ""))]
    return None, data


def parts(d, need):
    """The rows of a file that keeps them under names, as attn_performance.json does: every inner one with a field that a row has to have. A file without such inner ones is one row."""
    inner = [r for v in d.values() if isinstance(v, dict) for r in parts(v, need) if any(k in r for k in need)]
    return inner if inner and not any(k in d for k in need) else [d]


def judge(u, mine, old, code, log, s):
    """Why this repeat did not pass; nothing if it did."""
    lines = log.splitlines()
    tail = next((x.strip()[:160] for x in reversed(lines) if re.search(r"Error|assert|FAIL|refused|not found|No such", x)), lines[-1].strip()[:160] if lines else "no output")
    why = [f"the command ended with {code}: {tail}"] * bool(code)
    sums = [list(map(int, x)) for x in re.findall(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+) SKIP=(\d+)", log)]
    ran, passed, failed = (sum(x[i] for x in sums) for i in range(3))
    why += [f"{failed} of {ran} tests failed"] * bool(failed)
    if not mine:
        return why or [f"the command wrote no rows for results/{u.file}"]
    e = {} if u.verdicts else s.files[u.file]
    rows = list(mine.values()) if u.verdicts else mine if isinstance(mine, list) else parts(mine, (*e.get("zero", ()), *e.get("some", ())))
    compared = 0
    for r in (r for r in rows if isinstance(r, dict)):
        if u.verdicts:
            seen = re.findall(r'"(passed|failed)"', json.dumps(r["tests"])) if isinstance(r.get("tests"), dict) else ["passed"] * int(r.get("passed") or 0) + ["failed"] * len(r.get("failed") or [])
            why += [f"failed: {', '.join(map(str, r['failed'][:4]))}" if isinstance(r.get("failed"), list) else f"{seen.count('failed')} tests failed"] * ("failed" in seen)
            compared += seen.count("passed")
        else:
            why += faults(r, e.get("zero", ()), e.get("some", ()))
            compared += sum(v for k, v in r.items() if k in ("results", "bytes_checked", "compared", "checked", "pages") and isinstance(v, (int, float)))
    if u.verdicts or "tb/" in u.command:
        why += ["nothing says that a test passed or that a result was compared"] * (not passed and not compared)
        why += [f"only {len(rows)} rows instead of {len(old)}"] * (not u.verdicts and isinstance(old, list) and len(rows) < len(old))
    return list(dict.fromkeys(why))


class Desk:
    """A copy of the sources in which one command after the other runs."""
    def __init__(self, folder):
        self.dir = folder
        for part in (p for p in COPIED if (ROOT / p).exists()):
            shutil.rmtree(folder / part, ignore_errors=True)
            shutil.copytree(ROOT / part, folder / part, ignore=shutil.ignore_patterns("__pycache__", ".git"))
        self.sources = Tree(root=folder)

    def run(self, u):
        s, out = Stored(), self.dir / "results"
        shutil.rmtree(out)
        shutil.copytree(RESULTS, out)                       # models read what other commands have just measured
        writes = s.files.get(u.file, {}).get("writes", u.file)
        file, old = out / writes, None
        if file.exists():
            rest, old = split(u, json.loads(file.read_text()))
            file.unlink() if rest is None else file.write_text(like(file.read_text(), rest))
        if writes != u.file and (out / u.file).exists():
            old = split(u, json.loads((out / u.file).read_text()))[1]
        before = {f.name: f.read_bytes() for f in out.iterdir() if f.is_file()}
        front, _ = evidence.words(u.command)
        env = {k: v for k, v in os.environ.items() if k not in ("BUILD_ROOT", "RESULTS_DIR", "RESULTS", "CASE", "TESTCASE", "SEED", "NAME")}
        env |= {"JOBS": os.environ.get("JOBS", "1"), "KEEP": "1"} | {k: v.strip("'") for k, v in front.items()}     # KEEP: the simulator of the last run, if it has the same sources
        line = u.command[re.match(r"(?:\w+=(?:'[^']*'|\S*)\s+)*", u.command).end():]
        start, began, log = time.time(), datetime.now(timezone.utc), self.dir / "last.log"
        with open(log, "w") as f:
            try:
                code = subprocess.run(["bash", "-c", line] if "&&" in line else shlex.split(line), cwd=self.dir, env=env, stdout=f, stderr=subprocess.STDOUT, timeout=HOURS * 3600).returncode
            except subprocess.TimeoutExpired:
                code = f"no end after {HOURS} h"
            except OSError as e:
                code = str(e)
        seconds, text, mine = round(time.time() - start), log.read_text(errors="replace"), None
        if file.exists():
            try:
                mine = split(u, json.loads(file.read_text()))[1]
            except ValueError as e:
                code = code or f"{writes} cannot be read: {e}"
        elif printed := re.findall(r"(?m)^\{.*\}$", text):  # a program that prints its rows
            mine = [json.loads(x) for x in printed]
        why = judge(u, mine, old, code, text, s)
        beside = [f.name for f in out.iterdir() if f.is_file() and f.name not in (writes, "index.toml") and before.get(f.name) != f.read_bytes()]
        e = s.files.get(u.file, {})
        starts = next((r["start"] for r in e.get("row", []) if r["where"] == u.where and r.get("start")), None) or e.get("start")
        return dict(began=began, seconds=seconds, why=why, mine=mine, log=log, beside=beside, digest=self.sources.digest(starts) if starts else None)


def broken(verdicts):
    return {k: broken(v) if isinstance(v, dict) else "failed" for k, v in verdicts.items()}


def keep(u, got, desk):
    """Writes the new rows with date and digest, or the failure."""
    path, when, why = RESULTS / u.file, f"{got['began']:%Y-%m-%dT%H:%M}", got["why"]
    with open(RESULTS / "reruns.jsonl", "a") as book, open(path, "a+") as f:
        fcntl.flock(book, fcntl.LOCK_EX)
        fcntl.flock(f, fcntl.LOCK_EX)                       # as the benches do it
        f.seek(0)
        old = f.read()
        data = json.loads(old) if old else None
        rest, was = split(u, data) if data is not None else ({} if u.verdicts else None, {})
        s, new = Stored(), None
        if u.verdicts:                                      # a failure stands in the row itself
            rows = got["mine"] or {k: dict(v) for k, v in was.items()} or {u.command: {}}
            for v in rows.values():
                if why and not got["mine"]:                 # the bench did not come far enough to write anything
                    bench = next(b for b in evidence.BENCHES if b.file.name == u.file)
                    v |= bench.today(evidence.load(bench.dir / "run.py"), *evidence.words(u.command)) | {"date": f"{when.replace('T', ' ')} UTC"}
                    v |= {"tests": broken(v["tests"])} if isinstance(v.get("tests"), dict) else {"passed": 0, "failed": [f"everything: {why[0]}"]}
                v["seconds"] = got["seconds"]
            new = dict(sorted((rest | rows).items()))
        elif not why:
            new = (rest or []) + got["mine"] if u.part else got["mine"]
        if new is not None:
            f.truncate(0)
            f.write(like(old, new) if old or not (desk.dir / "results" / u.file).exists() else (desk.dir / "results" / u.file).read_text())
            f.flush()
        elif not old:
            path.unlink()                                   # there was no file, and there is still none
        if not u.verdicts:
            entry, own = s.files[u.file], isinstance(got["mine"], list) and all(map(signed, got["mine"]))      # the rows carry their own digest
            if why:
                index.put(u.file, {"failed": f"repeat of {when}: {'; '.join(why[:3])}"}, u.where)
            else:
                index.put(u.file, {"at": when, "commit": index.git("rev-parse", "--short", "HEAD") or None, "digest": None if own else got["digest"], "seconds": got["seconds"], "failed": None}, u.where)
                if not u.part or not old or entry.get("content") in (None, s.content(f"results/{u.file}")):
                    index.put(u.file, {"content": Stored().content(f"results/{u.file}")})
                else:
                    print(f"          results/{u.file} was changed by hand before: its other rows still do not count", flush=True)
            for name in got["beside"] if not why else ():   # what the command wrote beside its file
                if name in s.files:
                    print(f"          it also wrote results/{name}, which has a line of its own: --run {name}", flush=True)
                else:
                    shutil.copy2(desk.dir / "results" / name, RESULTS / name)
        book.write(json.dumps({"at": when, "name": u.name, "command": u.command, "seconds": got["seconds"], "verdict": "failed" if why else "passed"} | ({"why": why[:5]} if why else {}), ensure_ascii=False) + "\n")


def repeat(words, jobs):
    todo = {}
    for u in units():
        if fits(u, words):
            todo.setdefault((u.file, key(u.command)), u)
    for k, u in list(todo.items()):
        if why := u.stop() or ("a layout takes hours and its own folder: type its command there" if "flow/" in u.command else ""):
            print(f"not here  {u.name}: {why}")
            del todo[k]
    if not todo:
        sys.exit(f"nothing to repeat with {words}")
    top, failed = Path(os.environ.get("BUILD_ROOT", ROOT / "build")) / "rerun", []

    def desk(n, line):
        d = Desk(top / str(n))
        while True:
            try:
                u = line.get_nowait()
            except Empty:
                return
            print(f"starts    {u.command}", flush=True)
            got = d.run(u)
            if got["why"]:                                  # the next run writes over last.log
                got["log"] = shutil.copy2(got["log"], top / f"{re.sub(r'[^A-Za-z0-9]+', '_', u.name)[:80]}.log")
                failed.append(u)
            keep(u, got, d)
            print(f"{'FAILED' if got['why'] else 'passed'}    {u.name}, {clock(got['seconds'])}" + "".join(f"\n          {w}" for w in got["why"][:5]) + (f"\n          log: {got['log']}" if got["why"] else ""), flush=True)
    for calculated in (False, True):                        # the models come last: some of them read what the circuits have measured
        line = Queue()
        for u in sorted((u for u in todo.values() if ("model/" in u.command) == calculated), key=lambda u: (key(u.command)[0], key(u.command)[2])):
            line.put(u)                                     # what needs the same simulator stands together
        n = min(jobs, line.qsize())
        with ThreadPoolExecutor(max(n, 1)) as pool:
            for x in [pool.submit(desk, i, line) for i in range(n)]:
                x.result()
    print(f"{len(todo) - len(failed)} passed, {len(failed)} failed. Now python ontology/build.py shows what has changed")
    sys.exit(bool(failed))


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--list", nargs="?", const="", metavar="WORDS")
    a.add_argument("--run", metavar="WORDS")
    a.add_argument("--jobs", type=int, default=1, metavar="N")
    a.add_argument("--check", action="store_true")
    o = a.parse_args()
    if o.run:
        repeat(o.run, max(1, o.jobs))
    elif o.check:
        check()
    elif o.list is not None:
        show(o.list)
    else:
        a.error("--list, --run or --check")


if __name__ == "__main__":
    main()

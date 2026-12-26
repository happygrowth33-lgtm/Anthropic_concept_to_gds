"""What the stored results of the benches prove about a single test. No bench runs here.

  Evidence().of("tb/hbf_wr/test_hbf_wr.py::fields")  ->  ("ok", "SEED=1 python tb/hbf_wr/run.py write")

  ok       passed on the sources of today
  older    passed, but on other sources than those of today: no proof
  failed   the newest result on the sources of today is a failure, or there is only a failed one, or the test expects a fault that is still there
  not run  no stored result has this test
  missing  there is no such test

Every bench writes the digest of its sources beside the verdict. Its own run.py is loaded to calculate the digest of today; the packages of the
simulator that it imports are replaced by empty ones.

Most benches store how many tests passed and the names of those that failed. So a test counts as passed only if the numbers say that it was there:
  python rules/evidence.py --ran     writes rules/ran.json: the tests of rows that are older than the bench of today, from the commit that brought the row
"""
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import types
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EMPTY = {"cocotb_tools": (), "cocotb_tools.runner": ("get_runner",), "cocotb_tools.check_results": ("get_results",)}
RANK = ["missing", "not run", "older", "failed", "ok"]
RAN = ROOT / "rules/ran.json"


def load(path):
    """run.py of a bench as a module, without its main()."""
    kept, bytecode, before = {n: sys.modules.get(n) for n in EMPTY}, sys.dont_write_bytecode, set(sys.modules)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(path.parent))        # it may import a file that lies beside it
    for n, names in EMPTY.items():
        sys.modules[n] = types.ModuleType(n)
        for x in names:
            setattr(sys.modules[n], x, None)
    try:
        m = types.ModuleType("bench")
        m.__file__ = str(path)
        tree = ast.parse(path.read_text())
        tree.body = [n for n in tree.body if ast.unparse(n) != "main()"]        # some call it without asking for __main__
        exec(compile(tree, str(path), "exec"), m.__dict__)
        return m
    finally:
        sys.dont_write_bytecode = bytecode
        sys.path.remove(str(path.parent))
        for n in set(sys.modules) - before:     # another bench has a file of the same name
            if str(getattr(sys.modules[n], "__file__", None) or "").startswith(str(ROOT / "tb")):
                del sys.modules[n]
        for n, old in kept.items():
            if old is None:
                del sys.modules[n]
            else:
                sys.modules[n] = old


class Marks(dict):
    """{test: (scenes, condition for leaving it out, the fault that it expects)}, and the names that the file gives to something."""
    names = {}


def marks(text):
    """The tests of a file: the functions with a decorator. Scenes are those of cocotb.parametrize, 0 if nobody can count them."""
    body, out = ast.parse(text).body, Marks()
    named = {}
    for n in (n for n in body if isinstance(n, ast.Assign)):
        for x in n.targets:
            if isinstance(x, ast.Name):
                named[x.id] = n.value
            elif isinstance(x, ast.Tuple) and isinstance(n.value, ast.Tuple) and len(x.elts) == len(n.value.elts):
                named |= {a.id: v for a, v in zip(x.elts, n.value.elts) if isinstance(a, ast.Name)}
    out.names = {k: ast.unparse(v) for k, v in named.items()}
    for f in body:
        if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) or not f.decorator_list:
            continue
        scenes, skip, fault = 1, "", "a known fault" * f.name.startswith("known_")
        for d in f.decorator_list:
            d = named.get(d.id, d) if isinstance(d, ast.Name) else d
            what = ast.unparse(d.func if isinstance(d, ast.Call) else d).split(".")[-1]
            keys = {k.arg: k.value for k in d.keywords} if isinstance(d, ast.Call) else {}
            if "skip" in keys or what.startswith("skip"):
                skip = " or ".join(f"({x})" for x in (skip, ast.unparse(keys["skip"]) if "skip" in keys else ast.unparse(d.args[0]) if isinstance(d, ast.Call) and d.args else "True") if x)
            if what == "xfail" or any(k in keys and ast.unparse(keys[k]) not in ("False", "()", "None") for k in ("expect_fail", "expect_error")):
                fault = "a known fault" + (f", {keys['reason'].value}" if isinstance(keys.get("reason"), ast.Constant) else "")
            if what == "parametrize":
                for v in [*keys.values(), *d.args]:
                    scenes *= len(v.elts) if isinstance(v, (ast.List, ast.Tuple)) and v not in d.args else 0
        out[f.name] = scenes, skip, fault
    return out


class Names(dict):
    """What the names of a file mean when this command runs, for the conditions of its tests."""
    def __init__(self, marks, env, args):
        super().__init__(os=types.SimpleNamespace(environ={"KIND": args[0], "HBF_PARAMS": ",".join(args[1:])} | env))
        self.said = marks.names

    def __missing__(self, name):
        self[name] = v = eval(self.said[name], {"__builtins__": {"int": int, "str": str, "dict": dict, "len": len}}, self)
        return v


def left_out(marks, env, args):
    """{test: True, False, or None if nobody can work it out}"""
    names, out = Names(marks, env, args), {}
    for n, (_, skip, _) in marks.items():
        try:
            out[n] = bool(eval(skip, {"__builtins__": {}}, names)) if skip else False
        except Exception:
            out[n] = None
    return out


@lru_cache(None)
def tests_of(path):
    return marks(path.read_text()) if path.exists() else Marks()


def tests_in(path):
    """Names of the tests of a file, in its order."""
    return list(tests_of(path))


def worst(verdicts):
    """One failure is enough; "" if one was left out or if there is none at all."""
    v = set(verdicts)
    return "failed" if any(x.startswith(("failed", "known")) for x in v) else "passed" if v == {"passed"} else ""


def counted(row, tests, seeds, exact=False):
    """Which of these tests {test: (scenes, left out?)} a row can speak of. It knows only how many ran: so the number has to fit."""
    got, there = row["passed"] + len(row["failed"]), {t: s for t, (s, out) in tests.items() if out is not True}
    sure = {t for t in there if tests[t][1] is False}
    if got == seeds * sum(there.values()) and all(there.values()):
        return set(there)
    needed = seeds * sum(there[t] for t in sure)
    return sure if got == needed and all(there[t] for t in sure) or got > needed and not exact and (len(sure) < len(there) or not all(there.values())) else set()


def words(command):
    """'CASE=a SEED=1 python tb/x/run.py kind A=1' -> settings in front, words behind run.py."""
    front, _, back = command.partition("python ")
    return dict(re.findall(r"(\w+)=('[^']*'|\S*)", front)), back.split()[1:]


class Bench:
    """One file of results. rows(): (command, file of the tests, {test: verdict}, on today's sources?, the stored row)"""
    def __init__(self, folder, stored):
        self.dir, self.file = ROOT / "tb" / folder, ROOT / "results" / stored

    def rows(self):
        if not self.file.exists():
            return
        m = load(self.dir / "run.py")
        for cmd, row in json.loads(self.file.read_text()).items():
            if not isinstance(row, dict) or "run.py" not in cmd + row.get("command", ""):
                continue
            env, args = words(cmd)
            try:
                files = [p for module in self.modules(m, args) if (p := next((p for d in (self.dir, self.dir.parent) if (p := d / f"{module}.py").exists()), None))]
                now = all(row.get(k) == v for k, v in self.today(m, env, args).items())
                for path, seen in self.verdicts(files, row, cmd, now).items():
                    if seen:
                        yield cmd, path, seen, now, row
            except (KeyError, FileNotFoundError, IndexError):
                continue                                    # a kind that the bench no longer knows, or a source that is gone

    def modules(self, m, args):
        """Files with the tests of a kind."""
        return [m.SETS[args[0]][1]]

    def today(self, m, env, args):
        """What a row that is written today says about its sources."""
        module = self.modules(m, args)[0]
        return {"sources": m.digest(m.sources(m.SETS[args[0]][0]) + m.scripts(module))}

    def asked(self, files, env, args):
        """{(file, test): (scenes, left out?)} of the tests that a command asks for. `files` is {file: its marks}."""
        case = env.get("CASE", "").strip("'")
        return {(p, n): (m[n][0], out) for p, m in files.items() for n, out in left_out(m, env, args).items() if not case or re.search(case, f"{p.stem}.{n}")}

    def verdicts(self, files, row, cmd, now):
        """{file: {test: passed or failed}}: only what this row can prove."""
        env, args = words(cmd)
        if type(row.get("failed")) is int and type(row.get("passed")) is int:           # misuses of a model, all in the test `misuse`: each has to stop the simulation
            return {p: {"misuse": "passed" if row["passed"] and not row["failed"] else "failed"} for p in files if "misuse" in tests_in(p)}
        failed, tests = row.get("failed"), self.asked({p: tests_of(p) for p in files}, env, args)
        if not isinstance(failed, list) or type(row.get("passed")) is not int:
            return {}
        failed = failed + [x for x in row.get("known", []) if x not in failed]
        bad = {re.split(r"[ ,(/]", f)[0].split(".")[-1] for f in failed}                # "stop/scene=twice, seed 1" is a failure of stop
        if any("stopped" in f or f.startswith("everything") for f in failed):           # the run came to no end: it proves nothing about any of them
            return {p: {n: "failed" for q, n in tests if q == p} for p in files}
        sure = self.ran(row, tests, cmd, now) if bad <= {n for _, n in tests} else set()      # a failure that nobody can place: any test may have failed
        return {p: {n: "failed" if n in bad else "passed" for q, n in tests if q == p and (n in bad or (q, n) in sure)} for p in files}

    def ran(self, row, tests, cmd, now):
        old = json.loads(RAN.read_text()).get(self.file.name, {}).get(cmd, {}) if not now and RAN.exists() else {}
        if old and old["sources"] == row.get("sources"):
            return {(p, n) for p, n in tests if n in old["tests"].get(p.relative_to(ROOT).as_posix(), [])}
        return counted(row, tests, seeds(words(cmd)[0]), exact=not now)


def seeds(env):
    a, _, z = env.get("SEED", "1").partition("-")
    return int(z or a) - int(a) + 1


class Csr(Bench):
    def modules(self, m, args):
        return [f"test_{args[0]}"] if args[0] != "sizes" else []

    def today(self, m, env, args):
        m.MGT = next((a[4:] for a in args if a.startswith("MGT=")), "")         # decides which files the bench reads
        return {"sources": m.made_from(args[0])}


class Wr(Bench):
    def modules(self, m, args):
        return [m.TESTS[args[0]]]

    def today(self, m, env, args):
        return {"sources": m.digest(m.sources() + m.scripts(args[0]))}


class Blk(Bench):
    def today(self, m, env, args):
        return {"sources": m.digest(m.sources(args[0]) + m.scripts(args[0]))}


class Read(Bench):
    def today(self, m, env, args):
        kept = os.environ.get("DEC")
        os.environ["DEC"] = env.get("DEC", "")
        try:
            return super().today(m, env, args)
        finally:
            os.environ.pop("DEC") if kept is None else os.environ.update(DEC=kept)


class Top(Bench):
    def rows(self):
        if not self.file.exists():
            return
        d = json.loads(self.file.read_text())
        for name, row in d.get("tests", {}).items():        # the form of the first days: no digest, so nobody knows on which sources
            for module in ("test_hbf_top", "test_hbf_rate"):
                if name in tests_in(self.dir / f"{module}.py"):
                    yield row["command"], self.dir / f"{module}.py", {name: "passed" if row["verdict"] == "PASS" else "failed"}, False, row
        yield from super().rows()

    def modules(self, m, args):
        return [m.SETS[args[0]]]

    def today(self, m, env, args):
        return {"sources": m.digest(m.sources() + m.scripts(m.SETS[args[0]]))}


class Die(Bench):
    def modules(self, m, args):
        return m.MODULE[args[0]]

    def today(self, m, env, args):
        return {"sources": f"{m.digest(m.sources(args[0]))} with tests {m.digest_of_tests(args[0])}"}

    def verdicts(self, files, row, cmd, now):
        return {p: {t: w for t, v in row["tests"].items() if t in tests_in(p) and (w := worst(v.values()))} for p in files}

    def rows(self):
        yield from super().rows()
        f = self.file.with_name("hbf_die_starts.json")      # test_link_start puts a seed there as its last step, when every start has ended well
        if f.exists():
            m = load(self.dir / "run.py")
            for cmd, row in json.loads(f.read_text()).items():
                if row.get("seeds"):
                    yield cmd, self.dir / "test_die_link.py", {"test_link_start": "passed"}, self.today(m, *words(cmd)) == {"sources": row.get("sources")}, row | {"file": f.name}


class FlashEnd(Bench):
    """tb/npu: the compute die's end of a channel. Its rows name every test."""
    def modules(self, m, args):
        return [m.MODULE[args[0]]]

    def today(self, m, env, args):
        return {"sources": m.signed(args[0])}

    def verdicts(self, files, row, cmd, now):
        return {p: {t: w for t, v in row["tests"].items() if t in tests_in(p) and (w := worst(v.values()))} for p in files}


class Adapter(Bench):
    """`link` and `link bw` are the tests of tb/link/ with the real adapter in between. Its rows name every test."""
    def modules(self, m, args):
        return ["link/test_link_bw" if "bw" in args else "link/test_link"] if args[0] == "link" else [f"ucie/adapter/{x}" for x in m.SETS[args[0]][1:]]

    def today(self, m, env, args):
        return m.version()

    def rows(self):
        if not self.file.exists():
            return
        m = load(self.dir / "run.py")
        try:
            today = self.today(m, {}, [])
        except FileNotFoundError:
            today = {}
        for row in json.loads(self.file.read_text()).values():
            _, args = words(row.get("command", ""))
            if not args or args[0] != "link" and args[0] not in m.SETS or not isinstance(row.get("tests"), dict):
                continue
            # the digest of this bench does not know the circuits of the link, so a run of `link` is never one of today
            now, seen = args[0] != "link" and bool(today) and all(row.get(k) == v for k, v in today.items()), {}
            for test, v in row["tests"].items():            # name/parameter=value
                seen.setdefault(test.split("/")[0], []).append(v)
            for path in (ROOT / "tb" / f"{x}.py" for x in self.modules(m, args)):
                if got := {t: w for t, v in seen.items() if t in tests_in(path) and (w := worst(v))}:
                    yield row["command"], path, got, now, row


BENCHES = [Csr("hbf_csr", "hbf_csr_tests.json"), Wr("hbf_wr", "hbf_wr_tests.json"), Blk("hbf_blk", "hbf_blk_tests.json"), Bench("hbf_boot", "hbf_boot_tests.json"),
           Read("hbf", "hbf_read_tests.json"), Top("hbf_top", "hbf_top_tests.json"), Die("hbf_die", "hbf_die_tests.json"),
           Adapter("ucie/adapter", "ucie_adapter_tests.json"), FlashEnd("npu", "flash_end_tests.json")]


class Evidence:
    def __init__(self):
        self.seen, self.trouble, self.files = {}, [], {b.file.name for b in BENCHES}
        for b in BENCHES:
            try:
                for cmd, path, verdicts, now, row in b.rows():
                    made = row.get("sources") or " ".join(f"{k} {row[k]}" for k in ("rtl", "bench", "tests_of", "version") if isinstance(row.get(k), str))
                    for name, v in verdicts.items():
                        self.seen.setdefault((path.relative_to(ROOT).as_posix(), name), []).append((now, v, cmd, row.get("file", b.file.name), made or "none", row.get("date", "")))
            except Exception as e:                          # a bench whose digest cannot be calculated proves nothing
                self.trouble.append(f"{b.dir.relative_to(ROOT)}: {type(e).__name__}: {e}")

    def of(self, test):
        """State of a test and the command or the reason."""
        path, _, name = test.partition("::")
        if name not in tests_in(ROOT / path):
            return "missing", "no such test"
        rows = self.seen.get((path, name), [])
        if rows and (fault := tests_of(ROOT / path)[name][2]):          # it passes as long as the fault is there
            return "failed", fault
        for now, verdict, state in ((True, "failed", "failed"), (True, "passed", "ok"), (False, "passed", "older"), (False, "failed", "failed")):
            for r in rows:
                if r[:2] == (now, verdict):
                    return state, r[2]
        return "not run", "no stored result has it"


    def passed(self, wanted):
        """On the sources of today: `test`, or `test in run.py stack` when only runs of this kind can show a fault."""
        test, _, kind = wanted.partition(" in ")
        return self.of(test)[0] == "ok" and (not kind or any(r["today"] and r["verdict"] == "passed" and f"{kind} " in f"{r['command']} " for r in self.rows(test)))

    def rows(self, test):
        """The stored rows that have this test, those on the sources of today first: file, command, digest, date, verdict."""
        path, _, name = test.partition("::")
        got = sorted(self.seen.get((path, name), []), key=lambda r: not r[0])
        return [{"file": f"results/{f}", "command": cmd, "digest": made, "date": date, "verdict": v, "today": now} for now, v, cmd, f, made, date in got]


def stored(file, key):
    """The row of a result file that somebody names as "command", "command#test", "name", "tests.name", "field=value" or number; None if it is not there."""
    path = ROOT / "results" / file
    d = json.loads(path.read_text()) if path.exists() else None
    if key == "file" or d is None:
        return d
    for k in [key] if isinstance(d, dict) and key in d else re.split(r"#|(?<=^tests)\.", key):
        if isinstance(d, list):
            n, _, v = k.partition("=")
            d = d[int(n)] if n.isdigit() and int(n) < len(d) else next((r for r in d if isinstance(r, dict) and v and str(r.get(n)) == v), None)
        elif isinstance(d, dict):
            d = d.get(k, d["tests"].get(k) if isinstance(d.get("tests"), dict) else None)
        else:
            return None
    return d


@lru_cache(None)
def row_digest(command, model=""):
    """What a program that writes `sources` or `source` into its rows would write there today; "" if it does not do that."""
    env, args = words(command)
    path = command.partition("python ")[2].split()[0] if "python " in command else ""
    if path == "model/whole_step.py" or "explore.py --lasting" in command:      # the function source() of whole_step.py alone: the sum of all files behind a row
        path = "model/whole_step.py"
        tree = ast.parse((ROOT / path).read_text())
        tree.body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "source"]
        names = {"__file__": str(ROOT / path), "ROOT": ROOT, "Path": Path, "hashlib": hashlib, "mf": types.SimpleNamespace(FOLDER=ROOT / "model/step/models")}
        try:
            exec(compile(tree, path, "exec"), names)
            return names["source"](model)
        except Exception:
            return ""
    if path == "tb/run.py":
        m = load(ROOT / path)
        top = m.SETS[args[0]][0]
        tb = [ROOT / f"tb/{f}.sv" for f in ("hbf_ch_model", "hbm_model", top)]
        return f"rtl {m.digest(sorted((ROOT / 'rtl').glob('*.sv')))}, bench {m.digest(tb)}"
    if path == "tb/hbf_client/run.py":
        m = load(ROOT / path)
        side = env.get("HBF", m.SIDE)
        return m.digest(m.sources(side, env.get("NPU", "slice")) + m.scripts(args[0], side))
    for b in BENCHES:                                       # a bench that signs its measured rows like its verdicts
        if path == (b.dir / "run.py").relative_to(ROOT).as_posix():
            try:
                return b.today(load(ROOT / path), env, args).get("sources", "")
            except (KeyError, IndexError, FileNotFoundError):
                return ""
    return ""


def history():
    """rules/ran.json: which tests a row had that is older than the bench of today. From the commit that brought the row, if the numbers fit."""
    git, out = lambda *a: subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True).stdout, {}
    if git("rev-parse", "--is-shallow-repository").strip() != "false":
        sys.exit("this needs the whole history of the repository; rules/ran.json stays as it is")
    known = json.loads(RAN.read_text()) if RAN.exists() else {}
    for b in (b for b in BENCHES if b.file.exists() and not isinstance(b, (Die, Adapter))):
        m, file = load(b.dir / "run.py"), b.file.relative_to(ROOT).as_posix()
        for cmd, row in json.loads(b.file.read_text()).items():
            if not isinstance(row, dict) or not isinstance(row.get("failed"), list) or not isinstance(row.get("sources"), str):
                continue
            env, args = words(cmd)
            try:
                files = [d / f"{module}.py" for module in b.modules(m, args) for d in (b.dir, b.dir.parent) if (d / f"{module}.py").exists()]
                if all(row.get(k) == v for k, v in b.today(m, env, args).items()):
                    continue
            except (KeyError, FileNotFoundError, IndexError):
                continue
            commits = git("log", "--format=%h", "--reverse", f"-S{row['sources']}", "--", file).split()
            then = {p: marks(text) for p in files if commits and (text := git("show", f"{commits[0]}:{p.relative_to(ROOT).as_posix()}"))}
            tests = b.asked(then, env, args)
            if sure := counted(row, tests, seeds(env), exact=True):
                out.setdefault(b.file.name, {})[cmd] = {"sources": row["sources"], "commit": commits[0], "tests": {p.relative_to(ROOT).as_posix(): [n for q, n in sorted(sure, key=list(tests).index) if q == p] for p in then}}
            elif (old := known.get(b.file.name, {}).get(cmd)) and old["sources"] == row["sources"]:
                out.setdefault(b.file.name, {})[cmd] = old
            else:
                print(f"{b.file.name}: {cmd}: {row['passed'] + len(row['failed'])} results, {len(tests)} tests in {commits[0] if commits else 'no commit'}: nobody knows which of them ran")
    RAN.write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__" and sys.argv[1:] == ["--ran"]:
    history()
elif __name__ == "__main__":
    ev, count = Evidence(), {}
    for t in sys.argv[1:] or sorted({f"{p}::{n}" for p, n in ev.seen}):
        state, why = ev.of(t)
        count[state] = count.get(state, 0) + 1
        if sys.argv[1:] or state != "ok":
            print(f"{state:8} {t}  [{why}]")
    print(count, *ev.trouble)

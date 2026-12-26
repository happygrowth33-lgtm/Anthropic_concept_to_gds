#!/usr/bin/env python3
"""The assertions of rules/gen/hbf_rules_bind.sv at work.

  python rules/run.py lint [MODULE ...]                every module that has assertions, together with them, through Verilator's front end
  python rules/run.py tb/hbf_csr/run.py regs PL_LG=4   a bench as usual, but with the assertions bound to its circuits

The bench itself is not changed and its stored results are not touched. How often every rule was asked and how often it was broken goes to
results/hbf_rules_tests.json, with the digest of the sources; rules/check.py reads it. Exit code 1 if the bench fails, if a rule is broken, or if
none was ever asked. CASE, SEED and so on work as in the bench.
"""
import fcntl
import json
import os
import re
import subprocess
import sys
import tomllib
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT / "ontology")]
from gen import bind, digest_of                                         # noqa: E402
from stored import Tree                                                 # noqa: E402

BIND = HERE / "gen/hbf_rules_bind.sv"
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME", "-Wno-MULTIDRIVEN", "-Wno-SYNCASYNCNET"]


def bound():
    """Modules that the rules speak of."""
    out = {}
    for f in sorted(HERE.glob("*.toml")):
        for r in tomllib.loads(f.read_text()).get("rule", []):
            if r["kind"] == "invariant":
                out.setdefault(r["module"], []).append(r["id"])
    return out


def modules_in(files):
    return {m for f in files for m in re.findall(r"^\s*module\s+(\w+)", Path(f).read_text(), re.M)}


def without(there, folder):
    """A file with the macros that leave out the assertions of modules that are not in the build."""
    f = folder / "without.sv"
    f.write_text("`define RULES_GO_ON\n" + "".join(f"`define WITHOUT_{m.upper()}\n" for m in bound() if m not in there))
    return f


def in_order(tree, files):
    """Packages in front of the files that use them."""
    names = {n: f for f in files for n in re.findall(r"\bpackage\s+(\w+)\s*;", tree.bare(f))}
    out = []

    def add(f):
        if f not in out:
            for n, p in names.items():
                if p != f and re.search(rf"\b{n}\b", tree.bare(f)):
                    add(p)
            out.append(f)
    for f in sorted(files, key=lambda f: f not in names.values()):
        add(f)
    return out


def lint(folder, only=()):
    tree, bad = Tree(), 0
    for m, ids in bound().items():
        if only and m not in only:
            continue
        start = next(f for f in tree.owners()[m] if f.startswith("rtl/"))
        files = in_order(tree, tree.sources([start]))
        small = ["-GPL_LG=4"] * bool(re.search(r"parameter\s+int\s+PL_LG\b", tree.bare(start)))       # the same circuit with 16 planes, for the time it takes
        off = without({m}, folder)
        p = subprocess.run(["verilator", "--lint-only", *WARN, "--timing", "--assert", *small, "--top-module", m, *(str(ROOT / f) for f in files), str(off), str(BIND)], capture_output=True, text=True)
        print("ok    " if p.returncode == 0 else "FAILED", m, f"{len(files)} files, {len(ids)} rules", flush=True)
        if p.returncode:
            bad += 1
            print("\n".join(p.stderr.splitlines()[:12]))
    return bad


def bench(path, words):
    """The runner of a bench with two more source files, and with its output kept."""
    from cocotb_tools import runner
    make, seen, log = runner.get_runner, {}, []

    def get_runner(*a, **k):
        r = make(*a, **k)
        build, test = r.build, r.test

        def build_with(**o):
            files = [Path(s) for s in o["sources"]]
            seen["files"], there = files, modules_in(files)
            seen["modules"] = sorted(set(bound()) & there)
            o["sources"] = files + [without(there, Path(o["build_dir"])), BIND]
            o["build_args"] = [*o.get("build_args", []), "-Wno-MULTIDRIVEN", "-Wno-SYNCASYNCNET"]      # only the assertions need these two
            return build(**o)

        def test_with(**o):
            o["log_file"] = Path(o["build_dir"]) / f"rules_{len(log)}.log"
            log.append(o["log_file"])
            seen["test"] = o["test_module"]
            return test(**o)
        r.build, r.test = build_with, test_with
        return r
    runner.get_runner = get_runner
    m = types.ModuleType("bench")
    m.__file__, sys.argv = str(ROOT / path), [path, *words]
    sys.path.insert(0, str((ROOT / path).parent))
    exec(compile((ROOT / path).read_text(), str(ROOT / path), "exec"), m.__dict__)
    m.keep = lambda *a, **k: None                       # these are not results of the bench alone
    os.environ.pop("KEEP", None)
    try:
        code = m.main() or 0
    except SystemExit as e:
        code = e.code or 0
    if not seen.get("modules"):
        sys.exit(f"{path}: none of its circuits has a rule")
    rules, text = {}, "\n".join(f.read_text(errors="replace") for f in log if f.exists())
    for i, asked, broken in re.findall(r"RULE (\w+) (\d+) (\d+)\s*$", text, re.M):
        n = rules.setdefault(i, [0, 0])
        rules[i] = [n[0] + int(asked), n[1] + int(broken)]
    for line in dict.fromkeys(re.findall(r"RULE \w+ is broken at .*", text)):
        print(line)
    for i, (asked, broken) in sorted(rules.items()):
        print(f"{'BROKEN' if broken else 'ok    ' if asked else 'never '} {i:28s} asked {asked:,} times" + f", broken {broken:,} times" * bool(broken))
    files = [f.resolve().relative_to(ROOT).as_posix() for f in seen["files"] if f.resolve().is_relative_to(ROOT)]
    files += [BIND.relative_to(ROOT).as_posix(), path, f"{Path(path).parent.as_posix()}/{seen['test']}.py"]
    command = " ".join([f"{k}={os.environ[k]}" for k in ("SEED", "CASE") if k in os.environ] + ["python", "rules/run.py", path, *words])
    if rules:
        with open(ROOT / "results/hbf_rules_tests.json", "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.seek(0)
            rows = json.loads(f.read() or "{}")
            rows[command] = {"passed": int(code == 0), "failed": [] if code == 0 else [path], "sources": digest_of(files), "files": files, "rules": rules}
            f.truncate(0)
            f.write("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(rows[k])}" for k in sorted(rows)) + "\n}\n")
    return code or not rules or any(b for _, b in rules.values()) or not any(a for a, _ in rules.values())


def main():
    from check import Rules
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    if BIND.read_text() != bind(Rules()):
        sys.exit("rules/gen/hbf_rules_bind.sv is not what the rules of today give: python rules/gen.py")
    if sys.argv[1] == "lint":
        folder = Path(os.environ.get("BUILD_ROOT", ROOT / "build/rules"))
        folder.mkdir(parents=True, exist_ok=True)
        sys.exit(bool(lint(folder, sys.argv[2:])))
    os.environ.setdefault("BUILD_ROOT", str(ROOT / "build/rules"))
    sys.exit(bool(bench(sys.argv[1], sys.argv[2:])))


if __name__ == "__main__":
    main()

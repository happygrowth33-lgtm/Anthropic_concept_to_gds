#!/usr/bin/env python3
"""Formal proofs of the base die, the die-to-die adapter and the weight path.

    python run.py                      what there is
    python run.py fifo                 one proof: all its sizes and engines
    python run.py fifo --only LG=2     only the sizes whose name contains the text
    python run.py all                  everything, one after the other
    python run.py route --old REV      the same proof on the files of an old commit: it has to fail there
    python run.py route --old REV --show   table of the signals of the last counterexample, one column per cycle
    python run.py all --stale          only what has changed since its last result
    python run.py all --table          the results, and which of them are out of date
    python run.py all --mutants        plants the faults listed in proofs.py, one after the other: each has to be found

Every run copies the files it proves into work/, so that an edit during a run changes nothing, and writes
their hashes with the result into formal.json: `results` has every run, `properties` says in plain words what they show
together, for which sizes (CLAIMS in proofs.py). One solver at a time, one thread, `nice`, a limit of memory and time.
"""
import argparse, fcntl, hashlib, json, os, re, resource, shutil, signal, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from proofs import CLAIMS, OPEN, PROOFS                 # noqa: E402

MEM = 2 << 30                                           # bytes of address space of a solver
LIMIT = 600                                             # seconds of one engine


# ---------------------------------------------------------------------------------------------- tools
def tool(var, *places):
    if os.environ.get(var):
        return os.environ[var]
    for p in places:
        q = HERE / "tools" / p
        if q.exists():
            return str(q)
    return shutil.which(Path(places[-1]).name) or sys.exit(f"{var}: no {places[-1]}; see README.md")


def tools():
    t = {
        "yosys": tool("YOSYS", "yosys/bin/yosys", "yosys"),
        "abc": tool("YOSYS_ABC", "yosys/bin/yosys-abc", "yosys-abc"),
        "smtbmc": tool("SMTBMC", "smtbmc/smtbmc.py", "yosys-smtbmc"),
        "yices": tool("YICES", "venv/bin/yices-smt2", "yices-smt2"),
        "z3": tool("Z3", "venv/bin/z3", "z3"),
    }
    return t


def limits(mem):
    def f():
        os.setsid()
        os.nice(4)
        resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    return f


def call(cmd, cwd, log, limit=LIMIT, mem=MEM, env=None, lock=".lock"):
    """run a command with limits, never two solvers at a time -> (exit code or None after a time-out, wall and cpu seconds, peak MB)"""
    first = HERE / "work" / ".first"                    # while this file is there, only runs with FORMAL_FIRST=1 may begin
    with open(HERE / "work" / lock, "w") as one, open(log, "w") as f:
        while True:
            fcntl.flock(one, fcntl.LOCK_EX)
            if os.environ.get("FORMAL_FIRST") or not first.exists():
                break
            fcntl.flock(one, fcntl.LOCK_UN)
            time.sleep(3)
        t0 = time.time()
        r0 = resource.getrusage(resource.RUSAGE_CHILDREN)
        p = subprocess.Popen(cmd, cwd=cwd, stdout=f, stderr=subprocess.STDOUT, preexec_fn=limits(mem), env=env, close_fds=True)
        try:
            rc = p.wait(timeout=limit)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            rc = None
        except BaseException:                           # stopped from outside: the solver must not stay behind
            os.killpg(p.pid, signal.SIGKILL)
            raise
        r1 = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = r1.ru_utime + r1.ru_stime - r0.ru_utime - r0.ru_stime
    return rc, round(time.time() - t0, 1), round(cpu, 1), r1.ru_maxrss // 1024


# ---------------------------------------------------------------------------------------------- sources
def fetch(path, roots, rev, git):
    if rev:
        r = subprocess.run(["git", "show", f"{rev}:{path}"], cwd=git, capture_output=True)
        if r.returncode:
            sys.exit(f"{path} is not in {rev}")
        return r.stdout
    for d in roots:
        if (d / path).exists():
            return (d / path).read_bytes()
    sys.exit(f"{path}: not below {', '.join(map(str, roots))}")


def rtl(p):
    """the RTL files of a proof, and those of which it takes only some lines"""
    return p["files"] + sorted({f for f, _, _ in p.get("take", [])})


def stamp(p, size, a):
    """hashes of everything that a result depends on: RTL, checkers, and how the proof is set up"""
    sha = lambda b: hashlib.sha256(b).hexdigest()[:16]
    h = {f: sha(fetch(f, a.roots, a.old, a.git)) for f in rtl(p)}
    h.update({f"props/{f}": sha((HERE / "props" / f).read_bytes()) for f in p["props"] + size.get("props", [])})
    h["setup"] = sha(json.dumps([{k: v for k, v in x.items() if k not in ("sizes", "old_sizes", "mutants", "text", "signals", "note")} for x in (p, size)], sort_keys=True).encode())
    return h


def md5s(p, a):
    """the same RTL files by their md5, 8 digits, as the notes of the blocks name them"""
    return {f: hashlib.md5(fetch(f, a.roots, a.old, a.git)).hexdigest()[:8] for f in rtl(p)}


def snapshot(p, size, work, a):
    """copy of the files of a proof. In the copy constants of a package can be made smaller (`small`) and a line can be exchanged (`edit`)."""
    src = work / "src"
    shutil.rmtree(work, ignore_errors=True)
    src.mkdir(parents=True)
    (src / "props").mkdir()
    names = []
    for f in rtl(p):
        raw = fetch(f, a.roots, a.old, a.git)
        for const, val in {**p.get("small", {}), **size.get("small", {})}.items():
            raw, n = re.subn(rf"(localparam\s+int\s+{const}\s*=\s*)[^;]+;".encode(), rf"\g<1>{val};".encode(), raw)
        for where, old, new in p.get("edit", []) + size.get("edit", []):
            if where == f:
                if raw.count(old.encode()) != 1:
                    sys.exit(f"{p['name']}: {f} does not have this text once: {old}")
                raw = raw.replace(old.encode(), new.encode())
        for _, to, what in (x for x in p.get("take", []) if x[0] == f):      # a piece of its text, for an `include in the model
            m = re.findall(what, raw.decode(), re.S)
            if len(m) != 1:
                sys.exit(f"{p['name']}: {f} does not have this text once: {what}")
            (src / "props" / to).write_text(m[0] + "\n")
        if f not in p["files"]:
            continue
        (src / Path(f).name).write_bytes(raw)
        names.append(Path(f).name)
    for f in p["props"] + size.get("props", []):
        raw = (HERE / "props" / f).read_bytes()
        (src / "props" / f).parent.mkdir(parents=True, exist_ok=True)
        (src / "props" / f).write_bytes(raw)
        names.append(f"props/{f}")
    return names


# ---------------------------------------------------------------------------------------------- model
def labels(work, files, defs):
    """names of the assertions, assumptions and covers in the checkers, with `ifdef taken into account"""
    out = set()
    for f in files:
        on = [True]
        for line in (work / "src" / f).read_text().splitlines():
            m = re.match(r"\s*`(ifdef|ifndef|else|endif)\s*(\w*)", line)
            if m and m[1] in ("ifdef", "ifndef"):
                on.append((m[2] in defs or m[2] == "SYNTHESIS") == (m[1] == "ifdef"))
            elif m and m[1] == "else":
                on[-1] = not on[-1]
            elif m:
                on.pop()
            elif all(on):
                out |= set(re.findall(r"^[^/]*?\b([achr]_\w+):\s*(?:assert|assume|cover)\b", line))
    return out


def model(p, size, names, work, t, a):
    par = {**p.get("params", {}), **size.get("params", {})}
    defs = {**p.get("defs", {}), **size.get("defs", {})}
    if a.old:
        defs["OLD_RTL"] = 1
    g = " ".join(f"-G {k}={v}" for k, v in par.items())
    d = " ".join(f"-D {k}={v}" for k, v in defs.items())
    top = p["top"]
    cuts = p.get("cut", []) + size.get("cut", [])
    s = [
        "plugin -i slang",
        f"read_slang --top {top} --std latest --unroll-limit 200000 {g} {d} " + " ".join("src/" + n for n in names),
        f"hierarchy -check -top {top}",
        "proc",
        "flatten",
        "setundef -undriven -anyseq",                   # an open variable is free in every cycle
        "opt_clean",
        *[f"splitnets w:{c}" for c in p.get("split", [])],
        *[f"cutpoint w:{c}" for c in cuts],
        "async2sync",
        "chformal -early",
        "delete -output o:*",
        "opt_clean -purge",
        "opt -full",
        "splitcells",
        "opt_clean -purge",
        "wreduce", "opt_clean -purge",
        "memory -nordff -nomap",
        "opt_clean -purge",
        "formalff -setundef -clk2ff -ff2anyinit",
        "opt_clean -purge",
        "setundef -undriven -anyseq",
        "opt -fast",
        "opt_clean -purge",
        "write_rtlil model.il",
    ]
    (work / "model.ys").write_text("\n".join(s) + "\n")
    rc, wall, cpu, mb = call([t["yosys"], "-Q", "-s", "model.ys"], work, work / "model.log", limit=3 * LIMIT, lock=".lock_model")
    if rc != 0:
        tail = [x for x in (work / "model.log").read_text(errors="replace").splitlines() if "error" in x.lower()]
        sys.exit(f"{p['name']}: yosys failed ({rc}), see {work}/model.log\n" + "\n".join(tail[:12]))
    # every assertion, assumption and cover of the checkers has to be in the model: some constructs make them vanish without a word
    have = re.findall(r"cell \$(assert|assume|cover) \\?(\S+)", (work / "model.il").read_text())
    lost = sorted(labels(work, [n for n in names if n.startswith("props/")], defs) - {x.split(".")[-1] for _, x in have})
    if lost:
        print(f"{p['name']}: not in the model (a constant, the same as another one, or lost): {' '.join(lost)}", flush=True)
    return {"absent": lost, "asserts": sorted(x for k, x in have if k == "assert"), "wall": wall}


def variant(keep):
    """name of the model that has only these assertions, and the commands that take the others out"""
    if not keep:
        return "model", []
    return "model_" + re.sub(r"\W+", "_", "_".join(keep)), ["select -set keep " + " ".join(f"c:*{k}" for k in keep), "chformal -assert -remove t:$assert @keep %d",
                                       "chformal -cover -remove", "opt_clean -purge", "opt -full", "opt_clean -purge"]


def smt2(work, t, keep=()):
    name, only = variant(keep)
    if (work / f"{name}.smt2").exists():
        return name
    s = ["read_rtlil model.il", *only, "memory_map -formal", "formalff -clk2ff -ff2anyinit", "opt -fast", "opt_clean", "dffunmap", "stat",
         f"write_smt2 -wires {name}.smt2"]
    (work / f"{name}_smt2.ys").write_text("\n".join(s) + "\n")
    rc, *_ = call([t["yosys"], "-Q", "-s", f"{name}_smt2.ys"], work, work / f"{name}_smt2.log", lock=".lock_model")
    if rc != 0:
        sys.exit(f"smt2 failed, see {work}/{name}_smt2.log")
    return name


def aig(work, t, keep=()):
    name, only = variant(keep)
    if (work / f"{name}.aig").exists():
        return name
    s = ["read_rtlil model.il", *only, "chformal -cover -remove", "opt_clean -purge", "setattr -unset keep", "opt -full", "techmap", "opt -fast",
         "memory_map -formal", "formalff -clk2ff -ff2anyinit", "simplemap", "dffunmap", "aigmap", "opt_clean", "stat",
         "write_aiger -I -B -zinit -no-startoffset -map model.aim model.aig".replace("model.", f"{name}.")]
    (work / f"{name}_aig.ys").write_text("\n".join(s) + "\n")
    rc, *_ = call([t["yosys"], "-Q", "-s", f"{name}_aig.ys"], work, work / f"{name}_aig.log", lock=".lock_model")
    if rc != 0:
        sys.exit(f"aiger failed, see {work}/{name}_aig.log")
    return name


# ---------------------------------------------------------------------------------------------- engines
def smtbmc(work, t, mode, depth, tag, limit, solver="yices", extra=(), keep=(), skip=0, elsewhere=()):
    name = smt2(work, t, keep)
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join([str(Path(t["yices"]).parent), str(Path(t["z3"]).parent), env.get("PATH", "")])
    cmd = [t["smtbmc"], "-s", solver, "--unroll", "--noprogress", "-t", f"{skip}:{depth}" if skip else str(depth), "--dump-vcd", f"{tag}%.vcd" if mode == "cover" else f"{tag}.vcd"]
    if t["smtbmc"].endswith(".py"):
        cmd = [sys.executable] + cmd
    cmd += {"bmc": [], "ind": ["-i"], "cover": ["-c"]}[mode] + list(extra) + [f"{name}.smt2"]
    for f in work.glob(f"{tag}*.vcd"):
        f.unlink()
    rc, wall, cpu, mb = call(cmd, work, work / f"{tag}.log", limit=limit, env=env)
    log = (work / f"{tag}.log").read_text(errors="replace")
    r = {"engine": f"{mode} ({solver})", "depth": depth, "wall_s": wall, "cpu_s": cpu, "peak_mb": mb}
    if rc is None:
        done = re.findall(r"(?:Checking assertions|Checking cover reachability|Trying induction) in step (\d+)", log)
        r.update(result="time-out", reached=int(done[-1]) - 1 if done and mode != "ind" else None)
        if mode == "cover":
            r["covered"] = sorted(set(re.findall(r"Reached cover statement in step \d+ at [^:]*: (\S+)", log)))
        return r
    if mode == "cover":
        hit = re.findall(r"Reached cover statement in step (\d+) at [^:]*: (\S+)", log)
        miss = re.findall(r"Unreached cover statement at [^:]*: (\S+)", log)
        miss = [n.split(".")[-1] for n in miss if n.split(".")[-1] not in elsewhere]
        r.update(result="fail" if miss else "pass", covered={n.split(".")[-1]: int(s) for s, n in hit}, missed=miss)
        return r
    if "Status: PASSED" in log or "Status: passed" in log:
        r["result"] = "pass"
    elif "Assert failed" in log or "Status: FAILED" in log:
        bad = re.findall(r"Assert failed in [^:]*: ?(.*)", log)
        r["result"] = "fail"
        r["failed"] = sorted({re.sub(r" \(.*", "", b).split(".")[-1] for b in bad})
        s = re.findall(r"Checking assertions in step (\d+)", log)
        r["step"] = int(s[-1]) if s and mode == "bmc" else None
        r["trace"] = f"{tag}.vcd"
    else:
        r["result"] = "error"
        r["log"] = log.strip().splitlines()[-3:]
    return r


def goals(work, t, depth, tag, limit, solver="yices", keep=(), each=0, shares=1):
    """induction, one assertion after the other (goals.py), in so many runs"""
    name = smt2(work, t, keep)
    lib = [d for d in (Path(t["smtbmc"]).resolve().parent, Path(t["smtbmc"]).resolve().parents[1] / "share/yosys/python3") if (d / "smtio.py").exists()]
    env = dict(os.environ, SMTIO=str(lib[0]) if lib else "", PATH=os.pathsep.join([str(Path(t["yices"]).parent), str(Path(t["z3"]).parent), os.environ.get("PATH", "")]))
    done, log = [], ""
    for i in range(shares):
        out = work / (f"{tag}_{i}.log" if shares > 1 else f"{tag}.log")
        done.append(call([sys.executable, str(HERE / "goals.py"), f"{name}.smt2", str(depth), solver, str(each), f"{i}/{shares}"], work, out, limit=limit, env=env))
        log += out.read_text(errors="replace")
    rc = None if any(x[0] is None for x in done) else 0
    r = {"engine": f"ind ({solver})", "depth": depth, "wall_s": round(sum(x[1] for x in done), 1), "cpu_s": round(sum(x[2] for x in done), 1), "peak_mb": max(x[3] for x in done)}
    last = {n: a for n, a in re.findall(r"^goal (\S+) (holds|open|late) [\d.]+ s", log, re.M)}
    r["goals"] = sum(a == "holds" for a in last.values())
    r["failed"] = [n for n, a in last.items() if a != "holds"] or None
    r["result"] = "pass" if log.count("Status: PASSED") == shares and last else "time-out" if rc is None or "late" in last.values() else "fail" if r["failed"] else "error"
    if r["result"] == "error":
        r["log"] = log.strip().splitlines()[-3:]
    return {k: v for k, v in r.items() if v is not None}


def abc(work, t, mode, depth, tag, limit, keep=()):
    name = aig(work, t, keep)
    what = f"pdr -T {limit - 5}" if mode == "pdr" else f"bmc3 -g -F {depth} -T {limit - 5}"
    script = f"read_aiger {name}.aig; fold; strash; {'scorr -k 2; ' if mode == 'pdr' else ''}print_stats; {what}; write_cex -a {tag}.aiw"
    for f in work.glob(f"{tag}*"):
        f.unlink()
    rc, wall, cpu, mb = call([t["abc"], "-c", script], work, work / f"{tag}.log", limit=limit)
    log = (work / f"{tag}.log").read_text(errors="replace")
    r = {"engine": f"abc {mode}", "wall_s": wall, "cpu_s": cpu, "peak_mb": mb}
    if "Property proved" in log or "Networks are equivalent" in log or "The network has no latches" in log and "UNSAT" in log:
        r["result"] = "pass"
        m = re.search(r"Invariant F\[(\d+)\] : (\d+) clauses", log)
        if m:
            r["invariant"] = {"frame": int(m[1]), "clauses": int(m[2])}
    elif "was asserted in frame" in log:
        r["result"] = "fail"
        r["step"] = int(re.search(r"was asserted in frame (\d+)", log)[1])
        r["trace"] = f"{tag}.aiw"
    elif mode == "abmc" and re.search(r"No output (?:failed|asserted) in (\d+) frames", log):
        n = int(re.search(r"No output (?:failed|asserted) in (\d+) frames", log)[1])
        r.update(result="pass" if n >= depth else "time-out", reached=n)
    elif mode == "abmc" and rc is not None:
        m = re.findall(r"^ *(\d+) [+-]", log, re.M)
        r.update(result="time-out", reached=int(m[-1]) if m else None)
    else:
        r["result"] = "time-out" if rc is None or "timeout" in log.lower() or "resource limit" in log.lower() else "error"
        r["log"] = log.strip().splitlines()[-2:]
    if mode == "abmc":
        r["depth"] = depth
    return r


def reach(work, t, depth, tag, limit, elsewhere=()):
    """covers with abc: each one is a question of its own, so it gets much deeper than smtbmc. It has to refute the assertion "never" """
    (work / "never.v").write_text("module \\$cover (input A, EN);\n  \\$assert _TECHMAP_REPLACE_ (.A(!A), .EN(EN));\nendmodule\n")
    s = ["read_rtlil model.il", "chformal -assert -remove", "techmap -map never.v t:$cover", "opt_clean -purge", "setattr -unset keep", "opt -full", "techmap", "opt -fast",
         "memory_map -formal", "formalff -clk2ff -ff2anyinit", "simplemap", "dffunmap", "aigmap", "opt_clean", "tee -o cover.txt select -list t:$assert",
         "write_aiger -I -B -zinit -no-startoffset cover.aig"]
    (work / "cover.ys").write_text("\n".join(s) + "\n")
    rc, *_ = call([t["yosys"], "-Q", "-s", "cover.ys"], work, work / "cover_aig.log", limit=3 * LIMIT, lock=".lock_model")
    if rc != 0:
        sys.exit(f"aiger failed, see {work}/cover_aig.log")
    names = [x.split("/")[-1].split(".")[-1] for x in (work / "cover.txt").read_text().split()]
    r = {"engine": "abc acover", "depth": depth, "wall_s": 0, "cpu_s": 0, "peak_mb": 0, "covered": {}}
    for i, n in enumerate(names):
        rc, wall, cpu, mb = call([t["abc"], "-c", f"read_aiger cover.aig; fold; strash; cone -O {i}; strash; bmc3 -g -F {depth} -T {limit // len(names)}"], work,
                                 work / f"{tag}_{n}.log", limit=limit // len(names) + 60)
        m = re.search(r"was asserted in frame (\d+)", (work / f"{tag}_{n}.log").read_text(errors="replace"))
        if m:
            r["covered"][n] = int(m[1])
        r.update(wall_s=round(r["wall_s"] + wall, 1), cpu_s=round(r["cpu_s"] + cpu, 1), peak_mb=max(r["peak_mb"], mb))
    r["missed"] = [n for n in names if n not in r["covered"] and n not in elsewhere]
    return {**r, "result": "fail" if r["missed"] else "pass"}


def explain(work, t, tag, keep=()):
    """counterexample of abc -> VCD and the names of the failed assertions"""
    name = smt2(work, t, keep)
    aim = (work / f"{name}.aim").read_text().splitlines()       # smtbmc does not know all kinds of lines
    (work / f"{tag}.aim").write_text("".join(x + "\n" for x in aim if x.split()[0] in ("input", "init", "latch", "invlatch")))
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join([str(Path(t["yices"]).parent), env.get("PATH", "")])
    cmd = [t["smtbmc"], "-s", "yices", "--unroll", "--noprogress", "--dump-vcd", f"{tag}.vcd", "--aig", f"{tag}.aim:{tag}.aiw", "--aig-noheader",
           f"{name}.smt2"]
    if t["smtbmc"].endswith(".py"):
        cmd = [sys.executable] + cmd
    call(cmd, work, work / f"{tag}_explain.log", env=env)
    log = (work / f"{tag}_explain.log").read_text(errors="replace")
    return sorted({re.sub(r" \(.*", "", b).split(".")[-1] for b in re.findall(r"Assert failed in [^:]*: ?(.*)", log)})


# ---------------------------------------------------------------------------------------------- waves as a table
def table(vcd, names, count=None):
    ids, scope, val, rows, t = {}, [], {}, [], 0
    want = {}
    with open(vcd) as f:
        for line in f:
            w = line.split()
            if not w:
                continue
            if w[0] == "$scope":
                scope.append(w[2].replace("<", "[").replace(">", "]"))
            elif w[0] == "$upscope":
                scope.pop()
            elif w[0] == "$var":
                full = ".".join(scope[1:] + [w[4].replace("<", "[").replace(">", "]")])
                for n in names:
                    if full == n or full.endswith("." + n):
                        want.setdefault(n, (w[3], None))
                    m = re.fullmatch(r"(.*)\[(\d+)\]", n)            # one bit of a vector
                    if m and (full == m[1] or full.endswith("." + m[1])):
                        want.setdefault(n, (w[3], int(m[2])))
            elif w[0][0] == "#":
                rows.append((t, dict(val)))
                t = int(w[0][1:])
            elif w[0][0] in "01xz":
                val[w[0][1:]] = w[0][0]
            elif w[0][0] == "b":
                val[w[1]] = w[0][1:]
    rows.append((t, dict(val)))
    steps = {}
    for t, v in rows:
        steps[t // 10] = v
    use = [n for n in names if n in want]
    out = [["cycle"]] + [[n if use.count(n) == 1 and sum(m.split(".")[-1] == n.split(".")[-1] for m in use) > 1 else n.split(".")[-1]] for n in use]
    for s in sorted(steps)[-count - 1 if count else 0:-1]:              # the last one only repeats the one before
        out[0].append(str(s))
        for r, n in zip(out[1:], use):
            b, bit = steps[s].get(want[n][0], "x"), want[n][1]
            b = b if bit is None else b.zfill(bit + 1)[-1 - bit]
            r.append(b if len(b) == 1 or set(b) - set("01") else format(int(b, 2), "x"))
    w0 = max(len(r[0]) for r in out)
    w = [max(len(r[i]) for r in out) for i in range(1, len(out[0]))]
    return "\n".join(r[0].ljust(w0) + " " + " ".join(c.rjust(w[i]) for i, c in enumerate(r[1:])) for r in out)


# ---------------------------------------------------------------------------------------------- one proof
def verdict(runs, note=None, whole=False):
    """what the runs of one size together have shown"""
    kind = mode_of
    proof = [r for r in runs if "cover" not in kind(r)]
    if any(r["result"] == "fail" for r in proof if kind(r) != "ind"):
        return "fails"
    base = [r for r in proof if kind(r) in ("bmc", "abmc")]
    depth = max([r["depth"] if r["result"] == "pass" else r.get("reached") or 0 for r in base], default=0)
    full = [r for r in proof if r["result"] == "pass" and (kind(r) == "pdr" or (kind(r) == "ind"            # an induction needs its first cycles
            and any(b["result"] == "pass" and b.get("only") in (None, r.get("only")) and b["depth"] >= r["depth"] for b in base)))]
    if any(not r.get("only") for r in full) or (whole and base and all(r["result"] == "pass" and not r.get("only") for r in base)):
        return "proven, full"
    names = lambda some: " ".join(sorted({n for r in some for n in r["only"]}))
    text = f"proven to depth {depth}" + (", " + note if note else "") if base else ""
    if any(not r.get("only") for r in base):            # all the assertions were in it
        return f"proven, full: {names(full)}; the others {text}" if full else text
    return f"proven, full: {names(full)}" if full else f"{text}: {names(base)}" if base else "-"


def mode_of(r):
    return r["engine"].split()[1 if r["engine"].startswith("abc") else 0]


def named(size):
    return size.get("name") or " ".join(f"{k}={v}" for k, v in {**size.get("params", {}), **size.get("small", {})}.items())


def sizes(p, a):
    """the sizes of a proof that are asked for -> size, its name, steps, key of the result, options. A planted fault is a size with one more `edit`"""
    todo = p.get("old_sizes" if a.old and "old_sizes" in p else "sizes", [{}])
    if a.mutants:
        base = {n: s for s in reversed(p["sizes"]) for n in (s.get("name"), named(s))}
        todo = [{**base[m["size"]], "name": m["name"], "edit": base[m["size"]].get("edit", []) + [m["edit"]], "steps": m["steps"], "expect": m["expect"]}
                for m in p.get("mutants", [])]
    for size in todo:
        label = named(size)
        if not a.only or a.only in label:
            steps = size.get("steps") or p.get("steps", [])
            if a.old:
                steps = size.get("steps") or [s for s in steps if s[0] in ("bmc", "abmc")] or steps
            b = argparse.Namespace(**{**vars(a), "old": size.get("rev", a.old) if a.old else None})
            yield size, label, steps, f"{p['name']} | {label} | {'planted fault' if a.mutants else b.old or a.label}", b


def current(entry, hashes, steps):
    """is this result one of the files as they are now, with all its runs"""
    if entry.get("files") != hashes:
        return False
    done = {r.get("tag") for r in entry["runs"]}
    full = any(mode_of(r) == "pdr" and r["result"] == "pass" and not r.get("only") for r in entry["runs"])
    return all((s[2] if len(s) > 2 else {}).get("tag", s[0]) in done or (full and s[0] in ("bmc", "abmc")) for s in steps)


def run(p, options, t):
    for size, label, steps, key, a in sizes(p, options):
        hashes, known = stamp(p, size, a), load().get(key, {})
        if a.stale and current(known, hashes, steps):
            if "md5" not in known and not a.dry:
                store(key, dict(known, md5=md5s(p, a)))
            continue
        work = HERE / "work" / (p["name"] + ("_mut" if a.mutants else "_old" if a.old else "_other" if a.label != "newest" else "") + (("_" + re.sub(r"\W+", "_", label)) if label else ""))
        while True:                                     # somebody may save a file just now: the copy has to be what the hashes say
            hashes, md5, names = stamp(p, size, a), md5s(p, a), snapshot(p, size, work, a)
            if stamp(p, size, a) == hashes:
                break
        m = model(p, size, names, work, t, a)
        entry = {"proof": p["name"], "size": label, "source": "planted fault" if a.mutants else a.old or a.label, "files": hashes, "md5": md5, "model_s": m["wall"], "absent": m["absent"], "assertions": m["asserts"],
                 "runs": [r for r in known.get("runs", []) if a.engine and known["files"] == hashes and mode_of(r) not in a.engine],
                 "time": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}
        for s in steps:
            mode, depth = s[0], s[1] if len(s) > 1 else None
            if a.engine and mode not in a.engine:
                continue
            if mode in ("bmc", "abmc") and any(mode_of(r) == "pdr" and r["result"] == "pass" and not r.get("only") for r in entry["runs"]):
                continue                                # proven for all depths already
            opt = s[2] if len(s) > 2 else {}
            tag = opt.get("tag", mode)
            lim = min(a.limit or 10 ** 6, opt.get("limit", LIMIT))
            if mode == "acover":
                r = reach(work, t, depth, tag, lim, opt.get("elsewhere", ()))
            elif mode in ("pdr", "abmc"):
                r = abc(work, t, mode, depth, tag, lim, opt.get("keep", ()))
                if r["result"] == "fail":
                    r["failed"] = explain(work, t, tag, opt.get("keep", ()))
            elif mode == "ind" and opt.get("split"):
                r = goals(work, t, depth, tag, lim, opt.get("solver", "yices"), opt.get("keep", ()), opt.get("each", 0), opt.get("shares", 1))
            else:
                r = smtbmc(work, t, mode, depth, tag, lim, opt.get("solver", "yices"), opt.get("extra", ()), opt.get("keep", ()), opt.get("skip", 0),
                           opt.get("elsewhere", ()))
            r["tag"] = tag
            if opt.get("keep"):
                r["only"] = list(opt["keep"])
            if opt.get("skip"):
                r["from"] = opt["skip"]
            entry["runs"].append(r)
            print(f"{p['name']:<11}{label:<36}{'old' if a.old else 'new'}  {r['engine']:<14}{'' if depth is None else depth:>4}  {r['result']:<9}"
                  f"{r['wall_s']:>7} s {r['cpu_s']:>7} s cpu {r['peak_mb']:>5} MB  "
                  + " ".join(f"{k}={r[k]}" for k in ("goals", "reached", "step", "failed", "covered", "missed", "invariant", "log") if r.get(k) is not None),
                  flush=True)
        entry["verdict"] = verdict(entry["runs"], size.get("note"), size.get("whole"))
        if a.mutants:
            seen = {n for r in entry["runs"] for n in r.get("failed") or []}
            entry["verdict"] = "found" if seen & set(size["expect"]) else "NOT FOUND"
        print(f"{p['name']:<11}{label:<36}{'old' if a.old else 'new'}  => {entry['verdict']}", flush=True)
        if not a.dry:
            store(key, entry)


def shows(e, names, whole):
    """how far the runs of a result prove these assertions: "full", a number of cycles, "fails", or 0 = not at all"""
    if not all(any(re.search(rf"(^|\.){n[:-1] if n[-1] == '*' else n + '$'}", x) for x in e.get("assertions", [])) for n in names):
        return 0, 0                                     # one of them is not in the model
    runs = [r for r in e["runs"] if "cover" not in mode_of(r) and all(any(n == k or k.endswith("*") and n.startswith(k[:-1]) for k in r.get("only") or [n]) for n in names)]
    v = verdict([{k: x for k, x in r.items() if k != "only"} for r in runs], whole=whole)
    m = re.search(r"to depth (\d+)", v)
    return "full" if v == "proven, full" else "fails" if v == "fails" else int(m[1]) if m else 0, sum(r["wall_s"] for r in runs)


def claims(d):
    """what the results say about every property"""
    out = []
    for c in CLAIMS:
        p = next(p for p in PROOFS if p["name"] == c["proof"])
        far, sec, md5 = {}, 0, {}
        for z in (z for z in p["sizes"] if named(z) in c.get("runs", [named(z)])):
            e = d.get(f"{p['name']} | {named(z)} | newest")
            far[named(z)], t = shows(e, c["asserts"], z.get("whole")) if e else (0, 0)
            sec += t
            for f, h in (e or {}).get("md5", {}).items():
                md5.setdefault(Path(f).name, set()).add(h)
        less = {k: v for k, v in far.items() if v != "full"}
        depth = {v for v in less.values()}
        said = "for all times" if not less else f"to cycle {depth.pop()}" if len(depth) == 1 and len(less) == len(far) and 0 not in less.values() and "fails" not in less.values() \
            else "; ".join(f"{k}: {'not shown' if v == 0 else v if v == 'fails' else f'to cycle {v}'}" for k, v in less.items()) + ("" if len(less) == len(far) else "; the other sizes for all times")
        x = {"module": c["module"], "property": c["text"], "assertions": c["asserts"], "result": said, "sizes proven": c["proven"], "sizes used": c["used"],
             "proof": c["proof"], "wall_s": round(sec), "md5": {f: " or ".join(sorted(h)) for f, h in md5.items()}}
        if "finding" in c:
            x["finding"] = c["finding"]
        for e in d.values():
            bad = [(r.get("step"), n) for r in e["runs"] for n in r.get("failed") or [] if r["result"] == "fail"]
            if e["proof"] == p["name"] and e["source"] not in ("newest", "planted fault") and e["size"] == c.get("old"):
                x["old file"] = f"{e['source']}: " + ("fails, " + ", ".join(f"{n} at cycle {k}" for k, n in bad) if bad else e["verdict"])
            if e["proof"] == p["name"] and e["source"] == "planted fault" and any(n in c["asserts"] for _, n in bad):
                x.setdefault("planted faults found", []).append(e["size"])
        out.append(x)
    return out


def load():
    f = HERE / "formal.json"
    d = json.loads(f.read_text()) if f.exists() else {}
    return {**d.get("results", {}), **{k: v for k, v in d.items() if " | " in k}}


def store(key, entry):
    with open(HERE / "work" / ".lock_result", "w") as one:
        fcntl.flock(one, fcntl.LOCK_EX)
        d = load()
        if key:
            d[key] = entry
        d = dict(sorted(d.items()))
        tmp = HERE / "formal.tmp"
        tmp.write_text(json.dumps({"properties": claims(d), "open": OPEN, "results": d}, indent=1) + "\n")
        tmp.replace(HERE / "formal.json")


def results(todo, a):
    """formal.json as a table: first the properties, then the runs; what is out of date is marked"""
    d = load()
    print("| Module | Property | Finding | Result | Sizes proven | Sizes in the design | Old file | Time |\n|---|---|---|---|---|---|---|---|")
    for x in (x for x in claims(d) if x["proof"] in [p["name"] for p in todo]):
        print("| " + " | ".join([x["module"], x["property"], x.get("finding", ""), x["result"], x["sizes proven"], x["sizes used"], x.get("old file", ""), f"{x['wall_s']} s"]) + " |")
    print()
    for p in todo:
        print(f"{p['name']}: {p['text']}")
        for e in (e for _, e in sorted(d.items()) if e["proof"] == p["name"]):
            a.mutants, a.only = e["source"] == "planted fault", None
            a.old = None if e["source"] == "newest" or a.mutants else a.rev
            now = [current(e, stamp(p, size, b), steps) for size, label, steps, k, b in sizes(p, a) if label == e["size"] and k.endswith(e["source"])]
            mark = "" if all(now) and (now or e["source"] != "newest") else "   (out of date)"
            bad = sorted({n for r in e["runs"] for n in r.get("failed") or []})
            seen = {k: v for r in e["runs"] for k, v in (r["covered"].items() if isinstance(r.get("covered"), dict) else ())}
            step = [str(r["step"]) for r in e["runs"] if r["result"] == "fail" and r.get("step") is not None]
            print(f"  {e['size']:<36}{e['source']:<16}{e['verdict']}" + (f" at cycle {'/'.join(step)}: {' '.join(bad)}" if e["verdict"] in ("fails", "found") else "")
                  + (f"; reached: {' '.join(f'{k}@{v}' for k, v in seen.items())}" if seen else "") + f"; {sum(r['wall_s'] for r in e['runs']):.0f} s{mark}")


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("proof", nargs="*")
    ap.add_argument("--only", help="sizes whose name contains this")
    ap.add_argument("--engine", action="append", help="bmc, ind, cover, pdr, abmc or acover; may be repeated")
    ap.add_argument("--rtl", action="append", help="folder that contains rtl/ (default: the one above this); a second one for files that are not there")
    ap.add_argument("--git", help="repository for --old (default: the first --rtl)")
    ap.add_argument("--old", metavar="REV", help="take the files of this commit")
    ap.add_argument("--mutants", action="store_true", help="plant the faults listed in proofs.py, one after the other: each has to be found")
    ap.add_argument("--stale", action="store_true", help="only what has changed since its last result: RTL, checker or set-up")
    ap.add_argument("--label", default="newest", help="name for the files of --rtl in formal.json, if they are not the newest ones")
    ap.add_argument("--limit", type=int, help=f"seconds of one engine at most (default: {LIMIT}, or what proofs.py says)")
    ap.add_argument("--table", action="store_true", help="the properties and the results in formal.json, and which of them are out of date (with --old REV those of REV, too)")
    ap.add_argument("--show", action="store_true", help="counterexamples as tables")
    ap.add_argument("--signals", help="with --show: these instead of the usual ones, separated by commas")
    ap.add_argument("--last", type=int, help="with --show: only the last cycles")
    ap.add_argument("--dry", action="store_true", help="do not write formal.json")
    a = ap.parse_args()
    env = os.environ.get("FORMAL_RTL")
    a.roots = [Path(x) for x in (a.rtl or (env.split(os.pathsep) if env else [HERE.parent]))]
    a.git = a.git or os.environ.get("FORMAL_GIT") or a.roots[0]
    by = {p["name"]: p for p in PROOFS}
    if not a.proof:
        for p in PROOFS:
            print(f"{p['name']:<18}{p['text']}")
        return
    todo = PROOFS if a.proof == ["all"] else [by[n] if n in by else sys.exit(f"no proof {n}") for n in a.proof]
    if a.old:
        todo = [{**p, **p.get("old", {})} for p in todo]     # a block that was cut in two since: its file of that time
    if a.show:
        for p in todo:
            for w in sorted((HERE / "work").glob(p["name"] + ("_old" if a.old else "") + "*")):
                for v in sorted(w.glob("*.vcd")):
                    if a.only and re.sub(r"\W+", "_", a.only) not in w.name:
                        continue
                    print(w.name, v.name)
                    print(table(v, a.signals.split(",") if a.signals else p["signals"], a.last))
        return
    if a.table:
        a.rev = a.old
        return results(todo, a)
    t = tools()
    for p in todo:
        run(p, a, t)


if __name__ == "__main__":
    main()

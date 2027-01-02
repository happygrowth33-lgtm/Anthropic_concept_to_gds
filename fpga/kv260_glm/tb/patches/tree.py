"""A private copy of the repository's circuits and benches, for the tests in this folder.

Where the builds go: KIT_WORK=<folder>, otherwise a folder of the system for temporary files. Every test removes its builds.
JOBS=<n>: compiler processes, 2 if not set."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE.parents[1] / "tools"))
import prep  # noqa: E402

BENCH = HERE / "bench"                                      # patches of the benches: what the board's parameters need from them


def workdir(name):
    base = os.environ.get("KIT_WORK")
    if base:
        Path(base).mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=f"{name}_", dir=base))


def tree(out, patched, bench):
    """rtl/ and tb/ as they are, or the circuits (patched) and the benches (bench) with our patches. The rest of the repository is linked."""
    out.mkdir(parents=True)
    (out / "results").mkdir()
    for d in ("rtl", "tb"):
        shutil.copytree(ROOT / d, out / d, ignore=shutil.ignore_patterns("__pycache__"))
    for d in ROOT.iterdir():
        if d.is_dir() and d.name not in ("rtl", "tb", "results", "build", "fpga") and d.name[0] != ".":
            (out / d.name).symlink_to(d)
    if patched:
        for p in prep.patched_paths(prep.PATCHES):
            if (out / p).resolve().is_relative_to(ROOT):    # a linked folder: a copy of it first
                top = out / Path(p).parts[0]
                top.unlink()
                shutil.copytree(ROOT / top.name, top)
            (out / p).write_bytes(prep.source(p))
    if bench:
        for p in prep.patched_paths(BENCH):
            (out / p).write_bytes(prep.source(p, BENCH))
    return out


def run(at, args, log, **env):
    """One of the repository's own run scripts, started in the copy. Returns its exit code."""
    env = {**os.environ, "JOBS": os.environ.get("JOBS", "2"), "CCACHE_DISABLE": "1", **{k: str(v) for k, v in env.items()}}
    with open(log, "w") as f:
        return subprocess.run(["nice", "-n", "10", sys.executable, *map(str, args)], cwd=at, env=env, stdout=f, stderr=subprocess.STDOUT).returncode


def tests(xml):
    """{test: (passed or failed, simulated ns)}"""
    out = {}
    for t in ElementTree.parse(xml).iter("testcase") if xml.exists() else []:
        if t.find("skipped") is None:
            ns = sum(float(p.get("value")) for p in t.iter("property") if p.get("name") == "sim_time_duration")
            out[t.get("name")] = ("failed" if t.find("failure") is not None or t.find("error") is not None else "passed", ns)
    return out


def finish(bad, work, *notes):
    """Last lines of every test, and its exit code. The folder stays when something is wrong."""
    for n in notes:
        print(n)
    for b in bad:
        print("WRONG", b)
    if bad:
        print("kept:", work)
    else:
        shutil.rmtree(work)
    print("FAIL" if bad else "PASS")
    sys.exit(1 if bad else 0)

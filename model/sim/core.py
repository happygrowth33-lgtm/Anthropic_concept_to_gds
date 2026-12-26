"""Builds the simulator on first use and calls it: settings go in as text, one JSON object comes back."""
import fcntl
import json
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SRC = [HERE / f for f in ("main.cpp", "channel.h", "chain.h", "step.h")]
EXE = ROOT / "build/model/package_sim"


def build():
    if os.environ.get("PACKAGE_SIM"):                                           # a finished program, for runs beside a change of the source
        return os.environ["PACKAGE_SIM"]
    EXE.parent.mkdir(parents=True, exist_ok=True)
    with open(EXE.with_suffix(".lock"), "w") as lock:                           # several runs may start at the same time
        fcntl.flock(lock, fcntl.LOCK_EX)
        have = [f for f in SRC if f.exists()]
        if not EXE.exists() or EXE.stat().st_mtime < max(f.stat().st_mtime for f in have):
            new = EXE.with_suffix(".new")
            subprocess.run([os.environ.get("CXX", "g++"), "-O3", "-march=native", "-std=c++17", "-o", str(new), str(HERE / "main.cpp")], check=True)
            new.rename(EXE)
    return str(EXE)


def text(values):
    return "".join(f"{k} {' '.join(str(x) for x in v) if isinstance(v, (list, tuple)) else v}\n" for k, v in values.items())


def sim(mode, lines="", timeout=3600, **values):
    r = subprocess.run([build()], input=f"mode_{mode} 1\n" + text(values) + lines, capture_output=True, text=True, timeout=timeout)
    if values.get("tell"):
        print(r.stderr)
    if r.returncode or not r.stdout:
        raise RuntimeError(f"simulator stops with {r.returncode}: {r.stderr[-2000:]}")
    return json.loads(r.stdout)

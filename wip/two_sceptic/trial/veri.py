"""veri.py: does the size of the dead flash model in tb_engine (tb_two.sv, .MEM_LG(14) today, .MEM_LG(8) in the stored simulators) change anything else?
Turns both versions of the `small` bench into C++ with the same command and compares the texts. Nothing is compiled. Verilator reads the files at the engineer's
path (only reads them; each is compared with main first), because the texts name the files in their messages: so the compiler cache may know them already."""
import hashlib, json, os, shutil, sys
from pathlib import Path
W = Path(__file__).resolve().parent.parent
S = W.parents[3]
MINE, THEIRS, MAIN = W / "two", S / "dbg/chip/two", S / "push_new"
os.environ.setdefault("JOBS", "1")
sys.path.insert(1, str(MINE / "tb/two_die"))
import run
assert run.ROOT == MINE, run.ROOT
real, later = run.get_runner, []
class Stop(Exception): pass
def get_runner(name):
    r = real(name)
    commands = r._build_command
    def first_step():
        c = commands()
        later.append([x for x in c if x[0] == "make"])
        return [x for x in c if x[0] != "make"]
    r._build_command = first_step
    return r
run.get_runner = get_runner
digest, files, includes = run.die.digest, run.files, run.includes
there = lambda f: THEIRS / Path(f).resolve().relative_to(MINE)
today = (MINE / "tb/two_die/tb_two.sv").read_text()
assert today.count(".MEM_LG(14)") == 1
old = W / "veri/tb_two_as_stored/tb_two.sv"
old.parent.mkdir(parents=True, exist_ok=True); old.write_text(today.replace(".MEM_LG(14)", ".MEM_LG(8)"))
def mapped(kind, build):
    src = files(kind, build)
    for f in src:
        rel = Path(f).resolve().relative_to(MINE)
        assert (THEIRS / rel).read_bytes() == (MAIN / rel).read_bytes() == (MINE / rel).read_bytes(), rel
    print(f"{len(src)} files, each the same in main, in the engineer's copy and in mine; check sum {digest(src)}")
    return [old if which == "stored" and Path(f).name == "tb_two.sv" else there(f) for f in src]
run.files, run.includes = mapped, lambda: [there(i) for i in includes()]
def stop(files): raise Stop
run.die.digest = stop
for which in ("today", "stored"):
    out = W / "veri" / which
    shutil.rmtree(out, ignore_errors=True); out.mkdir(parents=True)
    try: run.make("small", run.KINDS["small"][1], out)
    except Stop: pass
    print(which, len(list(out.glob("*.cpp"))), "files,", sum(f.stat().st_size for f in out.glob("*.cpp")) // 1024, "KiB of C++", flush=True)
(W / "veri/made_from").write_text(digest(run.sources("small")))

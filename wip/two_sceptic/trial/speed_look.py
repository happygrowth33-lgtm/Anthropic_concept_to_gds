"""speed_look.py <build folder> [pipe]: test_speed_look.py with a simulator of the kind `speed`. pipe: for the simulator of 15:06, see two_work/trial/speed_pipe.py"""
import os, sys, threading, time
from pathlib import Path
W = Path(__file__).resolve().parent.parent
sys.path.insert(1, str(W / "two/tb/two_die"))
import run
for p in ("tb", "tb/vec", "tb/engine", "tb/two_die"):
    sys.path.insert(1, str(run.ROOT / p))
sys.path.insert(1, str(W / "trial"))
plain = run.full_flash

def full_flash(work, params, seed):
    plus = plain(work, params, seed)
    if "pipe" not in sys.argv:
        return plus
    text, pipe = (work / "mem.hex").read_bytes(), work / "mem.pipe"
    os.mkfifo(pipe)
    def feed():
        for who in "ddnn":
            with open(pipe, "wb") as h:
                h.write(text if who == "n" else b"".join(text.splitlines(True)[:256]))
            print("pipe: words for", who, flush=True); time.sleep(0.3)
    threading.Thread(target=feed, daemon=True).start()
    return [f"+mem={pipe}", *[p for p in plus if not p.startswith("+mem=")]]

params = run.KINDS["speed"][1]
# the name of the module decides in simulate() whether the core dies are full: hand over a module of that name
import importlib, types
mod = W / "trial/as_speed"
mod.mkdir(exist_ok=True)
(mod / "test_two_speed.py").write_text((W / "trial/test_speed_look.py").read_text())
sys.path.insert(1, str(mod))
run.full_flash = full_flash
ok, said = run.simulate(Path(sys.argv[1]).resolve(), "test_two_speed", params, "speed", int(os.environ.get("SEED_", 1)))
print("speed with a look at the counters, failed:", "none" if ok else "speed"); sys.exit(not ok)

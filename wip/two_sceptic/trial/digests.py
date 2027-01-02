"""Check sums of the circuits and benches as run.py forms them: of the final files, and with the old size of the array of the dead flash model."""
import sys, tempfile, shutil, os
from pathlib import Path
W = Path("$S/dbg/chip/two_work/sceptic")
sys.path.insert(1, str(W / "two/tb/two_die"))
import run
stored = {"small": "8ad6a472", "faults": "f51fe3bc", "speed": "edd3a5b2"}
top = run.HERE / "tb_two.sv"
with tempfile.TemporaryDirectory(dir=W) as t:
    old = Path(t) / "tb_two.sv"
    text = top.read_text()
    assert text.count(".BUF_LG(BUF_LG), .MEM_LG(14),") == 1
    old.write_text(text.replace(".BUF_LG(BUF_LG), .MEM_LG(14),", ".BUF_LG(BUF_LG), .MEM_LG(8),"))
    for kind in ("small", "speed"):
        src = run.sources(kind)
        print(kind, "files", len(src), "final", run.die.digest(src), "with the old size", run.die.digest([old if Path(f) == top else f for f in src]), "stored", stored[kind])
    # the build with the faults: planted copies, the switched repair in them
    for patch in ("switched.patch", None):
        with tempfile.TemporaryDirectory(dir=W) as b:
            if patch: os.environ["PATCH"] = str(W.parent / "prop" / patch)
            else: os.environ.pop("PATCH", None)
            src = run.files("faults", Path(b))
            print("faults", patch, "final", run.die.digest(src), "with the old size", run.die.digest([old if Path(f) == top else f for f in src]), "stored", stored["faults"])
for m in ("test_two", "test_two_faults", "test_two_speed"):
    print("tests", m, run.die.digest([run.HERE / f"{n}.py" for n in [m, *run.HELPERS[m]]]))

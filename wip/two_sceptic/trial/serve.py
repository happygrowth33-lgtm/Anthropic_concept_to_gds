"""serve.py <build folder> <jobs folder> [seed]: starts the simulator for test_serve.py. It stands still until <jobs>/go is there."""
import os, sys
from pathlib import Path
W = Path(__file__).resolve().parent.parent
sys.path.insert(1, str(W / "two/tb/two_die"))
import run
for p in ("tb", "tb/vec", "tb/engine", "tb/two_die"):
    sys.path.insert(1, str(run.ROOT / p))
sys.path.insert(1, str(W / "trial"))
os.environ["JOBS_DIR"] = str(Path(sys.argv[2]).resolve())
ok, said = run.simulate(Path(sys.argv[1]).resolve(), "test_serve", {}, "dies", int(sys.argv[3]) if len(sys.argv) > 3 else 1)
print("server, failed:", "none" if ok else "yes"); sys.exit(not ok)

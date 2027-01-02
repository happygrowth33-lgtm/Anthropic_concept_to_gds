"""ask.py <jobs folder> go                                     begin the cold start, wait until both stages are ready
ask.py <jobs folder> <A|B> <name> <file> <func> [fault] [json]   play one scene, wait for its end. To be started through dbg/slot, which so keeps a place for the server's child."""
import json, sys, time
from pathlib import Path
J = Path(sys.argv[1]).resolve()
if sys.argv[2] == "go":
    (J / "go").write_text("")
    while not ((J / "A/ready").exists() and ((J / "B/ready").exists() or (J / "B/failed").exists())): time.sleep(1)
    print("A", (J / "A/ready").read_text(), "B", (J / "B/ready").read_text() if (J / "B/ready").exists() else (J / "B/failed").read_text()); sys.exit(0)
stage, name, file, func = sys.argv[2:6]
fault = int(sys.argv[6]) if len(sys.argv) > 6 else 0
args = json.loads(sys.argv[7]) if len(sys.argv) > 7 else {}
d = J / stage; new = d / f"{name}.new"
assert not (d / f"{name}.done").exists(), "this name has been used"
new.write_text(json.dumps(dict(file=str(Path(file).resolve()), func=func, args=args, fault=fault))); new.rename(d / f"{name}.job")
while not (d / f"{name}.done").exists(): time.sleep(1)
r = json.loads((d / f"{name}.done").read_text()); print(name, func, args, "fault", fault, r)
log = Path(r["log"]).read_text(errors="replace")
print("\n".join(x[:900] for x in log.splitlines()[-60:]))
sys.exit(0 if r["passed"] else 1)

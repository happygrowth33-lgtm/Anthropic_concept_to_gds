"""python tools/handover/pack_databases.py [--dry] <part> <parts> [run ...]: one compressed archive per layout run for the branch layout-databases, as small as the queue can go on from.
Databases of steps that are over (floor plan, placement; for finished runs also clock tree and routing) become empty files with their old times: make sees nothing to repeat."""
import io, json, os, sys, tarfile, time
from pathlib import Path
R = Path(os.environ.get("LAY_HOME", "lay")).resolve() / "runs"; OUT = Path("layout-databases"); OUT.mkdir(exist_ok=True)
dry = "--dry" in sys.argv; a = [x for x in sys.argv[1:] if x != "--dry"]; part, parts = int(a[0]), int(a[1]); only = a[2:]
st = json.loads(Path("tools/block_status/stages.json").read_text()); runs = only or [o["run"] for o in st if o["run"]]


def plan(run):
    """[(path or None for an empty file, name in the archive, size, time, link)]"""
    w = R / run; base = next(w.glob("results/asap7/*/base")); done = (base / "6_final.odb").exists(); grt = (base / "5_1_grt.odb").exists(); out = []; first = {}
    for p in sorted(w.rglob("*")):
        if p.is_symlink() or not p.is_file(): continue
        n = p.relative_to(w).as_posix(); s = p.stat(); f = p.name; empty = False
        if n.startswith("objects/") and "binary_libs" in n or f == "6_final.spef" or f.endswith(".so"): continue       # caches, and what one command makes again
        if n.startswith(("gates/work", "scratch", "tmp")) or f == "eco_maze.log" or f in ("state", "steps") and not done or f.endswith((".tmp.odb", ".png", ".gds", ".gds.gz")): continue
        if p.parent == base and f.endswith((".odb", ".gds", ".spef")):
            k = f[:2]; empty = k in ("2_", "3_") or f == "1_synth.odb" or done and k in ("4_", "5_") or not done and k == "5_" and f != "5_1_grt.odb"
        if n.startswith("reports/") and s.st_size > 5e6 or n.startswith("logs/") and s.st_size > 2e7: continue
        link = None
        if f.endswith(".odb") and not empty:
            key = (s.st_size,); twin = first.get(key)
            if twin and (twin.samefile(p) or twin.read_bytes() == p.read_bytes()): link = twin.relative_to(w).as_posix()
            else: first[key] = p
        out.append((None if empty else p, n, 0 if empty or link else s.st_size, s.st_mtime, link))
    return out


total = 0
for i, run in enumerate(runs):
    if i % parts != part: continue
    if not (R / run).exists(): print("not there", run); continue
    x = plan(run); size = sum(e[2] for e in x); total += size
    if dry: print(f"{size / 1e6:7.0f} MB {run}  " + " ".join(f"{e[1].split('/')[-1]}={e[2] / 1e6:.0f}" for e in sorted(x, key=lambda e: -e[2])[:7])); continue
    f = OUT / f"{run}.tar.xz"; t0 = time.time()
    if f.exists() and not only: continue
    with tarfile.open(f.with_suffix(".tmp"), "w:xz", preset=2) as t:
        for p, n, s, m, link in x:
            e = tarfile.TarInfo(f"{run}/{n}"); e.mtime = m; e.mode = 0o644
            if link: e.type = tarfile.LNKTYPE; e.linkname = f"{run}/{link}"; t.addfile(e)
            elif p is None: t.addfile(e)
            else:
                e.size = s
                with open(p, "rb") as h: t.addfile(e, h)
    os.replace(f.with_suffix(".tmp"), f); print(f"{run}: {size / 1e6:.0f} MB -> {f.stat().st_size / 1e6:.1f} MB, {time.time() - t0:.0f} s", flush=True)
print("sum", round(total / 1e6), "MB")

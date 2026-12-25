#!/usr/bin/env python3
"""Which stored rows of all engineers were made with exactly the files of the merged set (same digest of circuits, bench and tests), and which tests no such row has.
  proof.py [BENCH..] [-v]     BENCH: part of the folder below tb/;  -v every row.   Writes results/proof.json
The digests are those of the benches themselves, calculated by rules/evidence.py of the rules engineer on merge/repo."""
import importlib.util, json, sys
from pathlib import Path
S = Path("$S"); HERE = S / "merge"; REPO = HERE / "repo"
spec = importlib.util.spec_from_file_location("evidence", S / "rules_repo/rules/evidence.py"); ev = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True; spec.loader.exec_module(ev); ev.ROOT = REPO
FOLDERS = [REPO / "results", *sorted((HERE / "runs").glob("*/results")), Path("results"), *sorted(S.glob("lay/rtl_*/results")), S / "ucie_repo/results",
           *sorted(S.glob("work_*/results")), *sorted(S.glob("work_*/*/results")), *sorted(S.glob("build/**/results")), S / "rules_repo/results"]
BENCH = [ev.Csr("hbf_csr", "hbf_csr_tests.json"), ev.Wr("hbf_wr", "hbf_wr_tests.json"), ev.Blk("hbf_blk", "hbf_blk_tests.json"), ev.Bench("hbf_boot", "hbf_boot_tests.json"),
         ev.Read("hbf", "hbf_read_tests.json"), ev.Top("hbf_top", "hbf_top_tests.json"), ev.Die("hbf_die", "hbf_die_tests.json"), ev.Adapter("ucie/adapter", "ucie_adapter_tests.json")]
args = [a for a in sys.argv[1:] if a[0] != "-"]; out = {}
for b in BENCH:
    name = b.dir.relative_to(ev.ROOT / "tb").as_posix() if b.dir.is_relative_to(ev.ROOT) else "/".join(b.dir.parts[b.dir.parts.index("tb") + 1:])
    if args and not any(a in name for a in args): continue
    b.dir = REPO / "tb" / name; stored = b.file.name; rows, n = [], 0; tests = {}
    for d in dict.fromkeys(FOLDERS):
        b.file = d / stored
        try:
            for cmd, path, seen, now, row in b.rows():
                n += 1
                for t in seen: tests.setdefault(f"{path.stem}.{t}", [])
                if now:
                    rows.append(dict(folder=str(d), command=cmd, passed=[t for t, v in seen.items() if v == "passed"], failed=[t for t, v in seen.items() if v != "passed"], date=row.get("date", ""), sources=row.get("sources") or row.get("rtl")))
                    for t, v in seen.items(): tests[f"{path.stem}.{t}"].append(v)
        except Exception as e: print(f"{name}: {d}: {type(e).__name__}: {e}")
    have = [t for t, v in tests.items() if "passed" in v and "failed" not in v]; bad = [t for t, v in tests.items() if "failed" in v]
    print(f"tb/{name}: {len(rows)} of {n} stored rows were made with the files of the set; {len(have)} of {len(tests)} tests have passed on it, {len(bad)} failed")
    if bad: print("   failed:", *bad)
    if len(have) + len(bad) < len(tests): print("   no row on the set:", *[t for t, v in tests.items() if not v])
    if "-v" in sys.argv:
        for r in rows: print(f"   {r['command'][:150]} | {len(r['passed'])} passed, {len(r['failed'])} failed | {r['folder'].replace(str(S), 'S')}")
    out[f"tb/{name}"] = dict(rows=rows, open=[t for t, v in tests.items() if not v])
if not args: (HERE / "results/proof.json").write_text(json.dumps(out, indent=1) + "\n")

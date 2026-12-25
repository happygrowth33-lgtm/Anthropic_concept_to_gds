"""Which rows belong to the files as they are now: M (shared folder) and my copy of the merged form."""
import importlib.util, json, re, shlex, sys
sys.dont_write_bytecode = True
for name, root in (("shared", "this repository"), ("merged", "$S/work_hbf_boot/mg")):
    spec = importlib.util.spec_from_file_location("run_" + name, root + "/tb/hbf_boot/run.py")
    r = importlib.util.module_from_spec(spec); spec.loader.exec_module(r)
    now = {k: r.digest(r.sources(top) + r.scripts(mod)) for k, (top, mod) in r.SETS.items()}
    print(name, now)
    for c, v in json.load(open(root + "/results/hbf_boot_tests.json")).items():
        kind = re.search(r"run\.py (\w+)", c)[1]
        n = v["failed"]
        print("  ", "NOW " if v["sources"] == now[kind] else "old ", v["sources"], v["passed"], "passed", n if isinstance(n, int) else len(n), "failed", v.get("known_faults", ""), "|", c.replace("python tb/hbf_boot/run.py ", "")[:150])

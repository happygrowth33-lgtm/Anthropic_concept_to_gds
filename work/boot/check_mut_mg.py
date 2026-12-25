import re, sys
sys.path.insert(0, "$S/work_hbf_boot/mg/tb/hbf_boot")
sys.dont_write_bytecode = True
import types
sys.modules["run"] = types.ModuleType("run")
import mutate
R = mutate.ROOT / "rtl/hbf"
bad = 0
for name, f, good, broken, tests in mutate.BUGS:
    n = (R / f).read_text().count(good)
    if n != 1:
        bad += 1
        print(n, name)
names = [b[0] for b in mutate.BUGS]
print(len(names), "bugs,", len(set(names)), "names,", bad, "with a text that does not fit")

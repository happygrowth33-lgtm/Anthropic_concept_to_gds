"""bugs_apply.py: are all planted bugs applicable one after the other in the same files, as mutate.py does it?"""
import os, re, types
os.environ.setdefault("HOST", "model")                 # HOST=core: the bugs of the NPU end
src = open("tb/link/mutate.py").read().replace("sys.exit(main())", "")
m = types.ModuleType("m"); m.__file__ = os.path.abspath("tb/link/mutate.py"); exec(compile(src, m.__file__, "exec"), m.__dict__)
text, bad = {}, 0
for n, (name, f, t, new, tests) in enumerate(m.BUGS, 1):
    a, good, b = re.fullmatch(r"(.*)<<(.*)>>(.*)", t, re.S).groups()
    old = text.get(f) or open(f).read()
    if old.count(a + good + b) != 1: bad += 1; print(n, name, "|", f, "|", t, old.count(a + good + b)); continue
    text[f] = old.replace(a + good + b, f"{a}(link_bug_pkg::bug == {n} ? ({new.replace('GOOD', good)}) : ({good})){b}")
print(len(m.BUGS), "bugs,", bad, "not applicable")

"""Which outputs differ between tmp/gold.blif and tmp/gate.blif: random inputs, bit-parallel."""
import random, re, sys
sys.path.insert(0, "."); import lec_rtl
a, b = lec_rtl.Side("tmp/gold.blif"), lec_rtl.Side("tmp/gate.blif"); outs = lambda f: re.search(r"^\.outputs (.*)$", open(f).read().replace("\\\n", " "), re.M)[1].split()
o = outs("tmp/gold.blif"); p = outs("tmp/gate.blif"); print(len(o), len(p), set(o) ^ set(p)); bits = 512; full = (1 << bits) - 1
val = lambda n: random.Random("x" + n).getrandbits(bits); x, y = a.run(o, val, full), b.run(p, val, full); d = [n for n in o if x[n] != y[n]]; print(len(d), "differ")
for n in d[:40]: print(n, bin(x[n] ^ y[n]).count("1"), "of", bits, "ones", bin(x[n]).count("1"), bin(y[n]).count("1"))

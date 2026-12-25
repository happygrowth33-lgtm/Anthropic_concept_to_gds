# try_group.py <first.blif> <second.blif> <folder> <pattern of outputs> <short,most,lim,keep> [twice]      one group of outputs with one setting; networks kept as pickles
import pickle, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); import xor_eq as X
sys.setrecursionlimit(100000)
def net(p, q):
    q = Path(q)
    if q.exists(): return pickle.loads(q.read_bytes())
    n = X.Net(p); q.write_bytes(pickle.dumps(n)); return n
folder = Path(sys.argv[3]); a, b = net(sys.argv[1], folder / "a.pickle"), net(sys.argv[2], folder / "b.pickle"); X.say("read")
outs = [o for o in a.outputs if re.search(sys.argv[4], o)]
g = X.Forms(*map(int, sys.argv[5].split(","))); c = time.process_time()
left, common = X.forms_of(a, b, outs, g, len(sys.argv) > 6)
X.say(f"{len(outs)} outputs, {len(left)} left after forms, {len(g.sig)} forms, {len(g.symbol)} long sums, {len(g.mono_vars)} products, {time.process_time() - c:.1f} s of processor time"); c = time.process_time()
r = {o: X.few(a, b, common, o) for o in left}
X.say(f"all values: {sum(x is True for x in r.values())} equal, {sum(x is False for x in r.values())} different, {sum(x is None for x in r.values())} open, {time.process_time() - c:.1f} s of processor time")
left = [o for o in left if r[o] is None]; print("open", X.kinds(left), left[:12]); (folder / "open.txt").write_text("\n".join(left) + "\n")
if left: print("written", X.write_rest(a, b, common, left, str(folder / "rest_try")))

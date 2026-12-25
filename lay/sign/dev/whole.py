import sys, time, os, collections
sys.path.insert(0, "lay/flow")
import mdrc
t0, c0 = time.time(), time.process_time(); dbu = mdrc.open_gds(sys.argv[1]); print("read", round(time.process_time() - c0, 2), "dbu", dbu, mdrc.extent())
found = collections.Counter(); last = [time.process_time()]; cost = collections.Counter()
def out(layer, name):
    found[name] += layer.count(); now = time.process_time(); cost[name] += now - last[0]
    if now - last[0] > 0.4: print(f'{now - c0:7.1f} {name:16} {now - last[0]:6.2f} s  {layer.count()}', flush=True)
    last[0] = now
d = mdrc.Deck(dbu, on_output=out); m = mdrc.load_deck(os.environ["ORFS_FLOW"] + "/platforms/asap7/drc/asap7_drc.py"); m.drc(d)
print("rules", len(d.text), "markers", sum(found.values()), "cpu", round(time.process_time() - c0, 1), "wall", round(time.time() - t0, 1)); print({k: v for k, v in found.most_common() if v})
print("slowest", [(k, round(v, 2)) for k, v in cost.most_common(12)]); import resource; print("MB", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024)

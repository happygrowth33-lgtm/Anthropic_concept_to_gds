import sys, cProfile, pstats, time; sys.dont_write_bytecode=True
sys.path.insert(0,"dev/model")
from step import check
names=["ling-3.0-flash","kimi-k3"]
t=time.process_time(); pr=cProfile.Profile(); pr.enable()
print(check.test_more(names)); pr.disable(); print("CPU", time.process_time()-t)
pstats.Stats(pr).sort_stats("tottime").print_stats(18)

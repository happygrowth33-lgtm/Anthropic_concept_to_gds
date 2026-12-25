import sys, time
sys.dont_write_bytecode = True; sys.path.insert(0, "lay/sign/dev")
import lec_rtl, resource
t = time.time(); s = lec_rtl.Side(sys.argv[1]); print(round(time.time() - t), "s read", len(s.at), resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, "MB", flush=True)
print(lec_rtl.twins(s, sys.argv[2:]), round(time.time() - t), "s", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, "MB")

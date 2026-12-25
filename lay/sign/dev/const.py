"""const.py <blif> <cells>: what constants() and twins() say; on files that are there already"""
import sys, time, resource
sys.dont_write_bytecode = True; sys.path.insert(0, "lay/sign/dev")
import lec_rtl
t = time.time(); s = lec_rtl.Side(sys.argv[1]); left = [n for n in sys.argv[2:]]; c = lec_rtl.constants(s, left); print("constant", c, round(time.time() - t), "s")
print("twins", lec_rtl.twins(s, [n for n in left if n not in c]), round(time.time() - t), "s", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, "MB")

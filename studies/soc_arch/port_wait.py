"""Waiting times of 4 KiB blocks beside the ring, with the port model of the critic (c6_port.py, calibrated with hbm_efficiency.json): one half, 16 ports, 32 tiles; five seeds, worst value."""
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, "$S/work_soc_critic")
import c6_port as c
print("streams  ring GB/s  blocks ahead  busy(min)  mean  99 % (max)  GB/s per port")
for streams, cyc, name in ((6, 64, "matrices, 6 lists per half"), (8, 64, "matrices, 8 lists per half")):
    for ring in (0, 193.3):
        for ahead in (8, 16, 32):
            r = [c.half(ring / 256, streams, cyc, ahead=ahead, n=400, seed=s) for s in range(1, 6)]
            print(f"{name:30s} {ring:6.1f} {ahead:3d}   {min(x[0] for x in r):.3f}  {sum(x[1] for x in r) / 5:6.0f}  {max(x[3] for x in r):6d}  {min(x[4] for x in r):5.1f}", flush=True)

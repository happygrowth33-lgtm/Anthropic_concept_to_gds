"""Runs a command and prints processor time and peak memory of it and its children."""
import resource, subprocess, sys, time
t=time.time(); r=subprocess.run(sys.argv[1:],stdout=subprocess.DEVNULL if len(sys.argv)>9 else None)
u=resource.getrusage(resource.RUSAGE_CHILDREN); print(f"exit {r.returncode}, CPU {u.ru_utime+u.ru_stime:.0f} s, peak {u.ru_maxrss/1024:.0f} MB, {time.time()-t:.0f} s on the clock",flush=True)

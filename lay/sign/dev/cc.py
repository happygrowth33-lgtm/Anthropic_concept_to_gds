"""cc.py <build folder> <file.cpp> <options ...>: processor seconds and size of the object, one line for each level given as -O0 -O1 -Os"""
import os, resource, subprocess, sys, time
b, f, *levels = sys.argv[1:]; v = "$S/eda/lib/python3.13/site-packages/verilator/include"; out = f"$S/build/lay_sign/x_{os.getpid()}.o"
for o in levels:
    t, c = time.time(), resource.getrusage(resource.RUSAGE_CHILDREN); r = subprocess.run(["c++", "-I.", f"-I{v}", f"-I{v}/vltstd", *"-DVERILATOR=1 -DVM_COVERAGE=0 -DVM_SC=0 -DVM_TIMING=0 -DVM_TRACE=0 -DVM_TRACE_FST=0 -DVM_TRACE_VCD=0 -DVM_TRACE_SAIF=0 -DVM_VPI=1".split(), "-DVM_PREFIX_INCLUDE=<Vtop.h>", "-DVM_PREFIX_INCLUDE_DPI=<Vtop__Dpi.h>", o, "-c", "-o", out, f], cwd=b, capture_output=True, text=True)
    n = resource.getrusage(resource.RUSAGE_CHILDREN); print(f, o, f"{n.ru_utime + n.ru_stime - c.ru_utime - c.ru_stime:.1f} processor s, {time.time() - t:.0f} s, {n.ru_maxrss // 1024} MB,", os.path.getsize(out) if r.returncode == 0 else r.stderr[-300:], flush=True)
    if os.path.exists(out): os.remove(out)

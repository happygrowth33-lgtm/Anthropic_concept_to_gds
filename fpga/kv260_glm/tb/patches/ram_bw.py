#!/usr/bin/env python3
"""The RAM with a write enable per bit, as block RAM of the FPGA against the one of today (tb_ram_bw.sv).

  python fpga/kv260_glm/tb/patches/ram_bw.py"""
import subprocess

from tree import HERE, finish, prep, workdir

work = workdir("ram_bw")
(work / "hbf_ram_bw.sv").write_bytes(prep.source("rtl/hbf/hbf_ram_bw.sv"))
(work / "ram_1r1w.sv").write_bytes(prep.source("rtl/ram_1r1w.sv"))
cmd = ["nice", "-n", "10", "verilator", "--binary", "-j", "2", "--timing", "--x-initial", "unique", "-CFLAGS", "-std=gnu++20 -fcoroutines", "-Wno-fatal", "-Wno-lint", "--top-module", "tb_ram_bw",
       "--Mdir", str(work / "obj"), str(HERE / "tb_ram_bw.sv"), str(work / "hbf_ram_bw.sv"), str(work / "ram_1r1w.sv")]
built = subprocess.run(cmd, capture_output=True, text=True)
said = subprocess.run([work / "obj/Vtb_ram_bw", "+verilator+rand+reset+2"], capture_output=True, text=True).stdout if built.returncode == 0 else built.stderr[-3000:]
print("\n".join(ln for ln in said.splitlines() if not ln.startswith("-")))
finish([] if "RAM PASS" in said else ["the two RAMs differ"], work)

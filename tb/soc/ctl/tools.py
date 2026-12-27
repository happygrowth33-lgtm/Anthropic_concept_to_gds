"""Small helpers of the benches of the controller: assemble, link, build."""
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]          # the switches of tb/run.py
MARCH = {0: "rv32imc_zcb_zcmp", 1: "rv32imc_zba_zbb_zbs_zcb_zcmp", 2: "rv32imc_zba_zbb_zbs_zbc_zbkb_zbkx_zcb_zcmp"}


def run(cmd, **k):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **k)
    if r.returncode:
        raise RuntimeError(" ".join(map(str, cmd)) + "\n" + (r.stdout + r.stderr)[-4000:])
    return r.stdout


def link(work, name, sources, text, data=None, march="rv32imc_zba_zbb_zbs_zcb_zcmp", entry="_start", flags=()):
    """Assembler and C files -> ELF and image that starts at `text`; returns the image and the symbols."""
    work = Path(work)
    ld = work / f"{name}.ld"
    ld.write_text(f"ENTRY({entry})\nSECTIONS {{\n . = {text:#x};\n .text : {{ *(.text.start) *(.text .text.*) *(.rodata .rodata.*) *(.srodata .srodata.*) }}\n" + (f" . = {data:#x};\n" if data else "")
                  + " .data : { *(.data .data.*) *(.sdata .sdata.*) }\n .bss : { *(.sbss .sbss.*) *(.bss .bss.*) *(COMMON) }\n _end = .;\n /DISCARD/ : { *(.comment) *(.riscv.attributes) *(.note*) *(.eh_frame*) }\n}\n")
    elf = work / f"{name}.elf"
    objs = []
    for s in sources:
        o = work / (Path(s).name + f".{name}.o")
        run(["clang", "--target=riscv32", f"-march={march}", "-mabi=ilp32", "-mno-relax", "-Os", "-ffreestanding", "-fno-builtin", "-nostdlib", *flags, "-c", s, "-o", o])
        objs.append(o)
    run(["ld.lld", "-T", ld, "--no-relax", "-o", elf, *objs])
    img = work / f"{name}.bin"
    run(["llvm-objcopy", "-O", "binary", elf, img])
    return img.read_bytes(), symbols(elf)


def symbols(elf):
    out = {}
    for l in run(["llvm-nm", elf]).splitlines():
        f = l.split()
        if len(f) == 3: out[f[2]] = int(f[0], 16)
    return out


def hex32(data, path):
    data = data + bytes(-len(data) % 4)
    Path(path).write_text("\n".join(f"{int.from_bytes(data[i:i + 4], 'little'):08x}" for i in range(0, len(data), 4)) + "\n")


def ibex_files(folder):
    """The files of a copy of Ibex in the order in which they have to be read, and its include folders."""
    folder = Path(folder)
    byname = {}
    for f in sorted(folder.rglob("*.sv")) + sorted(folder.rglob("*.svh")):
        byname.setdefault(f.name, f)
    first = ["prim_ram_1p_pkg", "prim_secded_pkg", "prim_mubi_pkg", "prim_count_pkg", "prim_cipher_pkg", "prim_util_pkg", "ibex_pkg", "ibex_cheriot_pkg"]
    rest = ("alu branch_predict cheriot_ex compressed_decoder controller counter cs_registers csr decoder dummy_instr ex_block fetch_fifo icache id_stage if_stage load_store_unit multdiv_fast multdiv_slow pmp "
            "prefetch_buffer wb_stage register_file_ff trvk lockstep core top").split()
    src = [byname[n + ".sv"] for n in first if n + ".sv" in byname] + [byname[f"ibex_{n}.sv"] for n in rest if f"ibex_{n}.sv" in byname]
    inc = sorted({f.parent for f in folder.rglob("*.sv*")})
    return src, inc


def verilate(top, src, build, inc=(), define=(), params=None, binary=False, extra=(), jobs=None, slot=True):
    build = Path(build)
    build.mkdir(parents=True, exist_ok=True)
    cmd = ["verilator", "--binary" if binary else "--cc", "--timing", "--assert", "-O3", "--top-module", top, "-Mdir", build, "-o", "sim", "-j", str(jobs or os.environ.get("JOBS", 1)), "-CFLAGS", "-O1 -std=gnu++20 -fcoroutines", *extra]
    cmd += [f"-I{i}" for i in inc] + [f"-D{d}" for d in define] + [f"-G{k}={v}" for k, v in (params or {}).items()] + list(src)
    s = os.environ.get("SLOT")
    if s and slot: cmd = [s] + cmd
    log = build / "build.log"
    with open(log, "w") as f:
        r = subprocess.run([str(c) for c in cmd], stdout=f, stderr=subprocess.STDOUT)
    if r.returncode: raise RuntimeError(f"build of {top} failed, {log}\n" + log.read_text()[-3000:])
    return build / "sim"

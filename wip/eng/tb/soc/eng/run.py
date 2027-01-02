#!/usr/bin/env python3
"""Builds the bench of the engine adapter and runs scenarios of test_eng.py on it.

  python tb/soc/eng/run.py ref                                 the reference tests itself
  python tb/soc/eng/run.py beh [scenario ..] [seeds=1-5]        stand-in of the adapter + stand-in of the engine: is the bench right?
  python tb/soc/eng/run.py faults                              faults planted in the stand-in: the bench has to turn red
  python tb/soc/eng/run.py rtl [scenario ..] [seeds=1-5]        the circuit + stand-in of the engine: 2 to 16 channels, any order and rate
  python tb/soc/eng/run.py engine [scenario ..]                 the circuit + the real expert engine with models of flash and HBM
  python tb/soc/eng/run.py stack [scenario ..]                  eng_stack, the whole stack as on the die: strips, copies, store of the down results, ring links; flash and HBM as in tb/soc/dma
  python tb/soc/eng/run.py speed [m4 v41f] [NCH=2] [EXPERTS=8]  eng_stack with channels of 32 rows at the rates of the product, see speed_eng.py
  python tb/soc/eng/run.py store [scenario ..] [seeds=1-5]      the store of the down results alone
  python tb/soc/eng/run.py ring beh|rtl|real [scenario ..] [seeds=1-5] [NST=21]      the ring link: its stand-in, the circuit with a simple memory, the circuit with hbm_ctrl and HBM4
Environment: BUILD (folder for builds and runs), FAULT=n (planted fault of the stand-in), RTL (another folder with rtl/, for mutate.py), KEEP=1 (keep the files of good runs), REUSE=1
"""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RTL = Path(os.environ.get("RTL", ROOT))
BUILD = Path(os.environ.get("BUILD", ROOT / "build/soc_eng"))
WARN = ["-Wall", "-Wno-fatal", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME", "-Wno-WIDTHTRUNC", "-Wno-WIDTHEXPAND", "-Wno-VARHIDDEN", "-Wno-INITIALDLY", "-Wno-UNDRIVEN", "-Wno-TIMESCALEMOD", "-Wno-PROCASSINIT", "-Wno-SYNCASYNCNET"]
DIES = dict(demo=dict(LOW=2, HALF=0, VT=1, DIE=0, PORT_LG=1, COL_LG=1, YA0=0, YA1=31, YB0=31, YB1=31, CTL_X=0, CTL_Y=3, VEC_Y=3),
            chip=dict(LOW=2, HALF=1, VT=3, DIE=1, PORT_LG=4, COL_LG=3, YA0=5, YA1=0, YB0=7, YB1=12, CTL_X=0, CTL_Y=6, VEC_Y=6))
DIES["speed"] = dict(DIES["chip"], ROWS=32, XA_W=12, PART_LG=7, HA_W=20, FIFO_LG=9, BUF_LG=5, BLK_LG=10, MEM_LG=4, HI_LG=1)              # a stack of the product, see speed_eng.py


FIRST = []                                                              # files that come before all others: mutate.py plants faults


def engine_standin(build):
    """the port list of the real engine in front of the body of the stand-in"""
    s = (RTL / "rtl/engine/expert_engine.sv").read_text()
    a = s.index("module expert_engine")
    head = s[a:s.index("\n);", a) + 3]
    out = build / "eng_beh.sv"
    out.write_text("`default_nettype none\n" + head + "\n" + (HERE / "eng_beh.svh").read_text())
    return out


def libs(): return [x for d in ("engine", "npu", "soc", "") for x in ("-y", str(RTL / "rtl" / d))]


# Compiled once, however often they stand in the design (as in tb/engine/run.py)
SHARED = ["npu_strip", "npu_rd_lane", "npu_act_seg", "npu_edge_a", "npu_mid_core", "npu_edge_b", "npu_hbm_end", "eng_fadd", "vec_fix2f", "swiglu_lane", "pe_row_fp4", "chan_end", "ring_link", "npu_rd_core", "eng_channel", "dma_flash", "dma_hbm",
          "ring_link_e", "ring_link_m", "chan_store", "chan_dma", "hbm4_slice", "hbm4_pc"]


def stack_sources(speed=False):
    """the whole stack with ring links and the memories of the DMA's bench"""
    r, t, pkgs = RTL / "rtl", ROOT / "tb/soc/dma", ("eng_pkg.sv", "soc_rec_pkg.sv", "eng_adapter_pkg.sv", "expert_engine.sv")
    soc = ["chan_dma", "chan_dma_ctx", "chan_dma_rd", "chan_dma_wr", "chan_mem", "chan_port", "eng_adapter_sum", "eng_adapter_cho", "eng_adapter_rec", "eng_adapter", "soc_sync", "link_hello", "link_word", "gray_port", "beat_pack", "ring_link", "chan_fence", "chan_store", "chan_end", "eng_stack"]
    src = [r / "engine/eng_pkg.sv", r / "soc/soc_rec_pkg.sv", r / "soc/eng_adapter_pkg.sv", t / "dma_tb_pkg.sv"]
    src += [f for d in ("engine", "vec", "", "npu") for f in sorted((r / d).glob("*.sv")) if f.name not in pkgs] + [r / "link/npu_host_wr.sv"] + [r / f"soc/{f}.sv" for f in soc]
    if "MEM_REAL" in os.environ.get("DEFINES", ""): src += real_hbm()
    if speed: src = [f for f in src if f.name not in ("pe_row_fp4.sv", "pe_group_fp4.sv", "mac_tile_fp4.sv", "swiglu_q4.sv")] + [ROOT / "tb/engine/fast_models.sv"]          # stand-ins of the same names
    return src + [t / "dma_flash.sv", t / "dma_hbm.sv", HERE / "net_model.sv", HERE / "tb_stack.sv"]


def real_hbm():
    r, t = RTL / "rtl/hbm", ROOT / "tb/hbm"
    return [r / "hbm_pkg.sv", t / "hbm4_pkg.sv", t / "hbm4_cfg_pkg.sv"] + [f for f in sorted(r.glob("*.sv")) if f.name != "hbm_pkg.sv"] + [t / f for f in ("hbm4_pc.sv", "hbm4_phy.sv", "hbm4_slice.sv")]


def sources(kind, build):
    r = RTL / "rtl"
    if kind in ("stack", "speed"): return FIRST + stack_sources(kind == "speed")
    pkg = r / "engine/eng_pkg.sv"
    src = [pkg, r / "soc/soc_rec_pkg.sv"]
    if kind == "beh": src += [HERE / "adapter_beh.sv", engine_standin(build)]
    else:
        src += [r / "soc/eng_adapter_pkg.sv", r / "soc/soc_sync.sv"] + [f for f in sorted((r / "soc").glob("eng_adapter*.sv")) + sorted((r / "soc").glob("eng_act*.sv")) if not f.name.endswith("_pkg.sv")]
        if kind == "rtl": src += [engine_standin(build)] + [r / "ram_1r1w.sv"]
        else:
            src += [f for f in sorted((r / "engine").glob("*.sv")) if f != pkg] + sorted((r / "vec").glob("*.sv")) + sorted(r.glob("*.sv")) + sorted((r / "npu").glob("*.sv"))
            src += [ROOT / "tb/hbf_ch_model.sv", ROOT / "tb/hbm_model.sv"]
    return FIRST + [f for f in src if f.exists()] + [HERE / "net_model.sv", HERE / "copy_beh.sv", HERE / "tb_eng.sv"]


def shared(b):
    (b / "shared.vlt").write_text("`verilator_config\n" + "".join(f'no_inline -module "{m}"\n' for m in SHARED))
    return ["-Wno-BLKANDNBLK", str(b / "shared.vlt")]                   # mac_tile_fp4: cs[0] is a register, cs[1] comes out of the rows; different bits, so no harm


def lint(kind, die, **par):
    """warnings of the files of the circuit only"""
    b = BUILD / "lint"
    b.mkdir(parents=True, exist_ok=True)
    cmd = ["verilator", "--lint-only", "-O3", "--timing", "--assert", *WARN, "--top-module", "tb_stack" if kind in ("stack", "speed") else "tb_eng", *shared(b), *[f"-G{k}={v}" for k, v in {**DIES[die], **par}.items()], *(["+define+ENGINE_REAL"] if kind == "engine" else []), *(libs() if kind == "rtl" else []), *map(str, sources(kind, b))]
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def build(kind, die="demo", tag="", **par):
    """-> path of the program"""
    par = {**DIES[die], **par}
    name = "_".join([kind, die] + [f"{k}{v}" for k, v in par.items() if k not in DIES[die]] + ([tag] if tag else []))
    b = BUILD / name
    b.mkdir(parents=True, exist_ok=True)
    top = "tb_stack" if kind in ("stack", "speed") else "tb_eng"
    exe = b / ("V" + top)
    if os.environ.get("REUSE") and exe.exists(): return exe
    cmd = ["verilator", "--binary", "--timing", "--assert", "-O3", *WARN, *(shared(b) if kind in ("stack", "speed", "engine") else []), "--top-module", top, "-Mdir", str(b), "-j", os.environ.get("JOBS", "1"), "--x-assign", "unique", "--x-initial", "unique",
           "-CFLAGS", "-std=c++20 -fcoroutines", "-MAKEFLAGS", f"OPT_FAST={os.environ.get('SIM_OPT', '-O1')} OPT_SLOW=-O0 OPT_GLOBAL=-O1", *[f"-G{k}={v}" for k, v in par.items()]]
    if kind == "engine": cmd += ["+define+ENGINE_REAL"]
    if kind == "rtl": cmd += libs()
    cmd += [f"+define+{d}" for d in os.environ.get("DEFINES", "").split()] + [str(f) for f in sources(kind, b)]
    t = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, "OBJCACHE": os.environ.get("OBJCACHE", "ccache")})
    (b / "build.log").write_text(p.stdout + p.stderr)
    if p.returncode: sys.exit("\n".join([x for x in (p.stdout + p.stderr).splitlines() if "%Error" in x or "error:" in x][:20]) + f"\nbuild failed, see {b / 'build.log'}")
    for f in b.iterdir():                                               # the program is enough; precompiled headers take 200 MB
        if f.is_file() and f.suffix in (".gch", ".o", ".cpp", ".a", ".h", ".d"): f.unlink()
    print(f"built {name} in {time.time() - t:.0f} s", flush=True)
    return exe


def build_ring(kind, **par):
    """kind: beh = stand-in of the link, rtl = circuit, real = circuit in front of hbm_ctrl with its HBM4 model"""
    r = RTL / "rtl"
    name = "_".join([f"ring_{kind}"] + [f"{k}{v}" for k, v in par.items()])
    b = BUILD / name
    b.mkdir(parents=True, exist_ok=True)
    exe = b / "Vtb_ring_link"
    if os.environ.get("REUSE") and exe.exists(): return exe
    src = FIRST + [HERE / "ring_beh.sv"] if kind == "beh" else FIRST + [r / f for f in ("ram_1r1w.sv", "npu_ramfifo.sv", "engine/eng_fifo.sv", "soc/soc_sync.sv", "soc/link_hello.sv", "soc/link_word.sv", "soc/gray_port.sv", "soc/beat_pack.sv", "soc/ring_link.sv")] + [HERE / "ring_dut.sv"]
    more = []
    if kind == "real":
        src += real_hbm()
        more = ["+define+MEM_REAL", "-y", str(r)]
    cmd = ["verilator", "--binary", "--timing", "--assert", "-O3", *WARN, "-Wno-WIDTHCONCAT", "+define+SOC_CDC_RANDOM", *more, "--top-module", "tb_ring_link", "-Mdir", str(b), "-j", os.environ.get("JOBS", "1"), "--x-assign", "unique", "--x-initial", "unique",
           "-CFLAGS", "-std=c++20 -fcoroutines", "-MAKEFLAGS", "OPT_FAST=-O1 OPT_SLOW=-O0 OPT_GLOBAL=-O1", *[f"-G{k}={v}" for k, v in par.items()]] + [f"+define+{d}" for d in os.environ.get("DEFINES", "").split()] + [str(f) for f in src] + [str(HERE / "tb_ring_link.sv")]
    t = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, "OBJCACHE": os.environ.get("OBJCACHE", "ccache")})
    (b / "build.log").write_text(p.stdout + p.stderr)
    if p.returncode: sys.exit("\n".join([x for x in (p.stdout + p.stderr).splitlines() if "%Error" in x or "error:" in x][:20]) + f"\nbuild failed, see {b / 'build.log'}")
    for f in b.iterdir():
        if f.is_file() and f.suffix in (".gch", ".o", ".cpp", ".a", ".h", ".d"): f.unlink()
    print(f"built {name} in {time.time() - t:.0f} s", flush=True)
    return exe


# the ring link. Periods in ps; mode 0: words in a row as fast as given, 1: few addresses, chances and pauses
RING = {
    "full": dict(mode=0),                                               # both ways as fast as they can: the rates of R2
    "few": dict(mode=1, few=4, wr=600, rr=600, mw=200, mr=200),         # reads right behind writes to the same word
    "chase": dict(mode=1, few=2, wr=1024, rr=1024),
    "write_stops": dict(mode=1, few=8, wr=800, rr=700, stop=300),       # memory takes reads while writes stand: only the link can keep the order
    "read_stops": dict(mode=1, few=64, wr=1024, rr=700, rstop=500, mw=150),     # writes pass reads for a long time
    "read_stops_long": dict(mode=1, few=64, wr=1024, rr=900, rstop=2500, mw=300),
    "slow_strip": dict(mode=1, few=16, te=1080, tm=1000, wr=900, rr=1024),      # clocks that differ
    "slow_hbm": dict(mode=1, few=16, te=1000, tm=1090, wr=900, rr=1024),
    "full_slow_strip": dict(mode=0, te=1100, tm=1000),
    "near_clocks": dict(mode=1, few=16, te=1000, tm=1002, wr=1024, rr=1024, run=40000),
    "late_strip": dict(mode=1, few=16, re=900, rm=20, wr=700, rr=700),  # ends leave the reset at different times
    "late_hbm": dict(mode=1, few=16, re=20, rm=900, wr=700, rr=700),
    "seldom": dict(mode=1, few=3, wr=15, rr=15, run=60000),             # single words: nothing may stay in the packer
}


def play_ring(exe, name, seed, opt):
    """-> (text, first message of the bench or nothing)"""
    plus = {**RING[name], "seed": seed, "pe": seed * 137 % 1000, "pm": seed * 311 % 1000, **opt}
    if os.environ.get("FAULT"): plus["bad"] = os.environ["FAULT"]
    work = exe.parent / "runs" / f"{name}_{seed}_{os.getpid()}"
    work.mkdir(parents=True, exist_ok=True)
    text = simulate(exe, work, plus)
    if "END good" in text and "%Error" not in text and "Assertion failed" not in text: return text, ""
    return text, " | ".join([x.strip() for x in text.splitlines() if any(w in x for w in ("Error", "Assertion", "instead", "missing", "order"))][:4]) or "no end"


def ring(kind, rest):
    opt = dict(a.split("=") for a in rest if "=" in a)
    names = [a for a in rest if "=" not in a] or list(RING)
    lo, _, hi = opt.pop("seeds", "1").partition("-")
    par = {"NST": int(opt.pop("NST"))} if "NST" in opt else {}
    exe, bad = build_ring(kind, **par), 0
    for n in names:
        for seed in range(int(lo), int(hi or lo) + 1):
            text, said = play_ring(exe, n, seed, {k: int(v) for k, v in opt.items()})
            bad += bool(said)
            keep = [x.strip() for x in text.splitlines() if x.strip().startswith(("END", "RATE")) and (n.startswith("full") or not x.strip().startswith("RATE"))]
            print(f"{'FAIL' if said else 'ok  '} ring {kind} {n} {seed}: " + " | ".join(keep + [said] * bool(said))[:900], flush=True)
    return bad


def small(top, src, more=(), tag="", lint_only=False):
    """builds a bench of a small block -> the program"""
    r, b = RTL / "rtl", BUILD / (top + tag)
    b.mkdir(parents=True, exist_ok=True)
    exe = b / ("V" + top)
    if os.environ.get("REUSE") and exe.exists(): return exe
    how = ["--lint-only", "--timing", "--assert"] if lint_only else ["--binary", "--timing", "--assert", "-O3", "-Mdir", str(b), "-j", os.environ.get("JOBS", "1"), "--x-assign", "unique", "--x-initial", "unique", "-CFLAGS", "-std=c++20 -fcoroutines", "-MAKEFLAGS", "OPT_FAST=-O1 OPT_SLOW=-O0 OPT_GLOBAL=-O1"]
    cmd = ["verilator", *how, *WARN, "-Wno-WIDTHCONCAT", *more, "--top-module", top] + [f"+define+{d}" for d in os.environ.get("DEFINES", "").split()] + [str(f if Path(f).is_absolute() else r / f) for f in FIRST + src] + [str(HERE / f"{top}.sv")]
    t = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, "OBJCACHE": os.environ.get("OBJCACHE", "ccache")})
    (b / "build.log").write_text(p.stdout + p.stderr)
    if p.returncode or lint_only:
        said = [x for x in (p.stdout + p.stderr).splitlines() if "%Error" in x or "error:" in x or "%Warning" in x][:20]
        if lint_only: return print("\n".join(said) or "lint: nothing")
        sys.exit("\n".join(said) + f"\nbuild failed, see {b / 'build.log'}")
    for f in b.iterdir():
        if f.is_file() and f.suffix in (".gch", ".o", ".cpp", ".a", ".h", ".d"): f.unlink()
    print(f"built {top}{tag} in {time.time() - t:.0f} s", flush=True)
    return exe


STORE = ["engine/eng_pkg.sv", "ram_1r1w.sv", "engine/eng_fifo.sv", "soc/chan_store.sv"]


def store(rest):
    """run.py store [scenario ..] [seeds=1-5] [plusarg=number]"""
    import test_store as T
    if rest[:1] == ["lint"]: return small("tb_store", STORE, lint_only=True)
    opt = dict(a.split("=") for a in rest if "=" in a)
    lo, _, hi = opt.pop("seeds", "1").partition("-")
    exe = small("tb_store", STORE)
    return sum(not T.play(exe, n, seed, {k: int(v) for k, v in opt.items()}, simulate) for n in ([a for a in rest if "=" not in a] or list(T.SCENARIOS)) for seed in range(int(lo), int(hi or lo) + 1))


def simulate(exe, work, plus, timeout=600):
    """-> text of the run"""
    p = subprocess.run([str(exe), f"+work={work}", f"+verilator+seed+{plus.get('seed', 1)}", "+verilator+rand+reset+2", *[f"+{k}={v}" for k, v in plus.items()]], capture_output=True, text=True, timeout=timeout)
    text = p.stdout + p.stderr
    (Path(work) / "run.log").write_text(text)
    if p.returncode and "Assertion failed" not in text and "%Error" not in text: text += f"\n%Error: the program ended with {p.returncode}"
    return text


def main():
    sys.path[1:1] = [str(HERE), str(ROOT / "tb"), str(ROOT / "tb/vec"), str(ROOT / "tb/engine"), str(ROOT / "tools/soc")]
    if len(sys.argv) < 2: sys.exit(__doc__)
    kind, rest = sys.argv[1], sys.argv[2:]
    if kind == "ring":                                                  # run.py ring beh|rtl|real [scenario ..] [seeds=1-5] [NST=21]
        return sys.exit(ring(rest[0], rest[1:]) and 1)
    if kind == "store": return sys.exit(store(rest) and 1)
    if kind == "ref":
        import ref_adapter
        return ref_adapter.self_test()
    if kind == "speed":                                                 # run.py speed [m4 v41f] [NCH=2] [EXPERTS=8] [LAYERS=3] [SKIP=1] [plusarg=number]
        import speed_eng
        opt = {k: int(v) for k, v in (a.split("=") for a in rest if "=" in a)}
        exe = build("speed", "speed", NCH=opt.get("NCH", 2))
        return sys.exit(sum(not speed_eng.play(n, opt, exe) for n in ([a for a in rest if "=" not in a] or ["m4", "v41f"])) and 1)
    import test_eng
    if kind == "faults":                                                # planted in the stand-in: do they turn the bench red?
        left = test_eng.planted()
        return sys.exit(f"not seen: {left}") if left else print(f"all {len(test_eng.BAD)} faults of the stand-in are seen")
    if kind == "lint":
        code, text = lint(rest[0] if rest else "rtl", rest[1] if len(rest) > 1 else "demo", NCH=int(rest[2]) if len(rest) > 2 else 2)
        print(text[-6000:]); return sys.exit(code)
    opt = dict(a.split("=") for a in rest if "=" in a)
    names = [a for a in rest if "=" not in a]
    if not names and kind in ("engine", "stack"):
        import real_eng
        names = list(real_eng.SCENARIOS)
    names = names or [n for n, s in test_eng.SCENARIOS.items() if kind in {**test_eng.FIXED, **s}["kinds"]]
    lo, _, hi = opt.pop("seeds", "1").partition("-")
    bad = 0
    for n in names:
        for seed in range(int(lo), int(hi or lo) + 1):
            ok = test_eng.play(kind, n, seed, {k: int(v) for k, v in opt.items()})
            bad += not ok
    if bad: sys.exit(f"{bad} runs failed")


if __name__ == "__main__":
    main()

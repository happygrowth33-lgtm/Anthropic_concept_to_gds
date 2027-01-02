#!/usr/bin/env python3
"""Bench of the bridge between the two compute dies and of the host link.

  python3 tb/soc/brg/run.py self                  both references against stand-ins in C++, with mistakes planted in both (seconds)
  python3 tb/soc/brg/run.py build                 two bridges with adapters and PHY models: build only
  python3 tb/soc/brg/run.py traffic [seeds]       random traffic, sides that stop: seeds 1 to 5 or the ones that are named (1-20, 3, 4-6)
  python3 tb/soc/brg/run.py errors | links | resets | rates [seeds]         damaged flits; LinkErrors and Retrains; resets and long outages; rates and delays
  python3 tb/soc/brg/run.py one name=value ..     a single run with these options, see brg.cpp
  python3 tb/soc/brg/run.py host [seeds]          the host link alone
  python3 tb/soc/brg/run.py two [seeds]           two small meshes (2 x 3 tiles each, a clock phase for every tile) with the bridge nodes between them
  python3 tb/soc/brg/run.py check                 only the C++ of the simulator and a look at the C++ of the benches: no build

  BRG_BUILD   folder for the builds (default sim_build beside this file)      RESULTS   file to which every result is added as one line of JSON
Exit code 1 if a run had a fault."""
import fcntl, hashlib, json, os, re, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BUILD = Path(os.environ.get("BRG_BUILD", HERE / "sim_build"))
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME", "-Wno-SYNCASYNCNET"]      # the last one: checkers look at resets


def fields():                                                           # positions of all fields for C++, from the one source of the chip
    src = ROOT / "studies/soc_arch/records.py"
    text = src.read_text().replace('OUT = Path(__file__).resolve().parent / "out"', f'OUT = Path(r"{BUILD}")')
    assert str(BUILD) in text, "records.py has another OUT"
    BUILD.mkdir(parents=True, exist_ok=True)
    import io, contextlib
    with contextlib.redirect_stdout(io.StringIO()):
        exec(compile(text, str(src), "exec"), {"__name__": "__main__", "__file__": str(src)})


def call(exe, env=None, **opt):
    p = subprocess.run([str(exe)] + [f"{k}={v}" for k, v in opt.items()], capture_output=True, text=True, env={**os.environ, **{k: str(v) for k, v in (env or {}).items()}})
    line = [l for l in p.stdout.splitlines() if l.startswith("RESULT ")]
    if not line:
        return dict(faults=1, first=f"no result, code {p.returncode}: " + (p.stdout + p.stderr)[-300:], kinds="crash:1 ")
    return json.loads(line[-1][7:])


STAND = {1: "far is not cleared", 2: "writes for port row 7 enter row 5", 3: "a place is given that is in use", 4: "a place is free again before the ACK", 5: "ACK with a wrong place", 6: "ACK says stored here",
         7: "ACK goes to the wrong half", 8: "one wrong bit in 1 of 1,000 words", 9: "1 of 2,000 words is lost", 10: "1 of 2,000 words comes twice", 11: "two small packets change places",
         12: "a full side stops the other direction", 13: "an ACK for the other die is taken for an own one", 14: "bit bad is not carried", 15: "credits get lost", 16: "words taken before the link is up are forgotten",
         17: "1 of 3,000 small packets is lost", 18: "1 of 2,000 ACKs is lost"}
# Mistakes in the reference. None: a good stand-in has to look bad with it. (n, kind): faults of this kind, which stand-in n causes, are no longer reported, so this check is what finds them.
REFBUG = {1: ("port row 7 belongs to half 0", None), 2: ("far stays", None), 3: ("bad is not compared", (14, "header")), 4: ("places are not looked at", (3, "place")), 5: ("order is not looked at", (11, "order")),
          6: ("packets that came out stay in the list", None), 7: ("half of the tile forgotten in ACKs", None), 8: ("a packet that comes twice is let through", (10, "twice"))}
RUNS = {                                                                # what the random runs are, for the stand-in and for the RTL
    "full":  dict(cycles=12000),                                        # everything as fast as it goes, 32 ports
    "stall": dict(cycles=12000, mi_pm=300, si_pm=300, odd=20, mem=600, sec=700),
    "one":   dict(cycles=12000, hot=1, ack_lo=100, ack_hi=900, sec=500),                                             # one port: its 32 places are used up
    "few":   dict(cycles=12000, few=1, hot=2, mem=100, si_pm=300),                                                   # one sender, two targets for small packets: nothing may overtake
    "mi":    dict(cycles=24000, stop_mi1="6000:9000", mem=150, sec=300, ack_first=1000),                               # die 1 takes no words for a long time
    "si":    dict(cycles=24000, stop_si0="6000:9000", mem=150, sec=300, ack_first=1000),                               # die 0 takes no small packets
    "ack":   dict(cycles=24000, stop_ack0="6000:9000", mem=150, sec=300, ack_first=1000),                              # the ports of die 0 give no places back
}


def self_test(part=""):                                                 # part: bridge or host, "" both
    fields()
    exe = BUILD / "stand"
    sim = subprocess.run(["verilator", "--getenv", "VERILATOR_ROOT"], capture_output=True, text=True).stdout.strip() + "/include"
    bad = 0
    def line(good, text): nonlocal bad; bad += not good; print("  ok " if good else "FAULT", text, flush=True)
    if part != "host": bridge_self(line, sim, exe)
    if part != "bridge": host_self(line, sim)
    print("self test:", "all as expected" if not bad else f"{bad} lines are not as expected")
    return bad


def bridge_self(line, sim, exe):
    subprocess.run(["g++", "-std=c++20", "-O1", "-Wall", "-Wextra", f"-I{BUILD}", "-isystem", sim, str(HERE / "brg.cpp"), "-o", str(exe)], check=True)
    for name, opt in RUNS.items():
        for seed in (1, 2, 3):
            j = call(exe, seed=seed, **opt)
            line(j["faults"] == 0, f"{name} seed {seed}: {j['faults']} faults {j['first']}" + "".join(f", {k} {j[k]:.0f}" for k in ("0to1_words_GBs", "1to0_words_GBs", "0to1_small_GBs", "1to0_small_GBs") if k in j))
    for n, text in STAND.items():
        red = ""
        for name, opt in RUNS.items():
            if not red and (j := call(exe, dict(FAULT=n), seed=1, show=0, **opt))["faults"]: red = f"{name} ({j['kinds'].strip()[:80]})"
        line(bool(red), f"stand-in {n}, {text}: " + ("found in " + red if red else "NOT FOUND"))
    def kinds(**env): return " ".join(call(exe, env, seed=1, show=0, **opt)["kinds"] for opt in RUNS.values())
    for n, (text, slips) in REFBUG.items():
        if slips:
            fault, kind = slips; seen, now = (f"{kind}:" in kinds(FAULT=fault), f"{kind}:" in kinds(FAULT=fault, REFBUG=n))
            line(seen and not now, f"reference {n}, {text}: faults `{kind}` of stand-in {fault} " + ("disappear" if seen and not now else "still appear" if now else "were never there"))
        else:
            red = sum(call(exe, dict(REFBUG=n), seed=1, show=0, **opt)["faults"] != 0 for opt in RUNS.values())
            line(red > 0, f"reference {n}, {text}: {red} of {len(RUNS)} runs of the good stand-in are red")


HSTAND = {1: "port beside the right one", 2: "quarter of a word wrong in the other die", 3: "B before the ACKs", 4: "a word of the collector is used before its ACK", 5: "a burst goes to one port only",
          6: "strobes are not looked at", 7: "single beat without last", 8: "read of a register answered as good", 9: "two answers with each other's number", 10: "bell: value from the wrong lane",
          11: "tag of a read used again too early", 12: "far is missing in the request", 13: "answer of a register with a wrong tag", 14: "idle while a port still owes something"}
HREF = {2: ("bytes are not compared", 2, "data"), 3: ("last is not looked at", 7, "answer"), 4: ("good and bad answers are not told apart", 6, "answer"), 5: ("registers are not compared", 10, "register")}
HOST = {                                                                # runs of the host link, for the stand-in and for the RTL
    "long":   dict(cycles=20000, longest=256),
    "short":  dict(cycles=20000, lo=4, hi=30, far=20, longest=16, bad=200, reg=200, wr=500, rd=500, ask=50, wrong=1),   # many, with everything that is not allowed; at the end packets that must not come
    "stalls": dict(cycles=20000, w_pm=500, b_pm=400, r_pm=500, si_pm=500, bad=50, reg=50, longest=64, ask=20, wrong=1),
    "hot":    dict(cycles=20000, hot=2, longest=64, wr=200, rd=200),                                                # one or two blocks: reads meet writes
    "one id": dict(cycles=20000, ids=1, longest=40, bad=60),
    "stop r": dict(cycles=20000, stop_r=8000, longest=40),                                                          # the master takes no read data for a long time
    "stop b": dict(cycles=20000, stop_b=8000, longest=40),
    "cut":    dict(cycles=30000, cut_every=1777, longest=64, wr=200, rd=200, reg=30, bad=30, w_pm=600, si_pm=700)}     # the link to the host breaks in the middle of everything


def host_self(line, sim):
    exe = BUILD / "host_stand"
    subprocess.run(["g++", "-std=c++20", "-O1", "-Wall", "-Wextra", f"-I{BUILD}", "-isystem", sim, str(HERE / "host.cpp"), "-o", str(exe)], check=True)
    def differ(env):                                                    # the address rule against the one of the tables (tools/soc/rules.py), which others have written
        sys.path.insert(0, str(ROOT / "tools/soc"))
        import rules
        z = rules.Die("chip"); n = 0
        for l in subprocess.run([str(exe), "where=3000"], capture_output=True, text=True, env={**os.environ, **env}).stdout.splitlines():
            h, a, x, y, word, quarter = map(int, l.split()); p = int(z.port(a >> 6)); n += (x, y) != z.port_node(h, p) or (word, quarter) != (int(z.place(a >> 6)) << 4 | a >> 2 & 15, a & 3)
        return n
    line(differ({}) == 0, "host: address rule = tools/soc/rules.py in 3,000 places")
    n = differ({"HREFBUG": "1"}); line(n > 0, f"host reference 1, near and far port of half 1 exchanged: differs from rules.py in {n} of 3,000 places")
    for name, opt in HOST.items():
        for seed in (1, 2, 3):
            j = call(exe, seed=seed, **opt)
            line(j["faults"] == 0, f"host {name} seed {seed}: {j['faults']} faults {j['first']}, {j['writes']} writes, {j['reads']} reads, {j['not_allowed']} not allowed, {j['registers']} registers")
    for n, text in HSTAND.items():
        red = ""
        for name, opt in HOST.items():
            if not red and (j := call(exe, dict(HFAULT=n), seed=1, show=0, **opt))["faults"]: red = f"{name} ({j['kinds'].strip()[:80]})"
        line(bool(red), f"host stand-in {n}, {text}: " + ("found in " + red if red else "NOT FOUND"))
    def kinds(**env): return " ".join(call(exe, env, seed=1, show=0, **opt)["kinds"] for opt in HOST.values())
    for n, (text, fault, kind) in HREF.items():
        seen, now = (f"{kind}:" in kinds(HFAULT=fault), f"{kind}:" in kinds(HFAULT=fault, HREFBUG=n))
        line(seen and not now, f"host reference {n}, {text}: faults `{kind}` of stand-in {fault} " + ("disappear" if seen and not now else "still appear" if now else "were never there"))


# ---------------------------------------------------------------------------------------------------- RTL
def bridge_files(rtl=ROOT / "rtl"):                                    # rtl: another folder with the same names, for mutate.py
    soc = [rtl / "soc" / f"{n}.sv" for n in ("soc_rec_pkg", "mesh_pkg", "brg_pkg", "soc_sync", "brg_fdi", "brg_wtx", "brg_wrx", "brg_stx", "brg_srx", "brg_regs", "bridge")]
    return [ROOT / "rtl/ucie/ucie_adapter_pkg.sv", ROOT / "rtl/ram_1r1w.sv", *sorted(p for p in (ROOT / "rtl/ucie").glob("ucie_adapter*.sv") if "_pkg" not in p.name), *soc]


def phy_model():
    """The model of the PHY damages a flit always in its first quarter; here it takes any one, so that now and then only the second half (the second CRC) is hit."""
    text = (ROOT / "tb/hbf_die/phy_model.sv").read_text()
    if "quarter" not in text:
        for old, new in (("                if (chance(cfg_err) || (bad[d] && full)) for", "                automatic int quarter = int'($urandom_range(3));\n                if (chance(cfg_err) || (bad[d] && full)) for"),
                         ("automatic int b = 512 * i + int'($urandom_range(511));", "automatic int b = 512 * ((i + quarter) % 4) + int'($urandom_range(511));")):
            assert text.count(old) == 1, "phy_model.sv has changed"
            text = text.replace(old, new)
    BUILD.mkdir(parents=True, exist_ok=True)
    f = BUILD / "phy_model.sv"
    if not f.exists() or f.read_text() != text: f.write_text(text)
    return f


def digest(files):
    texts = [re.sub(r"//[^\n]*|/\*.*?\*/|\s+", " ", f.read_text(), flags=re.S).split() for f in sorted(files, key=lambda f: f.name)]
    return hashlib.sha256(repr(texts).encode()).hexdigest()[:8]


def build(name, top, main, src, defs=(), params={}):
    """-> program; built again only if a source has changed"""
    fields()
    d = BUILD / name
    d.mkdir(parents=True, exist_ok=True)
    lock = open(d / "lock", "w"); fcntl.flock(lock, fcntl.LOCK_EX)
    stamp = digest(src) + digest([HERE / main, *HERE.glob("*.h"), HERE.parent / "mesh/bench.h"]) + repr((sorted(defs), sorted(params.items())))
    prog = d / f"V{top}"
    if prog.exists() and (d / "stamp").exists() and (d / "stamp").read_text() == stamp: return prog
    cmd = ["verilator", "--cc", "--exe", "--build", "-j", os.environ.get("JOBS", "1"), "--assert", "--no-timing", "-O3", "--x-assign", "unique", "--x-initial", "unique", "--output-split", "0",
           "--output-split-cfuncs", "5000", "--timescale", "1ps/1ps", "+define+SOC_CDC_RANDOM", *WARN, "--top-module", top, "--Mdir", str(d), "-o", prog.name, "-MAKEFLAGS",
           "OPT_FAST=-O2 OPT_SLOW=-O0 OPT_GLOBAL=-O1", "-CFLAGS", " ".join(["-std=c++20", "-DVL_USER_STOP", "-DRTL", f"-I{BUILD}", f"-I{HERE}", *defs]), *[f"-G{k}={v}" for k, v in params.items()], *map(str, src), str(HERE / main)]
    out = subprocess.run(cmd, capture_output=True, text=True)
    (d / "build.log").write_text(" ".join(cmd) + "\n" + out.stdout + out.stderr)
    if out.returncode: print((out.stdout + out.stderr)[-6000:]); raise SystemExit(f"build of {name} failed")
    for f in list(d.glob("*.cpp")) + list(d.glob("*.o")) + list(d.glob("*.a")): f.unlink()        # only the program is needed; the rest is some 100 MB
    (d / "stamp").write_text(stamp)
    return prog


def bridge_sources(rtl=None):
    return [*bridge_files(rtl or ROOT / "rtl"), ROOT / "tb/ucie/adapter/link_rules.sv", phy_model(), ROOT / "tb/perf/phy_two.sv", HERE / "brg_die.sv", HERE / "tb_brg.sv"]


def bridge_prog(rtl=None, name="rtl", defs=()):
    return build(name, "tb_brg", "brg.cpp", bridge_sources(rtl), defs)


def sim_include():
    v = subprocess.run(["verilator", "--getenv", "VERILATOR_ROOT"], capture_output=True, text=True).stdout.strip() + "/include"
    return ["-isystem", v, "-isystem", v + "/vltstd"]


def two_sources(rtl=None):                                              # -> of a tile, of the two bridge nodes
    r = rtl or ROOT / "rtl"
    mesh = [r / "soc" / f"{n}.sv" for n in ("soc_sync", "link_hello", "link_word", "ss_port", "mesh_router", "own_port", "mesh_node")]
    brg = [f for f in bridge_files(r) if f.name != "soc_sync.sv"]
    pkg = [f for f in brg if f.name.endswith("_pkg.sv")]
    tile = [f for f in pkg if f.name in ("soc_rec_pkg.sv", "mesh_pkg.sv")] + mesh + [HERE.parent / "mesh/tb_node.sv"]
    return tile, [*pkg, *mesh, *[f for f in brg if f not in pkg], r / "soc/bridge_node.sv", ROOT / "tb/ucie/adapter/link_rules.sv", phy_model(), ROOT / "tb/perf/phy_two.sv", HERE / "brg_die.sv", HERE / "tb_two.sv"]


def two_prog(rtl=None, name="two", late=True, defs=(), only_look=False):
    """Two models of the simulator in one program. late: bits that change just before the edge are seen now or a cycle later, by chance"""
    fields()
    tile, two = two_sources(rtl)
    d = BUILD / name
    d.mkdir(parents=True, exist_ok=True)
    lock = open(d / "lock", "w"); fcntl.flock(lock, fcntl.LOCK_EX)
    stamp = digest(tile + two) + digest([HERE / "two.cpp", *HERE.glob("*.h"), HERE.parent / "mesh/bench.h"]) + repr((sorted(defs), late))
    prog = d / "two"
    if not only_look and prog.exists() and (d / "stamp").exists() and (d / "stamp").read_text() == stamp: return prog
    log = open(d / "build.log", "w")
    def do(cmd):
        log.write(" ".join(map(str, cmd)) + "\n"); log.flush()
        out = subprocess.run(list(map(str, cmd)), capture_output=True, text=True); log.write(out.stdout + out.stderr)
        if out.returncode: print((out.stdout + out.stderr)[-6000:]); raise SystemExit(f"build of {name} failed")
    for top, src, more in (("tb_node", tile, ["-GMD=2048", "-GSD=576", "-GSLICE=2048"]), ("tb_two", two, [])):
        cmd = ["verilator", "--cc", "--assert", "--no-timing", "-O3", "--x-assign", "unique", "--x-initial", "unique", "--output-split", "0", "--output-split-cfuncs", "5000", "--timescale", "1ps/1ps",
               *(["+define+SOC_CDC_RANDOM"] if late else []), *WARN, "--top-module", top, *more, "--Mdir", d / top, *src]
        if not only_look: cmd[2:2] = ["--build", "-j", os.environ.get("JOBS", "1"), "-MAKEFLAGS", "OPT_FAST=-O2 OPT_SLOW=-O0 OPT_GLOBAL=-O1", "-CFLAGS", " ".join(["-std=c++20", "-DVL_USER_STOP"])]
        do(cmd)
    cxx = ["g++", "-std=c++20", "-O2", "-Wall", "-DVL_USER_STOP", *defs, f"-I{BUILD}", f"-I{HERE}", f"-I{d / 'tb_node'}", f"-I{d / 'tb_two'}", *sim_include(), HERE / "two.cpp"]
    if only_look: do([*cxx, "-fsyntax-only"]); return None
    do([*cxx, "-o", prog, d / "tb_node/libVtb_node.a", d / "tb_two/libVtb_two.a", d / "tb_two/libverilated.a", "-pthread", "-latomic"])
    for t in ("tb_node", "tb_two"): subprocess.run(["rm", "-r", str(d / t)])                            # only the program is needed
    (d / "stamp").write_text(stamp)
    return prog


def look():
    """The C++ of the simulator for all three benches and a syntax check of what drives them"""
    fields()
    for top, main, src in (("tb_brg", "brg.cpp", bridge_sources()), ("tb_host", "host.cpp", host_sources())):
        d = BUILD / "look" / top
        subprocess.run(["mkdir", "-p", str(d)])
        for cmd in (["verilator", "--cc", "--assert", "--no-timing", "-O3", "--output-split", "0", "--timescale", "1ps/1ps", "+define+SOC_CDC_RANDOM", *WARN, "--top-module", top, "--Mdir", str(d), *map(str, src)],
                    ["g++", "-std=c++20", "-fsyntax-only", "-Wall", "-DRTL", "-DVL_USER_STOP", f"-I{BUILD}", f"-I{d}", *sim_include(), str(HERE / main)]):
            out = subprocess.run(cmd, capture_output=True, text=True)
            if out.returncode: print((out.stdout + out.stderr)[-6000:]); return 1
        print(top, "clean", flush=True)
    two_prog(name="look/two", only_look=True); print("tb_two clean")
    subprocess.run(["rm", "-r", str(BUILD / "look")])
    return 0


def host_sources(rtl=None):
    r = (rtl or ROOT / "rtl") / "soc"
    return [r / "soc_rec_pkg.sv", r / "mesh_pkg.sv", ROOT / "rtl/ram_1r1w.sv", r / "host_link.sv", HERE / "tb_host.sv"]


def host_prog(rtl=None, name="host", defs=()): return build(name, "tb_host", "host.cpp", host_sources(rtl), defs)


TRAFFIC = {**RUNS,
    "trdy":  dict(cycles=12000, trdy=300, lat=30, jitter=60),                                                        # the PHY is often not ready, the way is long
    "odd":   dict(cycles=12000, odd=500, mem=800, sec=500, regs=300)}                                                # half of the words are no writes; registers are read beside them
ERRORS = {f"{n} {e}": dict(TRAFFIC[n], err=e) for n in ("full", "stall", "odd") for e in (1e-3, 1e-2)}
ERRORS |= {"few 1e-2": dict(TRAFFIC["few"], err=1e-2), "sideband": dict(TRAFFIC["stall"], err=1e-3, sb_lose=.05, sb_err=.05, rt=4000)}
LINKS = {
    "linkerror": dict(cycles=60000, le=12000, mem=700, sec=700, odd=30),                                             # one every 12,000 cycles for each pair
    "retrain":   dict(cycles=30000, rt=1500, mem=700, sec=700, odd=30, err=1e-3),
    "both":      dict(cycles=60000, le=15000, rt=4000, mem=700, sec=700, odd=30, err=1e-3, mi_pm=200, si_pm=200),
    "often":     dict(cycles=60000, le=2500, mem=500, sec=500, odd=100, quiet=40000),                                # so often that many come while the link starts
    "short cut": dict(cycles=60000, cut0="8000:9000", cut1="20000:12000", mem=700, sec=500)}
RESETS = {
    "die 1 late":   dict(cycles=30000, late1=9000, mem=700, sec=700),
    "die 1":        dict(cycles=60000, reset1="12000:900", mem=700, sec=700, odd=30),
    "die 0":        dict(cycles=60000, reset0="12000:900", mem=700, sec=700, odd=30),
    "short":        dict(cycles=60000, reset1="12000:20", mem=700, sec=700),
    "at the start": dict(cycles=60000, reset1="3000:300", mem=700, sec=700),                                         # in the middle of the first hello
    "few":          dict(cycles=60000, reset1="12000:900", mem=50, sec=60, few=1),                                   # single packets: a bank or place that is off by one keeps them back
    "pair 0 away":  dict(cycles=90000, cut0="9000:45000", mem=300, sec=300, quiet=60000),                            # longer than GIVE_UP
    "pair 1 away":  dict(cycles=90000, cut1="9000:45000", mem=300, sec=300, quiet=60000),
    "both away":    dict(cycles=90000, cut0="9000:45000", cut1="9500:44000", mem=300, sec=300, quiet=60000),
    "busy ports":   dict(cycles=60000, reset1="12000:900", ack_lo=2000, ack_hi=9000, hot=2, mem=700, sec=300)}       # words of the die that was reset still wait in the ports
RATES = {
    "words 0":      dict(cycles=20000, sec=0, ack_first=1000),
    "words 1e-3":   dict(cycles=20000, sec=0, ack_first=1000, err=1e-3),
    "words 1e-2":   dict(cycles=20000, sec=0, ack_first=1000, err=1e-2),
    "small 0":      dict(cycles=20000, mem=0),
    "small 1e-3":   dict(cycles=20000, mem=0, err=1e-3),
    "small 1e-2":   dict(cycles=20000, mem=0, err=1e-2),
    "all 0":        dict(cycles=20000),
    "all 1e-3":     dict(cycles=20000, err=1e-3),
    "single":       dict(cycles=40000, mem=5, sec=5),                                                                # hardly any traffic: the shortest way
    "single 100":   dict(cycles=40000, mem=5, sec=5, lat=100)}
GROUPS = dict(traffic=TRAFFIC, errors=ERRORS, links=LINKS, resets=RESETS, rates=RATES)
TWO = {                                                                 # socket to socket
    "random":    dict(cycles=20000),
    "full":      dict(cycles=12000, mem=1000, sec=1000),
    "errors":    dict(cycles=20000, err=1e-2, trdy=100),
    "linkerror": dict(cycles=40000, le=12000, rt=6000, err=1e-3, mem=300, sec=300),
    "long wire": dict(cycles=12000, wire=900, lat=100),
    "reset":     dict(cycles=40000, reset1="15000:500", mem=300, sec=300)}


def seeds_of(args): return [s for a in args for s in (range(int(a.split("-")[0]), int(a.split("-")[-1]) + 1))] or range(1, 6)


def record(**r):
    if os.environ.get("RESULTS"):
        with open(os.environ["RESULTS"], "a") as f: f.write(json.dumps({**r, "date": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}) + "\n")


def show(j, keys): return " ".join(f"{k}={j[k]:.4g}" for k in keys if k in j and j[k])


def group(name, args):
    prog, bad = bridge_prog(), 0
    print(f"{name}: RTL {digest(bridge_files())}", flush=True)
    for run, opt in GROUPS[name].items():
        for seed in seeds_of(args):
            j = call(prog, seed=seed, **opt)
            bad += j["faults"] != 0
            record(bench="brg", group=name, run=run, seed=seed, **j)
            keys = [d + k for d in ("0to1_", "1to0_") for k in ("words_GBs", "small_GBs", "acks_per_ns")] + ["replays", "crc", "slips", "linkerrors", "retrains", "events", "answers", "reports0", "reports1", "doubt0", "doubt1"]
            if name == "rates": keys = [d + k for d in ("0to1_", "1to0_") for k in ("words_GBs", "small_GBs", "acks_per_ns", "word_ns_min", "word_ns", "small_ns_min", "small_ns", "ack_ns_min", "ack_ns", "most_words")] + ["replays", "crc"]
            print(("  ok " if not j["faults"] else "FAULT"), f"{run} seed {seed}: " + (f"{j['faults']} [{j['kinds'].strip()}] {j['first']} | " if j["faults"] else "") + show(j, keys), flush=True)
    print(f"{name}: {bad} runs with faults")
    return bad


def host(args):
    prog, bad = host_prog(), 0
    for run, opt in HOST.items():
        for seed in seeds_of(args):
            for die in (0, 1) if run == "long" else (seed & 1,):
                j = call(prog, seed=seed, die=die, **opt)
                bad += j["faults"] != 0
                record(bench="host", run=run, seed=seed, chip=die, **j)
                print(("  ok " if not j["faults"] else "FAULT"), f"{run} die {die} seed {seed}: " + (f"{j['faults']} [{j['kinds'].strip()}] {j['first']} | " if j["faults"] else "")
                      + show(j, ["writes", "reads", "not_allowed", "registers", "write_GBs", "read_GBs", "read_first_ns", "most_fields", "w_in_stop", "r_in_stop", "register_reads", "cuts"]), flush=True)
    print(f"host: {bad} runs with faults")
    return bad


def two(args):
    prog, bad = two_prog(), 0
    print(f"two: RTL {digest(sum(two_sources(), []))}", flush=True)
    for run, opt in TWO.items():
        for seed in seeds_of(args):
            j = call(prog, seed=seed, **opt)
            bad += j["faults"] != 0
            record(bench="two", run=run, seed=seed, **j)
            print(("  ok " if not j["faults"] else "FAULT"), f"{run} seed {seed}: " + (f"{j['faults']} [{j['kinds'].strip()}] {j['first']} | " if j["faults"] else "")
                  + show(j, ["0to1_words", "1to0_words", "0to1_small", "1to0_small", "acks", "local", "linkerrors", "retrains", "losses", "again", "word_ns_min", "word_ns", "small_ns_min", "small_ns", "ack_ns_min"]), flush=True)
    print(f"two: {bad} runs with faults")
    return bad


def one(args):
    p = subprocess.run([str(bridge_prog()), *args], text=True, capture_output=True)
    print(p.stdout + p.stderr)
    return p.returncode


if __name__ == "__main__":
    what, rest = sys.argv[1], sys.argv[2:]
    if what == "self": sys.exit(self_test(*rest))
    if what == "build": sys.exit(print(bridge_prog()))
    if what == "one": sys.exit(one(rest))
    if what == "host": sys.exit(host(rest))
    if what == "two": sys.exit(two(rest))
    if what == "check": sys.exit(look())
    sys.exit(group(what, rest))

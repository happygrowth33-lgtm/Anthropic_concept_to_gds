#!/usr/bin/env python3
"""Tries shell_test.c and run_shell.sh without a board. Exit code 0 only if everything behaved.

  test_board.py            the program against the model of the registers (xs_model.c), the script against a stand-in for the board (about a minute)
  test_board.py mutants    plants mistakes in copies of both and demands that they are found

Needs Linux, a C compiler, root and transparent huge pages (/sys/kernel/mm/transparent_hugepage/enabled: madvise or always), because the program really pins memory
and reads its physical addresses. No setting of the machine is changed. The stand-in board is a folder; `xmutil` is a small script that also
watches the one rule: the image is never taken out while the masters may be at work."""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
OURS, STARTER = "xs-shell", "k26-starter-kits"
SMALL = ["--thp", "--mb", "4", "--rounds", "2", "--stops", "20"]

XMUTIL = r"""#!/bin/bash
# stand-in: $W = folder of this trial
fwname=$SYS/proc/device-tree/fpga-full/firmware-name
echo "xmutil $*" >>"$W/events"
case $1 in
unloadapp)
    [ -e "$W/at_work" ] && echo "VIOLATION: taken out while the masters may be at work" >>"$W/events"
    : >"$fwname"; echo unknown >"$SYS/sys/class/fpga_manager/fpga0/state"; rm -rf "$SYS/sys/bus/platform/devices/"* ;;
loadapp)
    [ -s "$fwname" ] && { echo "VIOLATION: loaded over another image" >>"$W/events"; exit 1; }
    [ "$2" = xs-shell ] && [ -e "$W/no_load" ] && exit 1
    [ "$2" = xs-shell ] && ! [ -s "$SYS/lib/firmware/xilinx/xs-shell/xs-shell.bit.bin" -a -s "$SYS/lib/firmware/xilinx/xs-shell/xs-shell.dtbo" ] && exit 1
    printf '%s.bit.bin\0' "$2" >"$fwname"; echo operating >"$SYS/sys/class/fpga_manager/fpga0/state"
    if [ "$2" = xs-shell ] && ! [ -e "$W/no_clock" ]; then
        mkdir -p "$SYS/sys/bus/platform/devices/amba:xs_clock"; cat "$W/rate" >"$SYS/sys/bus/platform/devices/amba:xs_clock/set_rate"
    fi ;;
esac
"""
# stand-in for the program where the script alone is tried: `first` and `quiesce` hold what it has to do
PROGRAM = r"""#!/bin/bash
echo "program $*" >>"$W/events"
case "$*" in
*--quiesce*) q=$(cat "$W/quiesce"); [ "$q" = 0 ] && rm -f "$W/at_work"; exit "$q" ;;
esac
touch "$W/at_work"
do=$(cat "$W/first")
case "$*" in *--verify*) [ -e "$W/verify" ] && do=$(cat "$W/verify") ;; esac
case $do in
die) kill -9 $$ ;;
wait) trap 'rm -f "$W/at_work"; exit 1' INT TERM; touch "$W/running"; for ((i = 0; i < 400; i++)); do sleep 0.05; done ;;
3) exit 3 ;;
*) rm -f "$W/at_work"; exit "$do" ;;
esac
"""


def program(board, tmp, san=False):
    exe = tmp / "model"
    subprocess.run(["cc", "-O2", *(["-Wall", "-Wextra", "-Werror"] if board == HERE else ["-w"]), "-DXS_MODEL", *(["-fsanitize=undefined", "-fno-sanitize-recover"] if san else []), "-I", board, "-o", exe,
                    board / "shell_test.c", board / "xs_model.c"], check=True)
    return exe


def try_program(board, tmp):
    bad = []
    exe = program(board, tmp, san=True)

    def call(want, text, *args, fault=""):
        r = subprocess.run([exe, *args], capture_output=True, text=True, timeout=300, env=os.environ | {"XS_FAULT": fault})
        last = (r.stdout.strip().splitlines() or [""])[-1]
        ok = r.returncode == want and last.startswith("PASS " if want == 0 else "FAIL ") and text in r.stdout
        if not ok: bad.append(f"program {' '.join(args)} fault '{fault}': code {r.returncode}, not {want}; {last} {r.stderr[:300]}")
    call(0, "no half burst", *SMALL)
    call(0, "nothing is under way", "--quiesce")
    call(2, "hugetlbfs", "--keep", str(tmp / "no_hugetlbfs"), "--mb", "4")
    for fault, code, text in (("flip", 1, "byte"), ("hang", 3, "NOT QUIET"), ("error", 1, "error 0x1"), ("clock", 2, "100.0"), ("image", 2, "not our image"), ("late", 1, "stop"),
                              ("edge", 1, "whole number of bursts"), ("stray", 1, "byte -1"), ("nocache", 1, "round 0")):
        call(code, text, *SMALL, fault=fault)
    for sig, code in ((signal.SIGTERM, 1), (signal.SIGINT, 1), (signal.SIGKILL, -9)):       # ended from outside in the middle of its work: the pin is given back
        p = subprocess.Popen([exe, "--thp", "--mb", "4", "--rounds", "100000"], stdout=subprocess.PIPE, text=True)
        while "memory:" not in p.stdout.readline(): pass
        kids = Path(f"/proc/{p.pid}/task/{p.pid}/children").read_text().split()
        time.sleep(.5)
        p.send_signal(sig)
        out = p.communicate(timeout=60)[0]
        if p.returncode != code: bad.append(f"{sig.name}: code {p.returncode}, not {code}: {out[-200:]}")
        if len(kids) != 1: bad.append(f"{sig.name}: {len(kids)} guards")
        for _ in range(100):
            if not any(Path(f"/proc/{k}").exists() and "Z" not in Path(f"/proc/{k}/stat").read_text().split()[2] for k in kids): break
            time.sleep(.05)
        else: bad.append(f"{sig.name}: the guard does not go away")
    return bad


class Board:
    """A folder that looks to run_shell.sh like the board."""
    def __init__(self, board, tmp, name, first="0", quiesce="0", rate="50000000", starter=STARTER, **files):
        w = self.w = tmp / name
        s = self.s = w / "sys"
        for d in ("proc/device-tree/fpga-full", "proc/sys/vm", "sys/class/fpga_manager/fpga0", "sys/bus/platform/devices", "lib/firmware/xilinx", "dev/hugepages"): (s / d).mkdir(parents=True)
        (s / "proc/device-tree/fpga-full/firmware-name").write_bytes(starter.encode() + b".bit.bin\0")
        (s / "sys/class/fpga_manager/fpga0/state").write_text("operating\n")
        (s / "proc/sys/vm/nr_hugepages").write_text("3\n")
        (w / "events").write_text("")
        for n, t in dict(first=first, quiesce=quiesce, rate=rate, **files).items(): (w / n).write_text(t)
        p = self.p = w / "package"
        b = w / "bin"
        p.mkdir(), b.mkdir()
        for f in ("run_shell.sh", "shell.json", "shell_test.c", "xs_regs.h"): shutil.copy(board / f, p)
        for f in ("bit.bin", "dtbo"): (p / f"{OURS}.{f}").write_text("x")
        for path, text in ((b / "xmutil", XMUTIL), (p / "shell_test", PROGRAM)):
            path.write_text(text)
            path.chmod(0o755)
        (b / "cat").write_text('#!/bin/bash\ncase "$1" in */nr_hugepages) [ -e "$W/few" ] && { echo 3; exit; } ;; esac\nexec /bin/cat "$@"\n')
        (b / "cat").chmod(0o755)
        self.env = os.environ | dict(W=str(w), SYS=str(s), PATH=f"{b}:{os.environ['PATH']}", LOCK=str(w / "lock"))

    def start(self, *args, **env): return subprocess.Popen([self.p / "run_shell.sh", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=self.env | env)
    def events(self): return (self.w / "events").read_text().splitlines()
    def loaded(self): return (self.s / "proc/device-tree/fpga-full/firmware-name").read_text().strip("\0")


def try_script(board, tmp, model):
    bad = []

    def scene(name, code, ours_stays=False, args=(), env=None, signal_when_running=None, check=None, before=None, **kw):
        b = Board(board, tmp, name.replace(" ", "_"), **kw)
        if before: before(b)
        p = b.start(*args, **(env or {}))
        if signal_when_running:
            for _ in range(400):
                if (b.w / "running").exists(): break
                time.sleep(.05)
            p.send_signal(signal_when_running)
        try: out = p.communicate(timeout=120)[0]
        except subprocess.TimeoutExpired:
            p.terminate()
            out = p.communicate()[0]
            bad.append(f"{name}: does not end")
        ev, say = b.events(), lambda t: bad.append(f"{name}: {t}; events {b.events()}; output {out[-500:]!r}")
        last = (out.strip().splitlines() or [""])[-1]
        if p.returncode != code or not last.startswith("PASS run_shell" if code == 0 else "FAIL run_shell"): say(f"code {p.returncode}, not {code}, last line {last!r}")
        if any("VIOLATION" in e for e in ev): say("rule broken")
        if ours_stays:
            if b.loaded() != f"{OURS}.bit.bin": say("the image was taken out")
        else:
            if b.loaded() != kw.get("starter", STARTER) + ".bit.bin": say(f"{b.loaded()!r} is loaded at the end")
            if (b.s / f"lib/firmware/xilinx/{OURS}").exists() != (before is not None and code == 2 and "exists" in name): say("the package folder")
            if (b.s / "proc/sys/vm/nr_hugepages").read_text().strip() != "3": say("huge pages not given back")
        if check: check(b, ev, out, say)
        return b

    def untouched(b, ev, out, say):
        if ev: say("something was done")
    def no_register(b, ev, out, say):
        if any(e.startswith("program") for e in ev): say("the registers were touched")
    def reloads(b, ev, out, say):
        if sum(e == f"xmutil loadapp {OURS}" for e in ev) != 4 or sum("--verify" in e for e in ev) != 3: say("number of loads")
        for i, e in enumerate(ev):                          # before the image goes out, the last word of the program was "quiet"
            if e == "xmutil unloadapp 0" and i and "--quiesce" not in ev[i - 1]: say(f"event {i}: taken out without asking")
    def quiet_last(b, ev, out, say):
        if "program --quiesce" not in ev or ev.index("program --quiesce") > max(i for i, e in enumerate(ev) if e == "xmutil unloadapp 0"): say("not asked before taking out")

    scene("all well", 0, check=quiet_last)
    scene("test fails", 1, first="1", check=quiet_last)
    scene("program killed in a run", 137, first="die", check=quiet_last)
    scene("never quiet", 3, ours_stays=True, first="3")
    scene("killed and never quiet", 3, ours_stays=True, first="die", quiesce="3")
    scene("fails and quiesce cannot tell", 3, ours_stays=True, first="1", quiesce="2")
    scene("clock off", 2, no_clock="", check=no_register)
    scene("clock at 100 MHz", 0, rate="99999999")
    scene("another image at the start", 2, starter="somebody-elses", check=untouched)
    scene("our image does not load", 2, no_load="", check=no_register)
    scene("too few huge pages", 2, few="", check=untouched)
    scene("package folder exists", 2, before=lambda b: (b.s / f"lib/firmware/xilinx/{OURS}").mkdir(), check=untouched)
    scene("no image file", 2, before=lambda b: (b.p / f"{OURS}.bit.bin").unlink(), check=untouched)
    scene("SIGTERM in a run", 143, first="wait", signal_when_running=signal.SIGTERM, check=quiet_last, env=dict(LIMIT_S="5"))
    scene("time limit", 124, first="wait", env=dict(LIMIT_S="2"), check=quiet_last)
    scene("three loads", 0, env=dict(RELOADS="3"), check=reloads)
    scene("memory lost by a load", 1, env=dict(RELOADS="3"), verify="1", check=quiet_last)
    b = Board(board, tmp, "two_at_once", first="wait")
    one = b.start(LIMIT_S="4")
    while not (b.w / "running").exists() and one.poll() is None: time.sleep(.05)
    two = b.start()
    out = two.communicate(timeout=60)[0]
    if two.returncode != 2 or "another run" not in out: bad.append(f"two at once: {two.returncode} {out}")
    one.communicate(timeout=60)
    # the real program, built with the model, under the real script
    scene("program and script together", 0, args=SMALL, before=lambda b: shutil.copy(model, b.p / "shell_test"), check=lambda b, ev, out, say: "PASS shell_test" in out or say("no PASS of the program"))
    return bad


PROGRAM_MUTANTS = {
    "no_clean_before_check": ("        sync_range(0, size);\n        run(\"check\"", "        run(\"check\""),
    "no_invalidate_after_fill": ("        cw = rd(XS_CRC_WR);\n        sync_range(dst0, size);\n", "        cw = rd(XS_CRC_WR);\n"),
    "stop_not_awaited": ("if ((s & (XS_BUSY | XS_QUIET)) == XS_QUIET) return 0;", "return 0;"),
    "errors_ignored": ("if (rd(XS_ERROR) || (s & ~XS_MISMATCH) != (XS_DONE | XS_QUIET)) DIE(\"%s: status", "if (0) DIE(\"%s: status"),
    "clock_not_judged": ("if (f < mhz * 0.97 || f > mhz * 1.03)", "if (0)"),
    "no_guard": ("    start_guard();\n", ""),
}
SCRIPT_MUTANTS = {
    "quiet_not_asked": ("    if ! quiet; then\n", "    if false; then\n"),
    "code_3_forgotten": ("touch=1\nprogram \"$@\"\nrc=$?\n[ \"$rc\" = 3 ] && safe=0\n", "touch=1\nprogram \"$@\"\nrc=$?\n"),
    "clock_not_checked": ("wait_for \"$APP.bit.bin\" && clock_on", "wait_for \"$APP.bit.bin\""),
    "starter_forgotten": ("if [ -z \"$(loaded)\" ]; then xmutil loadapp \"$STARTER\"; fi", ":"),
    "pages_kept": ("echo \"$pages_before\" >\"$NR\"; fi", ":; fi"),
    "reload_without_asking": ("        quiet || { safe=0; exit 3; }\n", ""),
    "no_trap_for_signals": ("trap 'exit 143' TERM\n", "trap '' TERM\n"),
}


def main():
    t0, what = time.time(), sys.argv[1] if len(sys.argv) > 1 else "all"
    with tempfile.TemporaryDirectory(prefix="xs_board_") as t:
        t = Path(t)
        if what == "all":
            bad = try_program(HERE, t) + try_script(HERE, t, program(HERE, t))
            for x in bad: print(x)
            ok = not bad
        elif what == "mutants":
            ok = True
            for file, group in (("shell_test.c", PROGRAM_MUTANTS), ("run_shell.sh", SCRIPT_MUTANTS)):
                for name, (old, new) in group.items():
                    d = t / name
                    d.mkdir()
                    for f in ("run_shell.sh", "shell.json", "shell_test.c", "xs_regs.h", "xs_model.c"): shutil.copy(HERE / f, d)
                    text = (d / file).read_text()
                    if text.count(old) != 1: sys.exit(f"{name}: the text to change stands {text.count(old)} times in {file}")
                    (d / file).write_text(text.replace(old, new))
                    bad = try_program(d, d) if file == "shell_test.c" else try_script(d, d, program(d, d))
                    print(f"{'found' if bad else 'MISSED'} {name}: {bad[0][:110] if bad else ''}", flush=True)
                    ok &= bool(bad)
        else: sys.exit(__doc__)
    print(f"{'PASS' if ok else 'FAIL'} test_board {what}, {time.time() - t0:.0f} s")
    sys.exit(0 if ok else 1)


if __name__ == "__main__": main()

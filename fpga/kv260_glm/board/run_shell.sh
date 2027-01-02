#!/bin/bash
# run_shell.sh: loads the trial image of the shell, tries the way to the board's memory, and puts the starter image back.
#
#   sudo ./run_shell.sh [options of shell_test]; echo "exit code $?"        for example --mb 64 --stops 200
#
# Everything lies in the folder of this script: xs-shell.bit.bin, xs-shell.dtbo, shell.json, shell_test.c, xs_regs.h.
# The last line is PASS or FAIL. Exit code: 0 pass, 1 fail, 2 could not begin, 3 the image was left in place because its masters are not quiet,
# 129, 130, 143 ended by a signal. Everything that is printed also goes into a log file beside this script, up to the last line with the exit code, also
# when the terminal is lost or Ctrl-C ends a `| tee` behind this script (which would also hide the exit code; it is not needed).
#
# Settings in the environment:
#   RELOADS=<n>   after the test: a pattern stays in memory while the image is taken out and loaded n times (default 0)
#   PAGES=<n>     huge pages of 2 MiB to reserve (default: what --mb needs). Given back at the end.
#   LIMIT_S=<n>   seconds for one call of the program (default 3600; the program is asked to end, never killed)
#   LOG=<file>    the log (default: run_shell_<date>_<process>.log beside this script)
#   SYS=<folder>  a stand-in for / , for trying this script without a board (test_board.py)
#
# The one rule that matters: the image is NEVER taken out while the logic may still have an access to memory under way. Every way out of this script
# goes through leave(), and leave() asks "shell_test --quiesce" first. If that fails, the image stays, and only a restart of the board helps.
# shellcheck disable=SC2317,SC2015          # leave() and what it calls run from a trap
set -u
set -o pipefail
APP=xs-shell
STARTER=k26-starter-kits
SYS=${SYS:-}
RELOADS=${RELOADS:-0}
LIMIT_S=${LIMIT_S:-3600}
HERE=$(cd "$(dirname "$0")" && pwd) || exit 2
FW=$SYS/lib/firmware/xilinx/$APP
REGION=$SYS/proc/device-tree/fpga-full/firmware-name
STATE=$SYS/sys/class/fpga_manager/fpga0/state
NR=$SYS/proc/sys/vm/nr_hugepages
HUGE=$SYS/dev/hugepages
KEEP=$HUGE/xs_shell_keep
PROG=$HERE/shell_test

say() { echo "run_shell: $*"; }
refuse() { say "$*"; echo "FAIL run_shell: nothing was changed"; exit 2; }
loaded() { if [ -r "$REGION" ]; then tr -d '\000' <"$REGION"; fi; }     # file name of the image that the kernel has loaded, empty if none
operating() { grep -qx operating "$STATE" 2>/dev/null; }
wait_for() {                                                            # wait_for <file name or nothing>, at most 20 s
    local i
    for ((i = 0; i < 80; i++)); do
        if [ "$(loaded)" = "$1" ] && { [ -z "$1" ] || operating; }; then return 0; fi
        sleep 0.25
    done
    say "expected '$1' to be loaded, found '$(loaded)'"
    return 1
}
# The program runs in the background, so that a signal to the script alone is acted on at once and not when the program ends. (INT is switched off for a
# background process of a script, so it is asked to end with TERM.) The handler only passes the signal on. It must not use `wait`: bash 5.2 then waited for
# ever in some runs, when the program had ended by itself in the same moment.
sig="" pid="" running=0
program() {
    local rc
    pid="" running=1
    timeout --foreground -s TERM "$LIMIT_S" "$PROG" "$@" &
    pid=$!
    [ -z "$sig" ] || kill -TERM "$pid" 2>/dev/null                      # the signal came before the process had a number
    while kill -0 "$pid" 2>/dev/null; do sleep 0.2; done
    wait "$pid"
    rc=$?
    running=0
    [ "$rc" != 3 ] || safe=0
    if [ -n "$sig" ]; then say "ended by a signal"; out "$sig"; fi
    return $rc
}
xm() {                                                                  # xmutil: a signal never ends it half way; it is acted on afterwards
    local p rc
    pid="" running=1
    (trap '' INT TERM HUP; exec xmutil "$@" 9>&-) &
    p=$!
    while kill -0 "$p" 2>/dev/null; do sleep 0.1; done
    wait "$p"
    rc=$?
    running=0
    if [ -n "$sig" ]; then say "ended by a signal"; out "$sig"; fi
    return $rc
}
signalled() {                                                           # while program() or xm() runs: the program is asked to end, and they go on to out()
    sig=$1
    if [ "$running" = 0 ]; then out "$sig"; fi
    [ -z "$pid" ] || kill -TERM "$pid" 2>/dev/null
}
out() { trap '' INT TERM HUP; exit "$1"; }                              # every way to leave(): from here on a signal cannot cut it short

clock_on() {                                                            # a register access without a clock can stop the whole board
    local f r i
    for ((i = 0; i < 20; i++)); do
        for f in "$SYS"/sys/bus/platform/devices/*xs_clock*/set_rate; do
            if [ -r "$f" ]; then                                        # the driver shows this file only after it has switched the clock on
                r=$(cat "$f")
                if [ "$r" -ge 48500000 ] && [ "$r" -le 51500000 ]; then say "clock of the logic: $r Hz"; return 0; fi
                say "clock of the logic: $r Hz, asking for 50 MHz"
                echo 50000000 >"$f"
            fi
        done
        sleep 0.25
    done
    say "the clock of the logic could not be confirmed at 50 MHz (driver xlnx,fclk missing?); the registers are not touched"
    return 1
}
load_ours() {
    xm loadapp "$APP" || say "xmutil loadapp $APP says: failed"
    wait_for "$APP.bit.bin" && clock_on
}
put_starter_back() {
    if [ "$(loaded)" = "$APP.bit.bin" ]; then xm unloadapp 0; wait_for "" || return 1; fi
    if [ -z "$(loaded)" ]; then xm loadapp "$STARTER"; fi
    wait_for "$STARTER.bit.bin"
}

installed=0 pages_before="" safe=1 touch=0
quiet() {                                                               # 0: our image is not there, or its masters have stopped
    [ "$(loaded)" = "$APP.bit.bin" ] || return 0
    [ "$safe" = 1 ] || return 1
    [ "$touch" = 1 ] || return 0                                        # its registers were never written: after loading, nothing runs
    "$PROG" --quiesce >/dev/null
}
leave() {
    local rc=$1
    trap '' INT TERM HUP PIPE                                           # PIPE: nobody may listen to this script any more, it must come to its end all the same
    trap - EXIT
    sig=""
    if ! quiet; then
        say "THE MASTERS ARE NOT QUIET. The image stays loaded. Restart the board before anything else is loaded."
        last 3 "FAIL run_shell: image left in place (code 3)"
    fi
    if ! put_starter_back; then
        say "the starter image did not come back; look at 'xmutil listapps' and dmesg"
        rc=1
    else say "starter image is back"; fi
    rm -f "$KEEP"
    if [ "$installed" = 1 ] && [ "$(loaded)" != "$APP.bit.bin" ]; then
        rm -f "$FW/$APP.bit.bin" "$FW/$APP.dtbo" "$FW/shell.json"
        [ ! -d "$FW" ] || rmdir "$FW" || rc=1
    fi
    if [ -n "$pages_before" ]; then echo "$pages_before" >"$NR"; fi
    if [ "$rc" = 0 ]; then last 0 "PASS run_shell"; else last "$rc" "FAIL run_shell: see above (code $rc)"; fi
}
last() {                                                                # the last line; then the log gets its time to take everything
    local i
    echo "$2"
    exec >/dev/null 2>&1
    for ((i = 0; i < 50; i++)); do kill -0 "$logger" 2>/dev/null || break; sleep 0.1; done
    exit "$1"
}

# ------------------------------------------------------------ before anything is changed
[ -n "$SYS" ] || [ "$(id -u)" = 0 ] || refuse "run it with sudo"
command -v xmutil >/dev/null || refuse "no xmutil: is this a Kria board?"
for f in "$APP.bit.bin" "$APP.dtbo" shell.json; do [ -s "$HERE/$f" ] || refuse "$f is missing beside this script"; done
if [ ! -x "$PROG" ] || [ "$HERE/shell_test.c" -nt "$PROG" ]; then
    cc -O2 -Wall -o "$PROG" "$HERE/shell_test.c" || refuse "shell_test.c does not compile"
fi
exec 9>"${LOCK:-/run/lock/$APP.lock}" || refuse "no lock file"
flock -n 9 || refuse "another run is under way"
[ "$(loaded)" = "$STARTER.bit.bin" ] && operating || refuse "expected the starter image $STARTER, found '$(loaded)'"
[ ! -e "$FW" ] || refuse "$FW exists already; remove it if it is left from an earlier run"

mb=128 thp=0 prev=""
for a in "$@"; do
    [ "$prev" = --mb ] && mb=$a
    [ "$a" = --thp ] && thp=1
    prev=$a
done
case $mb in '' | *[!0-9]*) refuse "--mb needs a number" ;; esac
PAGES=${PAGES:-$((mb + (RELOADS > 0 ? mb / 2 : 0)))}

# The log: a tee of our own that no signal of the terminal ends and that goes on writing the file when nobody reads its output any more (-p).
LOG=${LOG:-$HERE/run_shell_$(date +%Y%m%d_%H%M%S)_$$.log}
: >"$LOG" || refuse "cannot write the log $LOG"
exec > >(trap '' INT TERM HUP PIPE; exec tee -i -p "$LOG" 9>&-) 2>&1
logger=$!
trap '' PIPE
trap 'leave $?' EXIT
trap 'signalled 130' INT
trap 'signalled 143' TERM
trap 'signalled 129' HUP
say "log: $LOG"

# ------------------------------------------------------------ memory first: with the time since the start of the board, pieces of 2 MiB become rare
if [ "$thp" = 0 ] || [ "$RELOADS" -gt 0 ]; then
    pages_before=$(cat "$NR")
    echo $((pages_before + PAGES)) >"$NR"
    got=$(($(cat "$NR") - pages_before))
    say "huge pages: $PAGES wanted, $got received"
    if [ "$got" -lt "$PAGES" ]; then say "too few. Restart the board and run this first, or take a smaller --mb, or --thp"; out 2; fi
fi

# ------------------------------------------------------------ the image
installed=1                                                             # before the folder is there: a signal between the two must not leave it behind
mkdir -p "$FW" && cp "$HERE/$APP.bit.bin" "$HERE/$APP.dtbo" "$HERE/shell.json" "$FW/" || out 2
xm unloadapp 0
wait_for "" || out 2
load_ours || out 2
say "loaded: $(loaded), $(cat "$STATE")"

touch=1
program "$@"
rc=$?
[ "$rc" = 0 ] || out "$rc"

# ------------------------------------------------------------ does memory keep its contents while another image is loaded?
if [ "$RELOADS" -gt 0 ]; then
    program --mb "$mb" --keep "$KEEP"
    rc=$?
    [ "$rc" = 0 ] || out "$rc"
    for ((i = 1; i <= RELOADS; i++)); do
        quiet || { safe=0; out 3; }
        touch=0
        xm unloadapp 0
        wait_for "" || out 1
        load_ours || out 1
        touch=1
        program --mb "$mb" --keep "$KEEP" --verify
        rc=$?
        [ "$rc" = 0 ] || { say "after loading the image again, number $i"; out "$rc"; }
    done
    say "memory kept its contents over $RELOADS loads"
fi
out 0

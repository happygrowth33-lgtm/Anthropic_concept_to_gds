#!/bin/bash
# measure_board.sh: what the board and the SSD can do, before any bitstream exists.
#
#   sudo ./measure_board.sh <disk> [minutes] | tee measure.txt
#
#   <disk>     the SSD as a whole, best by its stable name: /dev/disk/by-id/usb-...  (not a partition)
#   [minutes]  length of the long read at the end, default 0 (left out); 120 shows heat and USB resets
#
# It only READS: the disk is opened read-only, nothing is mounted, formatted, loaded or changed.
# The serial number of the disk is not printed. Every result line starts with "RESULT" and can be read by a program.
#
#   MB=<n>     megabytes per read test, default 4096. MB=64 with a file in place of <disk> tries the script itself.
#   LONG_SEC=<n> length of the long read in seconds in place of [minutes], for a trial.
set -u
DEV=${1:-}
LONG_MIN=${2:-0}
MB=${MB:-4096}
if [ -z "$DEV" ] || { [ ! -b "$DEV" ] && [ ! -f "$DEV" ]; }; then
    echo "usage: sudo $0 <disk> [minutes]     for example /dev/disk/by-id/usb-...; the disks of this machine:" >&2
    lsblk -d -o NAME,SIZE,TRAN,MODEL 2>/dev/null >&2
    exit 2
fi
REAL=$(readlink -f "$DEV")
NAME=$(basename "$REAL")
have() { command -v "$1" >/dev/null 2>&1; }
section() { echo; echo "=== $1"; }
now() { date +%s.%N; }

if [ -b "$REAL" ]; then SIZE=$(blockdev --getsize64 "$REAL" 2>/dev/null || cat "/sys/class/block/$NAME/size" | awk '{print $1*512}')
else SIZE=$(stat -c %s "$REAL"); fi
if [ "$SIZE" -lt $((MB * 1048576 * 2)) ]; then echo "the disk has $SIZE bytes, too few for read tests of $MB MB; set MB lower" >&2; exit 2; fi

section "system"
date -u +"RESULT date_utc %Y-%m-%dT%H:%MZ"
uname -srm
[ -r /etc/os-release ] && . /etc/os-release && echo "RESULT system ${PRETTY_NAME:-unknown}"
echo "RESULT kernel $(uname -r)"
echo "RESULT processors $(nproc)"
awk '/MemTotal|MemAvailable|CmaTotal|CmaFree|HugePages_Total|Hugepagesize/ {print "RESULT " $1 " " $2 " " $3}' /proc/meminfo
echo "kernel command line: $(cat /proc/cmdline)"
for k in CONFIG_UIO CONFIG_UIO_PDRV_GENIRQ CONFIG_CMA_SIZE_MBYTES CONFIG_USB_UAS CONFIG_STRICT_DEVMEM CONFIG_IO_URING CONFIG_DMA_CMA; do
    if [ -r /proc/config.gz ]; then v=$(zcat /proc/config.gz | grep -E "^$k=" || echo "$k is not set")
    elif [ -r "/boot/config-$(uname -r)" ]; then v=$(grep -E "^$k=" "/boot/config-$(uname -r)" || echo "$k is not set")
    else v="$k unknown (no kernel config to read)"; fi
    echo "RESULT config $v"
done
echo "RESULT compiler $( (cc --version 2>/dev/null || echo none) | head -1)"
echo "RESULT python $( (python3 --version 2>&1 || echo none) | head -1), numpy $(python3 -c 'import numpy; print(numpy.__version__)' 2>/dev/null || echo none)"
ls /sys/class/fpga_manager 2>/dev/null | sed 's/^/fpga manager: /'
ls -d /dev/uio* /dev/udmabuf* /dev/u-dma-buf* 2>/dev/null | sed 's/^/device: /'
if have xmutil; then echo "--- xmutil listapps"; xmutil listapps 2>&1 | head -20; fi
if have fpgautil; then echo "fpgautil is installed"; fi

section "USB and the disk"
have lsusb && { lsusb 2>/dev/null | sed -E 's/(Serial|iSerial).*//' ; echo "--- tree"; lsusb -t 2>/dev/null; }
if [ -b "$REAL" ]; then
    lsblk -d -o NAME,SIZE,TRAN,MODEL,ROTA,PHY-SEC,LOG-SEC "$REAL" 2>/dev/null
    echo "RESULT disk_bytes $SIZE"
    for f in max_sectors_kb max_hw_sectors_kb read_ahead_kb nr_requests scheduler; do
        [ -r "/sys/block/$NAME/queue/$f" ] && echo "RESULT queue_$f $(cat "/sys/block/$NAME/queue/$f")"
    done
    # walk up from the disk to the USB device: negotiated speed (480, 5000, 10000 Mbit/s) and the driver (uas or usb-storage)
    p=$(readlink -f "/sys/block/$NAME/device")
    while [ -n "$p" ] && [ "$p" != "/" ]; do
        [ -r "$p/speed" ] && { echo "RESULT usb_speed_mbit $(cat "$p/speed")"; echo "RESULT usb_ids $(cat "$p/idVendor" 2>/dev/null):$(cat "$p/idProduct" 2>/dev/null) $(cat "$p/product" 2>/dev/null)"; break; }
        [ -L "$p/driver" ] && echo "RESULT driver $(basename "$(readlink -f "$p/driver")")"
        p=$(dirname "$p")
    done
else
    echo "RESULT disk_bytes $SIZE (a file, not a disk: trial of the script)"
fi

# one read of MB megabytes with the given block size from the given offset (in MiB); prints MB/s. O_DIRECT, so the page cache of Linux plays no part
read_once() {   # block size in MiB, offset in MiB, megabytes
    local bs=$1 off=$2 mb=$3 t0 t1
    t0=$(now)
    dd if="$REAL" of=/dev/null bs="${bs}M" skip=$((off / bs)) count=$((mb / bs)) iflag=direct status=none 2>/dev/null || { echo "failed"; return; }
    t1=$(now)
    awk -v a="$t0" -v b="$t1" -v mb="$mb" 'BEGIN {printf "%.1f", mb / (b - a)}'
}
SIZE_MB=$((SIZE / 1048576))

section "sequential reads, $MB MB each, at the start, the middle and near the end"
for bs in 1 4 16; do
    for where in 0 $((SIZE_MB / 2)) $((SIZE_MB * 9 / 10 - MB)); do
        [ "$where" -lt 0 ] && where=0
        echo "RESULT seq_mb_s block=${bs}M offset_mb=$where $(read_once "$bs" "$where" "$MB")"
    done
done

section "four readers at the same time (does the disk take several commands at once?)"
t0=$(now)
for i in 0 1 2 3; do
    dd if="$REAL" of=/dev/null bs=4M skip=$(( (SIZE_MB / 5) * (i + 1) / 4 )) count=$((MB / 16)) iflag=direct status=none 2>/dev/null &
done
wait
t1=$(now)
echo "RESULT par4_mb_s $(awk -v a="$t0" -v b="$t1" -v mb="$((MB / 16 * 4 * 4))" 'BEGIN {printf "%.1f", mb / (b - a)}')"

section "64 pieces of 16 MiB at scattered places (one expert of the model is about 14 MB in one piece)"
t0=$(now)
n=0
for i in $(seq 1 64); do
    off=$(( (i * 7919 * 16) % (SIZE_MB - 16) / 16 ))            # fixed scattered places, the same in every run
    dd if="$REAL" of=/dev/null bs=16M skip="$off" count=1 iflag=direct status=none 2>/dev/null && n=$((n + 1))
done
t1=$(now)
echo "RESULT scattered_mb_s $(awk -v a="$t0" -v b="$t1" -v mb="$((n * 16))" 'BEGIN {printf "%.1f", mb / (b - a)}') pieces_read=$n"

section "memory and processor, for the part of the model that stays in software"
t0=$(now); dd if=/dev/zero of=/dev/null bs=4M count=1024 status=none; t1=$(now)
echo "RESULT memory_copy_mb_s $(awk -v a="$t0" -v b="$t1" 'BEGIN {printf "%.0f", 4096 / (b - a)}')"
python3 - <<'EOF' 2>/dev/null || echo "RESULT matmul_gflops unknown (python3 with numpy is not installed)"
import time, numpy as np
a = np.random.rand(1024, 4096).astype(np.float32); b = np.random.rand(4096, 1024).astype(np.float32)
a @ b; t = time.time(); n = 0
while time.time() - t < 3: a @ b; n += 1
print(f"RESULT matmul_gflops {2 * 1024 * 4096 * 1024 * n / (time.time() - t) / 1e9:.1f}")
EOF

if [ "$LONG_MIN" -gt 0 ] || [ -n "${LONG_SEC:-}" ]; then
    CHUNK=20480                                                 # 20 GiB per line; at 0.35 GB/s about a minute
    [ "$SIZE_MB" -lt $((CHUNK * 2)) ] && CHUNK=$((MB / 4 * 4))
    section "long read: ${LONG_SEC:-$((LONG_MIN * 60))} s, one line per $CHUNK MB"
    end=$(( $(date +%s) + ${LONG_SEC:-$((LONG_MIN * 60))} )); off=0; step=0
    while [ "$(date +%s)" -lt "$end" ]; do
        [ $((off + CHUNK)) -gt "$SIZE_MB" ] && off=0
        r=$(read_once 4 "$off" "$CHUNK")
        step=$((step + 1))
        temp=$(cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo unknown)
        echo "RESULT long_mb_s step=$step at_s=$(( $(date +%s) - end + ${LONG_SEC:-$((LONG_MIN * 60))} )) offset_mb=$off rate=$r board_temp_millic=$temp"
        off=$((off + CHUNK))
    done
fi

section "messages of the kernel about USB and the disk (the last 40 that match)"
(dmesg 2>/dev/null || journalctl -k -b --no-pager 2>/dev/null) | grep -i -E "usb|uas|xhci|scsi|I/O error| sd[a-z]+[]: ]" | sed -E 's/(SerialNumber|serial)[:=] *[^ ]+/\1: (not shown)/I' | tail -40
echo
echo "RESULT done"

#!/bin/bash
# Runs a Python script of this folder with the KLayout module of the kit's container (own share of the processors): c.sh build.py [...]; says at the end how much memory it needed
S=$S; M=${MEM:-1000m}
exec docker run --rm --name die_$$ --cpus 1 --cpu-shares 4096 -m $M --memory-swap $M -v "$S/lay:$S/lay" -w "lay/die" -e PYTHONDONTWRITEBYTECODE=1 -e EARLY openroad/orfs:latest \
  sh -c '/opt/orfs-python/bin/python3 "$@"; r=$?; m=$(cat /sys/fs/cgroup/memory.peak /sys/fs/cgroup/memory/memory.max_usage_in_bytes 2>/dev/null | head -1); echo "peak memory $((${m:-0} / 1048576)) MB" >&2; exit $r' sh "$@"

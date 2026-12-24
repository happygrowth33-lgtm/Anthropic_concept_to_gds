#!/bin/bash
# Rule check of a finished ASAP7 run; GT3 and GT2N have no open deck.
#   flow/drc.sh <block> <clock ps> [jobs, default one per processor]
# Writes <run>/drc.json, and drc_devices.lyrdb and drc_metals.lyrdb, which open in
# KLayout next to the GDS. Allow 20 minutes on 4 processors for 85 x 85 um.
set -euo pipefail
block=$1 ps=$2
root=$(cd "$(dirname "$0")/.." && pwd)
work=${FLOW_ROOT:-$root/build/flow}/${block}_asap7_${ps}
docker run --rm -v "$root:/proj:ro" -v "$work:/work" "${ORFS_IMAGE:-openroad/orfs:latest}" /opt/orfs-python/bin/python3 \
  /proj/flow/drc_asap7.py "/work/results/asap7/$block/base/6_final.gds" /work/drc.json "${3:-$(nproc)}"

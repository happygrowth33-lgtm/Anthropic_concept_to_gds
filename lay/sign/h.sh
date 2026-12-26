#!/bin/bash
# h.sh <command ...>: a short run of my own with the host's programs (python with klayout, compiler) but with the processor share of a layout job;
# reads everything of the project, writes only under lay/sign. MEM=<MB>
S=$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd)   # the folder around lay/
exec docker run --rm --name sign_$$ --memory ${MEM:-1500}m --cpu-shares 16384 --network none -v /usr:/usr:ro -v /etc/alternatives:/etc/alternatives:ro -v $S:$S:ro -v lay/sign:lay/sign \
  -e MDRC=lay/sign/dev/libmdrc.so -e ORFS_FLOW=lay/sign/kit -e LEFS -e PATH=$S/eda/bin:/usr/bin:/bin -e PYTHONDONTWRITEBYTECODE=1 -w lay/sign openroad/orfs:latest "$@"

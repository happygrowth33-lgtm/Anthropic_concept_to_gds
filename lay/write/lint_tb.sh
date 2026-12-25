#!/bin/sh
# Lint of the bench with the parts of the layout: lint_tb.sh [-GPARAM=value ...]
S=$(cd "$(dirname "$0")/../.." && pwd); cd lay/rtl_write; PATH=$S/eda/bin:$PATH
F=$(DAT=1 PYTHONPATH=tb/hbf_wr python -c "import run; print(*run.sources())")
timeout 400 verilator --lint-only -Wall -Wno-UNUSEDSIGNAL -Wno-UNUSEDPARAM -Wno-PINCONNECTEMPTY -Wno-BLKSEQ -Wno-DECLFILENAME -Wno-UNDRIVEN +define+WITH_DAT --timing "$@" --top-module tb_hbf_wr $F 2>&1 \
  | grep -E "^%(Warn|Err)" | sed 's/\/tmp.*scratchpad//' | cut -c1-260 | sort | uniq -c | sort -rn | head -20

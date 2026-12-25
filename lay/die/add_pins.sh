#!/bin/bash
# puts hbf_die_pins into the queue (again); arguments go to lay.py, e.g. --fresh
S=$S
python3 lay/flow/lay.py add hbf_die_pins 1000 FILES="rtl/hbf/hbf_die_kit.sv rtl/hbf/hbf_fifo.sv rtl/hbf/hbf_die_pins.sv" GATE=1 HARD="321.84 604.8" TOP_LAYER=M7 IO_LATENCY=300 QUICK_MEM=950 \
  --src lay/rtl_die --prio 88 --mem 2000 --steps "finish abstract signoff gates picture" "$@"

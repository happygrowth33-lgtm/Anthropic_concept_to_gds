#!/bin/bash
# quick list of the complete channel on the state in merge/runs/top: every test in a simulation of its own (marks in the flash model outlive a test)
S=$S; export REPO=merge/runs/top
for c in "$@"; do KEEP=1 CASE="\\.$c\$" merge/run.sh top.$c python3 tb/hbf_top/run.py top PL_LG=4 BLK_LG=4 LB_W=2 STAGES=4; done

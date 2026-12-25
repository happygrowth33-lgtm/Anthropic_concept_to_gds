#!/bin/bash
# three.sh <run> <stage> <db without .odb, as seen in the container> <name>: hold.tcl in TT, FF and SS one after the other -> read/try/<name>_<corner>.log
S=$S; for c in TT FF SS; do lay/read/hold.sh $1 $2 DB=$3 CORNER=$c BELOW=50 ROWS=${ROWS:-14} > lay/read/try/$4_$c.log 2>&1; done

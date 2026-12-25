#!/bin/bash
# Brings lay/rtl_die to the newest state of the shared RTL and tests and keeps my changes (three-way merge, base = lay/die/base; the way
# of lay/host/update.sh). A file changed on both sides at the same place keeps conflict marks and is listed as CONFLICT.
# Since 21:20 of 25 December the shared state is the merged and frozen one in merge/repo, which holds my files, too.
# hbf_base_die.sv is a different file here (the macros of the layout): it is only reported when it has changed over there.
S=$S; H=lay/rtl_die; M=${FROM:-merge/repo}; B=lay/die/base
cd $M && find rtl tb -type f -not -path "*__pycache__*" | while read -r f; do
  mkdir -p "$(dirname $H/$f)" "$(dirname $B/$f)"
  if [ ! -e $H/$f ]; then cp -a $f $H/$f; echo "new $f"
  elif cmp -s $f $B/$f; then continue
  elif [ $f = rtl/hbf/hbf_base_die.sv ]; then cmp -s $f $H/$f || { echo "TO DO BY HAND $f"; diff $B/$f $f; }
  elif [ ! -e $B/$f ] || cmp -s $H/$f $B/$f; then cmp -s $f $H/$f || { cp -a $f $H/$f; echo "taken $f"; }
  else git merge-file -q $H/$f $B/$f $f && echo "merged $f" || echo "CONFLICT $f"; fi
  cp -a $f $B/$f
done

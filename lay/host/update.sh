#!/bin/bash
# Brings lay/rtl_host to the newest state of the shared RTL and tests and keeps the changes made here (three-way merge, base = lay/host/base).
# ADAPTER=old: leave the adapter as it is (its engineer is changing it)
# A file changed on both sides at the same place keeps conflict marks and is listed as CONFLICT.
S=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd); H=lay/rtl_host; M=${SHARED:-merge/repo}; B=lay/host/base
new=$(mktemp -d -p lay/host); mkdir -p $B
for d in rtl tb third_party; do cp -a $M/$d $new/; done
mkdir -p $new/rtl/ucie; [ "$ADAPTER" = old ] && cp -a $B/rtl/ucie/ucie_adapter*.sv $new/rtl/ucie/ || cp -a $S/ucie_repo/rtl/ucie/ucie_adapter*.sv $new/rtl/ucie/
find $new -name __pycache__ -prune -exec rm -rf {} +
cd $new && find . -type f | while read f; do
  if [ ! -e $H/$f ]; then mkdir -p $(dirname $H/$f); cp -a $f $H/$f; echo "new $f"
  elif cmp -s $f $B/$f; then :                                             # not changed over there
  elif [ ! -e $B/$f ] || cmp -s $H/$f $B/$f; then cmp -s $f $H/$f || { cp -a $f $H/$f; echo "taken $f"; }
  else git merge-file -q $H/$f $B/$f $f && echo "merged $f" || echo "CONFLICT $f"; fi
done
rm -rf $B; mv $new $B

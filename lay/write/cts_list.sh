#!/bin/bash
# cts_list.sh <run> <file with lines "name|arguments|x y of the clock pin">   one trial after the other
while IFS='|' read -r n a p; do [ -n "$n" ] && timeout 300 "$(dirname "$0")"/cts_try.sh $1 $n "$a" "$p" < /dev/null > /dev/null 2>&1; done < $2
echo finished >> $2.done

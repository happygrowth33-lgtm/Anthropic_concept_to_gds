#!/bin/bash
# abc_rest.sh <folder with rest<k>_a.blif, rest<k>_b.blif> <seconds for each> [<k> ...]     SAT comparison of what xor_eq.py leaves over
F=$1; T=$2; shift 2
docker run --rm --name dec_abc --memory 1500m --cpu-shares 256 -v "$F":/w openroad/orfs:latest bash -c '
  t=$1; shift; [ $# = 0 ] && set -- $(ls /w/rest*_a.blif | sed "s|.*/rest||; s|_a.blif||" | sort -n)
  for k; do echo "rest$k $(timeout -s KILL $((t + 60)) /OpenROAD-flow-scripts/tools/install/yosys/bin/yosys-abc -c "cec -T $t /w/rest${k}_a.blif /w/rest${k}_b.blif" 2>&1 | grep "EQUIV\|equiv\|UNDEC\|undec\|rror\|abort" | head -3 | cut -c1-300 | tr "\n" " ")"; done' x $T "$@"

#!/bin/bash
# Takes over a finished core for the strip: freeze.sh <block> <run>. Copies what the strip needs of it to chan/real/<block>, so that nothing
# changes under a run of the strip when the core is repeated.
S=@ROOT@; b=$1 r=lay/runs/$2 d=lay/chan/real/$1; f=results/asap7/$b/base
mkdir -p $d/$f $d/views; cp -p $r/$f/$b.lef $r/$f/${b}_typ.lib $r/$f/6_final.gds $d/$f/ && cp -p $r/views/*.lib $d/views/ && echo $2 > $d/run && grep -m1 SIZE $d/$f/$b.lef

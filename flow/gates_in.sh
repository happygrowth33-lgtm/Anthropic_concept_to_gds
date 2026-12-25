#!/bin/bash
# In the container: the finished netlist as one flat module <block>_gl for the simulator, cell functions from the Liberty files.
# Macros of ours and memories stay instances.
out=/work/gates; mkdir -p $out
cd /OpenROAD-flow-scripts/flow/platforms/asap7 || exit 1
for f in lib/NLDM/asap7sc7p5t_{AO,OA,SIMPLE}_RVT_TT_nldm_211120.lib.gz lib/NLDM/asap7sc7p5t_INVBUF_RVT_TT_nldm_220122.lib.gz; do gunzip -c $f > /tmp/$(basename $f .gz); done
cp lib/NLDM/asap7sc7p5t_SEQ_RVT_TT_nldm_220123.lib /tmp/
{ for f in /tmp/asap7sc7p5t_*.lib; do echo "read_liberty -ignore_miss_func -overwrite $f"; done
  for m in $MACROS; do echo "read_liberty -lib -ignore_miss_func /macros/$m/results/asap7/$m/base/${m}_typ.lib"; done
  for f in $(ls /rams/*_TT.lib 2>/dev/null); do echo "read_liberty -lib -ignore_miss_func $f"; done
  echo "read_verilog /work/results/$NODE/$BLOCK/base/6_final.v
hierarchy -top $BLOCK
flatten
opt_clean -purge
rename $BLOCK ${BLOCK}_gl
write_verilog -noattr $out/${BLOCK}_gl.v"; } > /tmp/s.ys
/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys -q /tmp/s.ys && gzip -9 -n -f $out/${BLOCK}_gl.v

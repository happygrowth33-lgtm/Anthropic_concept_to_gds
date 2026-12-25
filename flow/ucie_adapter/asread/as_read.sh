#!/bin/bash
# the adapter as the synthesis reads it (same front end and switches as flow/run_orfs.sh), with the short sideband times of the bench,
# as one Verilog module ucie_adapter_gl, still in words and not in gates
W=$(dirname "$(readlink -f "$0")"); rm -rf $W/in $W/out; mkdir -p $W/in $W/out; cp $S/ucie_repo/rtl/ucie/ucie_adapter*.sv $W/in/
F=$(for n in _pkg _tx _rx _sb _lsm ""; do echo -n "/in/ucie_adapter$n.sv "; done)
cat > $W/in/r.ys <<YS
read_slang -D SYNTHESIS --keep-hierarchy --compat=vcs --ignore-assertions --top ucie_adapter -G SB_REPEAT=2000 -G SB_HOLD=8000 -G SB_LIMIT=16000 $F
hierarchy -check -top ucie_adapter; proc; flatten; opt_expr; opt_clean; opt; wreduce; peepopt; opt_clean; share; opt; opt_clean
stat -top ucie_adapter
rename ucie_adapter ucie_adapter_gl
bwmuxmap; opt_clean
write_verilog -noattr /out/gl.v
YS
docker run --rm --name ucie_a_read_$$ --memory 2500m --cpu-shares 1024 -v $W/in:/in:ro -v $W/out:/out openroad/orfs:latest \
  bash -c "Y=/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys; \$Y -q -p 'help read_slang' >/dev/null 2>&1 && \$Y /in/r.ys || \$Y -m slang /in/r.ys" > $W/as_read.log 2>&1
tail -4 $W/as_read.log; grep -c . $W/out/gl.v; grep -n "Warning\|ERROR" $W/as_read.log | head

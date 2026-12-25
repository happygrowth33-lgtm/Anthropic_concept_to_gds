#!/bin/bash
# Netlist of the die between its macros -> out/net.json.gz: hbf_base_die.sv elaborated with empty macros (their port lists come
# from the RTL). The same sources as in simulation, so what check.py compares the geometry with is what was tested.
set -euo pipefail
S=$S; D=lay/die; R=rtl/hbf; w=$D/out/net; rm -rf "$w"; mkdir -p "$w"
for m in hbf_die_aon hbf_die_band hbf_die_pins hbf_base_die_ch; do      # everything up to the end of the port list
  awk -v m=$m '$0 ~ "^module "m"( |$)" {on=1} on {print} on && /^\);/ {print "endmodule"; exit}' "$R/$m.sv" > "$w/$m.sv"
done
cp "$R"/hbf_{pkg,mgt_pkg,csr_pkg,sbreg_pkg,die_pkg,die_chain,base_die}.sv "$w/"
docker run --rm --cpus 1 -m 2500m -v "$w:/w" openroad/orfs:latest bash -c '
  cd /w; cat > s.ys <<EOF
read_slang --keep-hierarchy --ignore-assertions --top hbf_base_die hbf_pkg.sv hbf_mgt_pkg.sv hbf_csr_pkg.sv hbf_sbreg_pkg.sv hbf_die_pkg.sv hbf_die_aon.sv hbf_die_band.sv hbf_die_pins.sv hbf_base_die_ch.sv hbf_die_chain.sv hbf_base_die.sv
flatten -noscopeinfo
opt_clean
write_json net.json
EOF
  for m in hbf_die_aon hbf_die_band hbf_die_pins hbf_base_die_ch; do echo "setattr -mod -set keep_hierarchy 1 $m*"; done > k.ys
  sed -i "/^flatten/e cat k.ys" s.ys
  /OpenROAD-flow-scripts/tools/install/yosys/bin/yosys -q -m slang s.ys && gzip -f net.json' 2>&1 | tail -15
ls -la "$w"/net.json.gz

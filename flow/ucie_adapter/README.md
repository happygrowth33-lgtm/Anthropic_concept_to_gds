# Scripts around the UCIe adapter

All want `S` = work folder with `S/ucie_repo` (the repository), `S/eda/bin` (Verilator 5.054, Python with cocotb 2.1.0) and Docker with `openroad/orfs`.

| File | Does |
|---|---|
| `stages.sh build func seeds rate first others link bw synth plain` | the final runs, one after the other |
| `synth.sh 1000`, then `synth_json.py <its log>` | synthesis and timing without wires -> `results/ucie_adapter_synth.json` |
| `rdi_run.sh` | timing at the RDI when band and PHY take 650 of 1,000 ps; the last result is `synth_a8f2e19f/rdi_timing.log` |
| `rest.tcl` | power of the flip-flops at rest (typical library, still data) |
| `asread/run.sh` (after `asread/as_read.sh`) | function tests with the design as slang and Yosys have read it in place of the RTL |
| `steps/run0.sh` | the same tests on both, compared to the cycle, registers starting at zero |

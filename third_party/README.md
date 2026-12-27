# Code and numbers of others

| Folder | What | License | Used by |
|---|---|---|---|
| `tt-oca-harness-aou/` | AXI over UCIe, RTL of BOS Semiconductors and Tenstorrent, unmodified | Apache-2.0 | `rtl/link/` |
| `ucb-ucie/` | license and list of constants and formats taken from the UCIe stack of UC Berkeley; no files of theirs | BSD-3 | `rtl/ucie/`, `rtl/hbf/hbf_sbreg_pkg.sv`; in the tests `tb/ucie/phy/ucie_ref.py`, `tb/hbf_die/host.py` |
| `ibex/` | RISC-V core of lowRISC with the parts it needs, one line split (`ibex/README.md`) | Apache-2.0 | `rtl/soc/ctl_core.sv` |
| `riscv-dbg/` | debug module and JTAG port of the PULP platform, unmodified (`riscv-dbg/README.md`) | Solderpad 0.51; the debug ROM partly of SiFive, Apache-2.0 (`LICENSE.SiFive`) | `rtl/soc/ctl_core.sv` |

Elsewhere in the repository:

| Where | What | From | License |
|---|---|---|---|
| `tb/hbm/hbm4_params.json` | timing, power and address layout of HBM4; every value names its source. No files of theirs | [Ramulator 2.1](https://github.com/CMU-SAFARI/ramulator2), commit 7bead6c | MIT, Copyright (c) 2023 SAFARI Research Group at ETH Zurich and Carnegie Mellon University |
| same file | same | [HBM-Power (Ayna)](https://github.com/CMU-SAFARI/HBM-Power), commit 61aada9 | BSD-3, Copyright (c) 2026, SAFARI Research Group at ETH Zurich; Copyright (c) 2022, Technische Universität Kaiserslautern, Fraunhofer IESE |
| `gds/*.gds.gz` | standard cells inside the layouts | ASAP7, GT3, GT2N | BSD-3, `gds/LICENSE.*` |
| `flow/platforms/gt3/` | settings for place and route, adapted from the GT2N platform of [OpenROAD-flow-scripts](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts); `get_gt3.sh` fetches the process kit itself | OpenROAD-flow-scripts, GT3 | BSD-3 |

Values quoted from papers name the paper next to them.

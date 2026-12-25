| Block | in a channel | from | clock MHz, typical / slow corner | cells mm² | memories mm² | power of the logic mW | of the memories, upper limit mW |
|---|---|---|---|---|---|---|---|
| UCIe adapter, CRC and retry (`ucie_adapter_wrap`) | 1 | clock tree | 1,058 / 705 est. | 0.0086 | 0.019 | 6.2 | 51.9 |
| AXI over UCIe (`hbf_link_dev`) | 1 | clock tree | 1,043 / 695 est. | 0.0165 | 0.017 | 43.1 | 140.0 |
| Command routing (`hbf_route`) | 1 | clock tree | 1,125 / 749 est. | 0.0109 |  | 19.3 |  |
| Page lookup (`hbf_rd_dir`) | 4 | layout | 1,203 / 793 | 0.0142 |  | 38.2 |  |
| Read port (`hbf_rd_port`) | 4 | layout | 1,103 / 734 | 0.0235 |  | 78.7 |  |
| ECC decoder (`hbf_ecc_dec`) | 4 | layout | 1,036 / 690 | 0.0490 |  | 217.8 |  |
| Crossbar, senses, fills, page buffers (`hbf_rd_core`) | 1 | clock tree | 886 / 590 est. | 0.0219 | 0.575 | 99.7 | 118.0 |
| Write path, control (`hbf_wr_ctl`) | 1 | layout | 1,162 / 791 | 0.0080 | 0.016 | 20.7 | 5.5 |
| Write path, data; command arbiter (`hbf_dat`) | 1 | clock tree | 1,074 / 715 est. | 0.0147 | 0.134 | 40.2 | 29.3 |
| Block management (`hbf_blk`) | 1 | layout | 1,094 / 738 | 0.0029 | 0.056 | 8.6 | 8.9 |
| Registers, log, heat control (`hbf_mgt`) | 1 | clock tree | 1,193 / 794 est. | 0.0042 | 0.004 | 10.4 | 3.5 |
| Start-up, saved tables (`hbf_boot`) | 1 | clock tree | 995 / 663 est. | 0.0058 |  | 5.1 |  |
| Registers and repeaters between the blocks, sideband, crossings (`hbf_base_die_ch`) | 1 | clock tree | 859 / 572 est. | 0.0084 |  | 33.8 |  |
| Wires between PHY and channel (`hbf_die_band`) | ½ | clock tree | 1,021 / 680 est. | 0.0052 |  | 15.7 |  |
| Registers at the pins of the core dies (`hbf_die_pins`) | 1 | clock tree | 955 / 636 est. | 0.0058 |  | 16.8 |  |
| Always-on part, resets, power-up (`hbf_die_aon`) | 0 | clock tree | 1,134 / 755 est. | 0.0021 |  | 0.9 |  |
| **One channel** | | | 859 / 572 | **0.200** | **0.822** | **654** | **357** |
| **Base die, 16 channels** | | | | **3.19** | **13.15** | **10.47 W** | **5.71 W** |

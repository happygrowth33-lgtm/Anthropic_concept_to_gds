| Block | in a channel | from | clock MHz, typical / slow corner | cells mm² | memories mm² | power of the logic mW | of the memories, upper limit mW |
|---|---|---|---|---|---|---|---|
| UCIe adapter, CRC and retry (`ucie_adapter_wrap`) | 1 | synthesis | 1,010 / 672 est. | 0.0068 | 0.019 | 7.8 | 51.8 |
| AXI over UCIe (`hbf_link_dev`) | 1 | clock tree | 1,061 / 706 est. | 0.0153 | 0.017 | 37.7 | 139.0 |
| Command routing (`hbf_route`) | 1 | size |  | 0.0098 |  | 27.6 |  |
| Page lookup (`hbf_rd_dir`) | 4 | layout | 1,203 / 793 | 0.0142 |  | 38.2 |  |
| Read port (`hbf_rd_port`) | 4 | layout | 1,103 / 734 | 0.0235 |  | 78.7 |  |
| ECC decoder (`hbf_ecc_dec`) | 4 | layout | 1,036 / 690 | 0.0490 |  | 217.8 |  |
| Crossbar, senses, fills, page buffers (`hbf_rd_core`) | 1 | placement | 444 / 296 est. | 0.0217 | 0.575 | 119.6 | 118.0 |
| Write path, control (`hbf_wr_ctl`) | 1 | layout | 993 / 670 | 0.0079 | 0.016 | 19.3 | 5.5 |
| Write path, data; command arbiter (`hbf_dat`) | 1 | global routing | 1,065 / 709 est. | 0.0140 | 0.134 | 41.1 | 29.3 |
| Block management (`hbf_blk`) | 1 | layout | 1,144 / 759 | 0.0028 | 0.056 | 8.2 | 8.9 |
| Registers, log, heat control (`hbf_mgt`) | 1 | clock tree | 1,205 / 802 est. | 0.0042 | 0.004 | 10.3 | 3.5 |
| Start-up, saved tables (`hbf_boot`) | 1 | size |  | 0.0076 |  | 21.5 |  |
| Registers and repeaters between the blocks, sideband, crossings (`hbf_base_die_ch`) | 1 | clock tree | 738 / 491 est. | 0.0058 |  | 25.8 |  |
| Wires between PHY and channel (`hbf_die_band`) | ½ | clock tree | 948 / 631 est. | 0.0047 |  | 11.7 |  |
| Registers at the pins of the core dies (`hbf_die_pins`) | 1 | clock tree | 1,014 / 675 est. | 0.0048 |  | 12.8 |  |
| Always-on part, resets, power-up (`hbf_die_aon`) | 0 | layout | 880 / 586 est. | 0.0018 |  | 0.6 |  |
| **One channel** | | | 444 / 296 | **0.192** | **0.822** | **678** | **356** |
| **Base die, 16 channels** | | | | **3.08** | **13.15** | **10.85 W** | **5.70 W** |

| Block | in a channel | from | clock MHz, typical / slow corner | cells mm² | memories mm² | power of the logic mW | of the memories, upper limit mW |
|---|---|---|---|---|---|---|---|
| UCIe adapter, CRC and retry (`ucie_adapter_wrap`) | 1 | clock tree | 1,066 / 710 est. | 0.0085 | 0.019 | 6.2 | 51.9 |
| AXI over UCIe (`hbf_link_dev`) | 1 | clock tree | 1,050 / 700 est. | 0.0164 | 0.017 | 42.9 | 140.0 |
| Command routing (`hbf_route`) | 1 | clock tree | 1,133 / 754 est. | 0.0109 |  | 19.2 |  |
| Page lookup (`hbf_rd_dir`) | 4 | layout | 1,203 / 793 | 0.0142 |  | 38.2 |  |
| Read port (`hbf_rd_port`) | 4 | layout | 1,103 / 734 | 0.0235 |  | 78.7 |  |
| ECC decoder (`hbf_ecc_dec`) | 4 | layout | 1,036 / 690 | 0.0490 |  | 217.8 |  |
| Crossbar, senses, fills, page buffers (`hbf_rd_core`) | 1 | clock tree | 541 / 360 est. | 0.0218 | 0.575 | 100.6 | 118.0 |
| Write path, control (`hbf_wr_ctl`) | 1 | layout | 1,162 / 791 | 0.0080 | 0.016 | 20.7 | 5.5 |
| Write path, data; command arbiter (`hbf_dat`) | 1 | global routing | 1,059 / 705 est. | 0.0140 | 0.134 | 41.1 | 29.3 |
| Block management (`hbf_blk`) | 1 | layout | 1,094 / 738 | 0.0029 | 0.056 | 8.6 | 8.9 |
| Registers, log, heat control (`hbf_mgt`) | 1 | clock tree | 1,201 / 800 est. | 0.0042 | 0.004 | 10.3 | 3.5 |
| Start-up, saved tables (`hbf_boot`) | 1 | size |  | 0.0076 |  | 22.8 |  |
| Registers and repeaters between the blocks, sideband, crossings (`hbf_base_die_ch`) | 1 | clock tree | 899 / 599 est. | 0.0059 |  | 26.0 |  |
| Wires between PHY and channel (`hbf_die_band`) | ½ | clock tree | 1,028 / 685 est. | 0.0052 |  | 15.6 |  |
| Registers at the pins of the core dies (`hbf_die_pins`) | 1 | clock tree | 962 / 641 est. | 0.0058 |  | 16.7 |  |
| Always-on part, resets, power-up (`hbf_die_aon`) | 0 | layout | 880 / 586 est. | 0.0018 |  | 0.6 |  |
| **One channel** | | | 541 / 360 | **0.198** | **0.822** | **666** | **357** |
| **Base die, 16 channels** | | | | **3.17** | **13.15** | **10.65 W** | **5.71 W** |

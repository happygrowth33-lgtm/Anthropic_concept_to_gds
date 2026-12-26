| Block | in a channel | from | clock MHz, typical / slow corner | cells mm² | memories mm² | power of the logic mW | of the memories, upper limit mW |
|---|---|---|---|---|---|---|---|
| UCIe adapter, CRC and retry (`ucie_adapter_wrap`) | 1 | clock tree | 1,066 / 710 est. | 0.0085 | 0.019 | 6.2 | 51.9 |
| AXI over UCIe (`hbf_link_dev`) | 1 | global routing | 1,070 / 713 est. | 0.0172 | 0.017 | 44.8 | 141.0 |
| Command routing (`hbf_route`) | 1 | clock tree | 1,133 / 755 est. | 0.0109 |  | 19.1 |  |
| Page lookup (`hbf_rd_dir`) | 4 | layout | 1,203 / 793 | 0.0142 |  | 38.2 |  |
| Read port (`hbf_rd_port`) | 4 | layout | 1,103 / 734 | 0.0235 |  | 78.7 |  |
| ECC decoder (`hbf_ecc_dec`) | 4 | layout | 1,039 / 690 | 0.0495 |  | 211.5 |  |
| Crossbar, senses, fills, page buffers (`hbf_rd_core`) | 1 | clock tree | 1,017 / 678 est. | 0.0225 | 0.575 | 101.4 | 118.0 |
| Write path, control (`hbf_wr_ctl`) | 1 | layout | 1,162 / 791 | 0.0080 | 0.016 | 20.7 | 5.5 |
| Write path, data; command arbiter (`hbf_dat`) | 1 | clock tree | 1,082 / 721 est. | 0.0147 | 0.134 | 39.8 | 29.3 |
| Block management (`hbf_blk`) | 1 | layout | 1,094 / 738 | 0.0029 | 0.056 | 8.6 | 8.9 |
| Registers, log, heat control (`hbf_mgt`) | 1 | global routing | 1,189 / 793 est. | 0.0043 | 0.004 | 10.3 | 3.5 |
| Start-up, saved tables (`hbf_boot`) | 1 | clock tree | 1,002 / 668 est. | 0.0057 |  | 5.0 |  |
| Registers and repeaters between the blocks, sideband, crossings (`hbf_base_die_ch`) | 1 | clock tree | 865 / 577 est. | 0.0084 |  | 33.5 |  |
| Wires between PHY and channel (`hbf_die_band`) | ½ | clock tree | 1,028 / 685 est. | 0.0052 |  | 15.5 |  |
| Registers at the pins of the core dies (`hbf_die_pins`) | 1 | global routing | 983 / 655 est. | 0.0058 |  | 16.3 |  |
| Always-on part, resets, power-up (`hbf_die_aon`) | 0 | layout | 1,147 / 773 | 0.0021 |  | 0.8 |  |
| **One channel** | | | 865 / 577 | **0.201** | **0.822** | **650** | **358** |
| **Base die, 16 channels** | | | | **3.22** | **13.15** | **10.40 W** | **5.73 W** |

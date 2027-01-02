# The small compute die: every block of the product once, joined
`rtl/soc/soc_small.sv` puts the blocks of the compute die side by side for the first time: network, RISC-V controller with its program, two memory ports, four attention tiles, two vector tiles and the expert engine with its flash channels. The numbers are small, the blocks are those of the product. It is the function bench of `soc.md`, section 18. Bench: `tb/soc/die/`. Every number says where it comes from: **M** measured (with its command), **C** calculated, **A** assumed.

## 1. Picture
```
              x = 0                       x = 1                          x = 2
 y = 0                              port 0 = HBM ch. 0             port 1 = HBM ch. 1            mem_port: mem_node, mem_end with hbm_ctrl
                                          |                              |
 y = 1   engine  <=== flash  ------ attention tile 0 ------------- attention tile 1              soc_eng: eng_adapter, expert_engine | tile_att: tile_ctl, attn_tile, tile_out
            |                             |                              |
            |  ring links           attention tile 2 ------------- attention tile 3              y = 2
            |  channel 0 -> port 1        |                              |
            |  channel 1 -> port 0        |                              |
 y = 3   controller --------------- vector tile 0  -------------- vector tile 1                  ctl_tile at half the clock | vec_tile
```
A line between two nodes is a link of the memory plane (2,048 bits and header) and one of the second plane (512 + 64 bits and header), each way, every cycle a word. The two nodes at x = 0 have the second plane only.

| File | Module | What it does |
|---|---|---|
| `soc_small_pkg.sv` | - | all sizes; written by `tools/soc/mkpkg.py` from `tools/soc/dies.toml [demo]`, the file from which the tables are made (`--check` compares) |
| `soc_small.sv` | `soc_small` | the die: nodes, links between them, units, ring links, controller |
| `soc_eng.sv` | `soc_eng` | the engine node: adapter, engine, for every channel the one order of its users of the HBM port |
| `soc_eng_stack.sv` | `soc_eng` | the same node with the engine as it stands on the compute die (`eng_stack`): copies between flash and HBM, writes to flash, lost pages with their number. `eng=stack` in the file list takes it instead |
| `soc_half.sv` | `soc_half` | clock of the controller (that of its node divided by two) and the way of the words between both |
| `node_regs.sv` | `node_regs` | registers of the network in a node, between the network and every unit |

## 2. Clocks, reset, start
- **Clocks.** One input per node, `clk[y][x]`, 1 GHz, any phase; the phase may move while the die runs. The flash side (engine, registers of the DMA, register chain to the base die) runs with the clock of the engine's node, HBM and its PHY with that of the port. The controller divides the clock of its node by two inside (`soc_half`): both have one source, so nothing is synchronised there; words into the controller change with the falling edge of its clock, words out of it are taken at the rising edge.
- **Reset.** One wire, `rst_n`, falls whenever it wants. Every node lets go in step with its own clock (`soc_rst` in `mesh_node` and `mesh_end`); the order does not matter, because the two ends of every link find each other (`link_hello.sv`). The controller leaves its reset last; a word that reaches it earlier waits in the network. The service chain of the product (position, start values, spares) is reduced to what the network needs: x and y come from the edge and pass from node to node, all start values are 0.
- **Start.** A port clears its group counters after the reset (2^GI_W cycles, 33 us with 15). The controller starts from its ROM (`strap[3:0]`, see `ctl.md`), then the program waits for a command. PLAY reads the table through the window into HBM: first the set-up list (counters, settings, image of the vector programs), then the records of every step.
- **`links_up`**, one level per flash channel, comes from the link ends (here: from the bench). The adapter holds the layers while a link is down; the program asks the links over the register chain (register 0x8004) and refuses PLAY.

## 3. Registers of a node
Address of a node: 0x4000_0000 + {die 29, x 25+4, y 20+5, offset 0+20} (`soc.md`, section 13). The unit answers for its own registers, `node_regs` for these; the unit does not see such a packet at all.

| Offset | What |
|---|---|
| +0x180 + 4 p | memory plane: words sent to port p (0 own unit, 1 north, 2 south, 3 west, 4 east) |
| +0x194 + 4 p | memory plane: cycles in which a word waited for port p |
| +0x1A8, +0x1BC | the same for the second plane |
| +0x1D0, +0x1D4 | states of the links, memory plane and second plane: byte l = link l (0 north, 1 south, 2 west, 3 east); bit 6: the link is up, bit 7: the phase has moved too far, bits 2:0 and 5:3: ring |
| +0x1D8 | where the node stands: {die 9, y 4+5, x 0+4} |

Read only; a write is dropped. The engine's node has one link (byte 3 of +0x1D4) and no router. The link of the controller itself cannot be read: its node has no register interface.

**Errors.** A block sends an ADD to the controller when an error bit goes up (register ERR_ADD). Beside that, the error levels of the memory ports stand on interrupt line 10 of the core and those of the attention tiles and the engine on line 11, each through its own synchroniser. The program does not switch these lines on yet.

**Speed.** Every unit counts at +0x110 to +0x17F what it did, the nodes count at +0x180; outputs `ph_stat` (commands of the HBM controller) and `beat` (attention tile takes a beat) are for the bench only.

## 4. What is real, what is a stand-in
| Part | State |
|---|---|
| network, controller, program | real, `rtl/soc/`, `sw/ctl/` |
| memory ports, HBM controller, ring links | real; ring links with one station instead of 21 (`NST`) |
| attention tiles, vector tiles | real |
| engine, `soc_eng.sv` | real `eng_adapter`, `expert_engine`, `chan_mem`; **copies between flash and HBM are answered "refused"** (`dn_err` 2) |
| engine, `soc_eng_stack.sv` | real `eng_stack`: everything, copies and writes to flash too |
| store of the down results | in the HBM port of the channel (`chan_store`); a model with a memory of its own is in `tb/soc/die/stand/` |
| HBM PHY and stacks, flash with its link, base die of the flash with its pins | models of the bench |

## 5. What differs from the product
| Small die | Product | Where |
|---|---|---|
| 3 x 4 nodes, writes turn in row 3 | 8 x 13 nodes per die and x = 0, writes turn in rows 5, 6, 7 | `Y_MID`, `TURN_N`, `TURN_S` of `mesh_node` |
| one die: no bridge, no far words, die bit always 0 | two dies, bridge at x = 9 | east side of column 2 is closed |
| no host link | host link at (0,6) | program: commands come through the box in its RAM |
| one half with 2 ports in one row | two halves with 16 ports each, near and far row | `PORT_LG`, `NEAR`, `FAR` |
| 4 attention tiles with 8 rows | 64 tiles with 128 rows | `DIE_LG`, `VT_LG`, `HALF_LG`, `COL_LG`, `ROW_LG` |
| 2 vector tiles with one cluster | 8 with three | `CLUSTERS` |
| one engine: 2 channels, 4 rows per tile, 512 lines of activations | two per die: 16 channels, 32 rows, 4,096 lines | `NCH`, `ENG_ROWS`, `XA_W` |
| 4 requests, tables of 8 | 64 | `REQ_LG` |
| ring links with one station | about 20 stations | `NST` |
| 64 MB of a memory channel are used | 1 GB and more | `PLACES_LG` |
| position from tied pins, start values of the links 0 | service chain | `x_i`, `y_i`, `start` |
| settings of the HBM controller from the bench (`cfg_hbm`), the program may write them | written by the program after the training of the PHY | +0x200 of a port |

Everything else, all widths, formats, queues and the program, is as in the product.

## 6. How to run it
```
python3 tools/soc/mkpkg.py --check                     sizes and tables from the same file
python3 tb/soc/die/files.py                            files of the die in their order; md5: with their sums
python3 tb/soc/die/files.py lint                       Verilator, no warning allowed
python3 tb/soc/die/files.py lint vec=stand tile=/x     one block as a stand-in, one from another folder
```
A newer version of a block is one word: `<block>=<folder>` as an argument or in the environment `DIE_FROM`.

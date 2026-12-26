# Addendum to BRIEF.md for the second round: joining the blocks (26 December 2026, 12:10 UTC)
Read `BRIEF.md` first; all of it holds (rules of the machine, of the files, definition of done, report). This page says what has changed since it was written at 10:20 UTC.

## Aim of the second round
The first round builds mesh, controller, DMA and the small processor of the base die, each with its own bench. The second round makes one small compute die out of them that really runs: soc.md section 18 (demonstrator). A program on the RISC-V core reads a step table and plays layers of two different small models
(A like MiniMax M4, B like DeepSeek V4.1-Flash) through the existing circuits: weights from flash, HBM as a model, attention tiles, expert engine, over the network, every tile on its own clock phase. Every byte that is written has to equal the reference.
Parts still missing for that: (1) reference and step tables, (4) memory node and end, (5) control and output of an attention tile, (7) adapter of the expert engine, (9) vector tile, first version, then (12) the whole. The bridge to the second die (10) and the link to the host come after that.

## State at 12:10 UTC
- `main` = a42b5fb. Unfinished files of the first round: branch `work/cpu-mesh-dma` (aece97f, 11:56 UTC; `WIP.md` there says what stands), newest state always in the work copies `$S/dbg/soc/{mesh,ctl,dma,hbf}` (read only for you).
- **Mesh:** `mesh_node` (two routers, eight ports, socket) and `mesh_end` (node at the edge without a router) exist and pass their first tests. Socket: `si_valid/si_ready/si_d[633:0]`, `so_valid/so_d[633:0]` for the second plane, `mi_*`, `mo_*` for the memory plane. What comes out of the mesh cannot be stopped: a place is reserved before something is asked for (5.5).
- **Fields of packets and records** have one source: `studies/soc_arch/records.py` (it writes `rtl/soc/soc_rec_pkg.sv`). Do not write field positions anywhere by hand.
- **Controller:** Ibex with `pkt_if`; its program (`sw/ctl/`) plays step tables; format of the table's head: `table_t` in `sw/ctl/ctl.h`, a generator for test tables: `tb/soc/ctl/tables.py`, a fast model of the core with the real program: `tb/soc/ctl/fw_virt.py` (seconds, needs no place in the queue).
- **DMA:** `chan_port` puts the clients of a channel on its HBM port (this is `chan_mem` of soc.md 11.2 in its first version: ring and residents first, copies last; the store of the down results is still beside it). Copy command: BRIEF.md section 7.
- **Decided:** the base die repeats reads that fail (register RDCFG, bit RETRY_HOST stays 0). A page of the stream that comes back with code 4 makes the step bad, the step is repeated.
- **Open for the owner:** whether the mesh wires may run on M8 and M9 (two rules of the kit are read differently by its own files). It changes no circuit.

## Interfaces
The port lists at the end of soc.md section 17 are the start. Whoever has to change one writes it into his mail file with the reason and the new line; the coordinator carries it to the others.

> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# Round two, points 5 and 6: any number of planes, read counters per 1 MiB block

Kept by the coordinator. Written 25 December, 19:05. Starts only when the merged set is the master and its tests, rates and planted faults have run. Point 6 comes first: it decides whether the flash lives five years.

## Why

| | as built | with point 6, flash with 256-page blocks | and 1 million reads per block |
|---|---|---|---|
| M4 at the speed that lasts for hours (0.6 TB/s per stack) | 1.4 years | 5.7 | 11.4 |
| V4.1-Flash, experts in spare HBM (0.51 TB/s) | 1.7 | 6.7 | 13.4 |
| M4, eight stacks of 12 dies (0.80 TB/s) | 0.80 | 3.2 | 6.4 |
| M4, eight stacks of 8 dies (1.14 TB/s) | 0.37 | 1.5 | 3.0 |

(`results/whole_step.json`, `results/lasting.json`; 500,000 reads per block unless noted; the middle column is 4 times the first.) The base die counts the reads of 1,024 pages with one counter. If the flash has blocks of 256 pages, each of them gets only a quarter of these reads, so the refresh comes four times too early.

Planes: 128 planes of the only published HBF die ([2607.10186](https://arxiv.org/abs/2607.10186): 1.43 mm2, 256 MiB, 96 planes on 149 mm2) do not fit on a die of 10.975 x 16 mm; 114 do. The circuits take powers of two only, and 64 planes give 2.10 TB/s at 2 us. 96 planes give 192 GB/s per channel at 2 us (event model; 196.6 without any loss, so the margin is 2.4 %).

## Point 6: four flash blocks in one mapping unit (owners: blk, wr; to know: boot, csr, read)

The unit that `hbf_blk` maps, wears evenly and refreshes stays at 1,024 pages of one plane (4 MiB). New is only that it consists of 2**SB_LG flash blocks (parameter, SB_LG = 0: as today, 2: four blocks of 256 pages). The specification allows 1, 2 or 4 MiB per NAND block in the map of retired blocks (l. 5111) and leaves the size to the product (l. 2286); for the host our block stays 4 MiB.

1. **Read counters** (`hbf_blk_rdc`, `hbf_cmd`): one counter per flash block. `ev_*` of `hbf_cmd` carries page[9:8] as well. A counter that passes the limit reports the unit, once; the refresh rewrites the whole unit, which clears its four counters. Two ways to keep the memory small, blk decides with numbers:
   a. four counters of 20 bits in one word of 80 bits: +540 Kibit per channel, about +35,000 um2 (`hbf_blk` has 76,000 today and its column in the strip is full);
   b. each read counts with a chance of 1 in 16 (one LFSR), counters of 16 bits, word of 64 bits: +396 Kibit. At a limit of 500,000 reads the count is 31,250 with a deviation of 0.6 %, five deviations are 3 %: the limit is set 3 % lower.
2. **Erase**: four ERASE commands per unit (`nc_row` of page 0, 256, 512, 768), one after the other. For jobs of `hbf_blk` the plane goes back to the reads between two of them; at page 0 of a unit all four before the first page is loaded, so that never a page of an old block can be read as one of the new. One that fails makes the unit bad. The count of erases stays one per unit.
3. `cfg_rd_limit` and its description: reads of a flash block. BUCR and the smart log speak of the unit.
4. Tests that must fail before and pass after: reads spread evenly over a unit -> refresh after 4 x limit; all reads on one quarter -> after 1 x limit; a failed second, third or fourth erase; reset between two erases of a unit; `hbf_blk_wear` with real numbers: lifetime at least 5 years at 0.6 TB/s.

## Point 5: P planes, P = 3 x 32 = 96 or 7 x 16 = 112 (owners: route, read, wr, blk, boot, csr, die, bench, npu)

Today a page of the host is `addr[34:12]` = {block 6, page 10, plane 7}. New: number g = addr[34:12]; plane = g mod P, row = g div P; behind that everything stays {row, plane} as it is.

1. **Place of the division: only the entry of `hbf_route`**, AR and AW of each port (eight dividers per channel), before the comparison of a read with the writes of its port. g mod P and g div P by a chain of small tables: P = 96: plane[4:0] = g[4:0], the rest g[22:5] is divided by 3 in steps of two bits; P = 112: plane[3:0] = g[3:0], g[22:4] by 7 in steps of three bits. One register stage in the middle; costs one or two cycles of 2,000. The check of the size (0x1 invalid address) moves there: row < 2**(LB_W + BLK_LG).
2. **Planes P to 127 do not exist.** Every loop over all planes ends at P - 1 instead of all ones: `hbf_blk_eng` (walk, l. 810, 820, 1033; Secure Erase; numbers of spares and bad blocks), `hbf_boot` (factory marks, l. 744) and `hbf_boot_tab` (l. 111, 214). State per plane, buffers and tables are built for P planes only: `for (p < P)`, RAMs of 96 x 16 words; that also saves a quarter of the page buffers and of their power at rest.
   Groups by plane[1:0] stay (24 or 28 planes each), so do ports, decoders and the two core-die channels.
3. **Back to host numbers** wherever the host sees one: map of retired blocks (bit = block x P + plane, "LSB is NAND block 0", l. 1921; a word of 512 bits no longer begins with plane 0, so `hbf_blk` walks from (512 i) div P); error log, BUCR, `advice` (page = row x P + plane: two shifts and an adder); size registers R2, R5, the capacity and the size of a zone.
4. The host writes 4 KiB x P x 16 in one go (any number is allowed, l. 4838-4842 and 5286-5295): `model/flash_order.py`, `hbf_rd_lane` (NPU) and the host model of the benches take P.
5. `nand_model.sv`: P planes; a command to a plane from P on is an error.
6. Tests: every list of every owner with P = 96 (small: PL_LG 4 with P = 12) and P = 16; all numbers g through the divider (exhaustive, 8 million, one proof by induction over the steps); rate at P = 96, 2 us: at least 191 GB/s; a planted fault "last plane left out" and "one plane too many" in each loop.

## What it does to the package

96 planes: 384 GiB per stack. M4 with 128 requests does not fit into four such stacks (experts 1.53 of 1.65 TB, room for 24 requests at 294K); 112 planes: 78 requests. V4.1-Flash fits with any of them. So 112 is the size for M4, if a flash maker can put it on the die (1.45 mm2 per plane with everything), 96 the size that somebody has published.

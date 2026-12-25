> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# Round two of the HBF base die: agreed changes that are NOT made now

Kept by the coordinator. The circuits of 25 December stay as they are until all tests of a whole channel, its rates and the planted faults have run on one set of files.
After that, each point below goes to its owner together with the test that must fail before the change and pass after it. "Req A/B/C" = requirement trace (`$S/req/*_checked.json`).

| No. | Owner | Change | Why | Test that decides |
|---|---|---|---|---|
| 1 | read | A batch read releases all regular reads received so far at the moment it ARRIVES, also when it gets no page buffer, stands behind a refused read of its port, or when a regular read before it has no buffer yet | l. 2236-2246; `hbf_rd_dir.sv:174`, `hbf_rd_plane.sv:205`. Only with TMR1 > 0 (default 0); costs time, no wrong data | the three batch tests of Req A |
| 2 | blk | Page 1 behind a page 0 that was refused with 0x4 gets 0x6 with information 1 (out of turn), not 2 (program error before) | l. 5184; `hbf_blk_eng.sv:414, 418`; two tests expect the 2 today (`test_hbf_blk.py:657, 677`) | Req A, write_order |
| 3 | csr | NLINK counts code 12 as well (`hbf_log.sv:248`) | errata 15:30 | log test |
| 4 | read | "Erased" is decided for the page, not for each word (`hbf_rd_fill.sv`) | a single word of an erased page with one wrong cell too many would be reported as UECC inside a page of 0x7 | notes_ecc.md |
| 5 | read, blk, cmd, route, npu | Number of planes 96 (3 x 32) or 112 besides 64 and 128: division in the address map, tables per plane | 128 planes of the published size do not fit on a die, 64 give 2.10 TB/s (task 49) | rate at 96 planes = 192 GB/s |
| 6 | blk | Read counter for each quarter (1 MiB) of a block, or blocks of 256 pages | read disturb: lifetime 0.2 years with 1,024 pages and 500,000 reads | lifetime from `hbf_blk_wear.json` |
| 7 | read, wr, route | A write that follows a read does not change what this read gets (order of l. 2305 in the other direction) | today the read is looked up only when its turn comes; see the decision in the errata of 15:50 | Req A, raw |
| 8 | read | A hit is served although an older command with another ID waits at the same port (rule 8, l. 2224). Only if it costs little: it is latency, not order | `hbf_rd_port.sv:241` | Req A, read_order |
| 9 | dec, ecc, read | Stronger error correction, if the calculation in `$S/heat/ecc` asks for it | measured raw error rates of flash with one bit per cell | UBER 1e-16 at the measured rate |
| 10 | new | IEEE 1500 test port, self test, repair of vertical connections (task 40) | l. 3828-4436 | its own bench |
| 11 | link, die | HBF profile of AXI over UCIe and a path for `irq` in the link | today free bits and a sideband message | link tests |

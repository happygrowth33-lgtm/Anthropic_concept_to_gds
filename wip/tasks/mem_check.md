# Task: checker of the memory node
Work copy `$S/dbg/soc/mem` (you own `tb/soc/mem/`), work folder `$S/dbg/soc/work_mem`, mail file `$S/dbg/soc/mail/mem.md`.
Reference from soc.md 5.2 to 6.4, never from the RTL: memory as bytes, what every request has to bring, to whom, in which order, converted how. The conversion exactly for all 256 scales x 16 codes and all exponents of conv 2, with your own arithmetic.
Bench: real `mem_node`, `mem_end`, `hbm_ctrl`, HBM4 model `tb/hbm/hbm4_pc.sv` (its checker of the timing rules stays on), near link with two clocks that drift, near and far form.
Show or refute:
1. random traffic of all kinds from up to 64 askers with their limits (5.5), masks, groups (members 1 to 64, asked for in any order, a tile in the mask that did not ask), collectors used in turn, places given back once each;
2. R23: writer stores, waits for ACK, ADD, another tile asks at once: 100,000 times with addresses that lie close together, beside a ring at full rate;
3. what comes out cannot be stopped: nobody gets a word he did not ask for, no buffer overflows with every queue at its limit;
4. rates: 64 bytes per cycle into 32 tiles of a half from 16 ports (small mesh allowed, say what it does not show), 60 GB/s of writes beside 200 GB/s of reads (R11), 40 GB/s beside a full ring with `k_share` 0, 128, 255 (R10), time until a block is back (99 % within 600 cycles alone, 1,800 beside the ring);
5. at least 12 planted faults, every one found.

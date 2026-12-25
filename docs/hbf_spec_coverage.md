# HBF base die against the OCP HBF specification v0.7.0

Made by `ontology/coverage.py` from `ontology/hbf_requirements.toml` and the files in `results/`. *Built* means that the circuit is there; it does not mean that somebody has checked this requirement. Which tests exist: `REVIEW.md`, section 2.

31 built, 11 being written, 7 left out, 1 part.

| Section | Requirement | Circuit | State | Tests or reason |
|---|---|---|---|---|
| 4.1, 4.3 | 16 channels that work and are clocked independently of each other | `hbf_base_die` | built |  |
| Table 2, 4 | 3.072 TB/s of user data at speed grade 3: 192 GB/s in every channel | `hbf_rd_core`, `hbf_link_dev` | built |  |
| Table 4 | Speed grades 1, 2 and 3 (8, 16, 32 GT/s) and 1, 2 or 4 AXI ports per channel | `hbf_link_dev`, `ucie_adapter` | built |  |
| 4.1, 5.3.1 | Reads of 64 bytes to 4 KiB in steps of 64, inside one page | `hbf_rd_port`, `hbf_rd_core` | built |  |
| 4.1, 4.6, 5.4.1 | Writes in pieces of 64 bytes to 4 KiB that make up whole 4 KiB pages | `hbf_wr_core` | being written |  |
| 5.2.4, Table 8 | AxUSER chooses flash, scratchpad or administration; answers repeat the type | `hbf_route` | built |  |
| 5.1, 5.2.1 | UCIe streaming protocol: AXI over UCIe, die-to-die adapter with CRC and retry | `hbf_link_dev`, `ucie_adapter` | built |  |
| 4.4 | UCIe PHY, 64 lanes at up to 32 GT/s |  | left out | Put aside on the user's word (25 December). The adapter ends at the PHY's standard interface; a model of the wires stands in its place. |
| 4.1, 11.3 | Scratchpad memory in the base die |  | left out | Optional and product specific. Its size register reads 0, commands to it are refused with status 0x3. |
| 5.3.2, Table 8 | Batch hint: reads of one page that belong together are served from one sense | `hbf_rd_sense`, `hbf_rd_port` | built |  |
| 5.2.4, 5.3.1 | Answers with the same ID stay in order, others may overtake | `hbf_rd_port`, `hbf_route` | built |  |
| 5.5, Table 12 | Status of every read: retired, restricted, bad field, lost, corrected, retry, erased, capacity retired, blocked, write pending | `hbf_rd_port`, `hbf_rd_core`, `hbf_blk`, `hbf_therm` | built |  |
| 5.5, 11.5.1.6 | Read retry at shifted levels, by the base die or by the host | `hbf_rd_sense`, `hbf_rd_core` | built |  |
| 5.4.3, Table 12 | A read after a write to the same address gets the new data or status 0xA, never the old data | `hbf_wr_core`, `hbf_route`, `hbf_rd_core` | being written |  |
| 5.4.1, 11.5.2.5 | Collects 4 KiB from any mix of pieces; a time limit set by the host ends an unfinished page with 0x5 | `hbf_wr_core` | being written |  |
| 11.5.2.4 | Publishes how many 4 KiB units may wait and refuses more with 0x4 | `hbf_wr_core`, `hbf_csr` | being written |  |
| 11.5.2.2, 11.5.2.6 | Pages of a block in order: 0x2 for a page already written, 0x6 for one that is skipped | `hbf_wr_core`, `hbf_blk` | being written |  |
| 11.5.2.7 | A failed program is answered with 0x7, everything behind it with 0x6, and the block can be written again from page 0 | `hbf_wr_core`, `hbf_blk` | being written |  |
| 5.4.1 | The answer to a write comes only after the page is in the flash | `hbf_wr_core` | being written |  |
| 4.4, Table 33 | Error correction for less than one lost bit in 1e16 | `bch_enc`, `bch_dec`, `hbf_ecc_dec` | built |  |
| 4.4 | Commands and data for the core dies: sense, program, erase, scheduling | `hbf_cmd`, `hbf_rd_sense`, `hbf_wr_core` | being written |  |
| 4.1, 4.4, 11.5 | Counts the reads of every block, warns the host, lets it read the count | `hbf_blk`, `hbf_csr` | built |  |
| 4.1, 11.5.2.8 | Replaces bad blocks by spare ones; without a spare the block is retired and reported | `hbf_blk` | built |  |
| 5.2.4.7, 11.5.1.8 | Bitmap of retired blocks, also after a loss of power (ADMIN 0x0A) | `hbf_blk`, `hbf_csr`, `hbf_boot` | built |  |
| 11.4 | Wear levelling by the base die or by the host | `hbf_blk` | built |  |
| 5.2.4.6, 11.4.1 | Zones that the host can swap (ADMIN 0x08), erase cycles per zone | `hbf_blk`, `hbf_csr` | built |  |
| 11.5, Table 33 | The host rewrites data every 24 hours or after too many reads; here the old copy stays readable meanwhile | `hbf_blk`, `hbf_wr_core` | being written |  |
| 4.4, 7.4 | Starts the core dies after power-up, finds factory marks, restores the tables | `hbf_boot` | built |  |
| 4.1, 4.4 | Finds failed through-silicon vias and maps spare ones |  | left out | Needs the maker's via map and test structures; nothing about them is public. |
| 5.2.4.1, 5.2.4.2 | Set Feature and Get Feature (0x01, 0x02) | `hbf_csr` | built |  |
| 5.2.4.3, 12.2 | Secure Erase of a channel or of zones (0x03), data in buffers included | `hbf_csr`, `hbf_blk`, `hbf_wr_core` | being written |  |
| 5.2.4.4 | Log pages (0x04): health, errors, link errors, telemetry | `hbf_csr`, `hbf_log` | built |  |
| 5.2.4.5, 8.9 | Built-in self test (0x07) |  | left out | The command is decoded and refused; the test patterns belong to the maker's memory and wafer test. |
| Table 9 | UCIe error counters (0x09) | `hbf_csr`, `ucie_adapter` | built |  |
| 5.2.4.8, 5.2.4.9 | Registers through the main band (0x20) | `hbf_csr` | built |  |
| 5.7 | Registers that tell the host dies, planes, pages and the interleaving | `hbf_csr` | built |  |
| 5.9.2, Table 16 | Registers of a channel: capability, control, status, reset, temperature, timers, wear, capacity | `hbf_csr` | built |  |
| 5.9.1, Table 15 | Registers that work before the core supplies are on | `hbf_aon` | built |  |
| 5.8 | Register access over the UCIe sideband, vendor messages | `hbf_sbreg` | built |  |
| Table 11 | Interrupt to the host | `hbf_csr`, `hbf_log` | built |  |
| 7.3 | Two reset pins with a glitch filter; a reset loses no page that was answered | `hbf_rst`, `hbf_blk` | built |  |
| 5.9.2.5 | Resets by register: PHY and adapter, link, channel | `hbf_rst`, `hbf_csr` | built |  |
| 7.4, 7.5 | Power-up in eleven steps: voltage list, voltages ready, second reset, start of the dies, READY | `hbf_aon`, `hbf_rst`, `hbf_boot` | built |  |
| 5.9.2.3, 5.9.2.4, 7.6 | Orderly stop: finishes what is under way and saves the tables | `hbf_boot`, `hbf_wr_core` | being written |  |
| 9.2, Table 34 | Normal, light, severe, shutdown with programmable limits | `hbf_therm` | built |  |
| 4.5.2, 9.2 | CATTRIP pin and its sticky bit | `hbf_therm`, `hbf_aon` | built |  |
| 4.1, 8.3 to 8.7 | IEEE 1500 port and direct-access port |  | left out | Production test and debug; the wrapper depends on the maker's test plan. |
| 8.8 | Firmware download |  | left out | This base die has no firmware: every function above is a circuit. |
| 12 | Encryption, power-on erase |  | left out | Optional. Secure Erase is built. |
| 10.1 to 10.3 | 16 x 10.975 mm, four groups of four UCIe modules at one edge |  | part | Floor plan only; blocks are laid out one by one. |

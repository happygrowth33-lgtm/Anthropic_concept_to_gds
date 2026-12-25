> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# The whole HBF base die with its real parts (owner **join**, tests tb/hbf_stack, results results/hbf_stack_*.json)

S = $S, M = this repository. You start when the parts are finished: `hbf_channel` (owner top) and `hbf_base_die` (owner die), each tested by its owner, the die so far with a stand-in for the channel.
Read `common.md`, `hbf_die.md`, `hbf_die_errata.md`, all `notes_hbf_*.md`, `notes_ecc.md`, `notes_link.md`, `notes_ucie_a.md` or what the adapter engineer left, `facts_figures.md`, `facts_bumpmap.md`, the RTL in `M/rtl/hbf`, `M/rtl/link`, the adapter, then `tb/hbf_die`, `tb/hbf_top`, `tb/hbf_client`.

## Your job
1. **Put them together**: `hbf_base_die` with the real `hbf_channel` in every channel; core dies = `nand_full`; host = the real NPU end of the link (`hbf_link_host`, the same adapter, `hbf_sbreg_host`), between the RDIs the behavioural PHY of `tb/hbf_die`. NPU and HBF meet only there: check in the hierarchy that no other signal crosses.
   One channel first, flat; then sixteen with one hierarchical Verilator block (recipe: `$S/ucie_reg/run_stack.sh`). At most one such build at a time; delete the object folder when done.
2. **The headline number, measured with nothing left out**: sixteen channels, 4 KiB reads on all 64 ports at once, tR 2 us, 128 planes, start-up done, scrambling, error correction, table look-up, log, thermal control, link and adapter in the path, every byte compared, raw bit errors on. Bytes counted at the NPU end of the link in a stated steady window:
   TB/s of the stack, slowest and fastest channel. The specification asks for 3.072 TB/s. Then tR 3 us (planes are the limit: expect about 2.79), and 8 modules.
3. **Life of a stack through its pins only** (host program of `tb/hbf_client/host.py`, or your own if that is not there): power-up of figure 31 step by step over the sideband, READY, first start of new core dies, load weights on all sixteen channels, stream, refresh one block per channel with KEEP while streaming, a lost page that is found by the interrupt,
   read from the log and rewritten, spare block used, spares used up, orderly stop, power cut, power-up again: which data are there. Heat: light throttling at the set temperature, severe, shutdown with link error, CATTRIP.
4. **One channel in trouble, fifteen at full rate**: reset of each type, link broken in the middle of a flit and trained again, channel that never gets ready, a host port that takes nothing. The other fifteen must not lose a byte per second.
5. **Requirement table**: `$S/dev5/ontology/hbf_requirements.toml` lists 50 requirements of the specification with the module that builds each. For every one that is not left out: which test shows it (`file.json#key`, key exactly as in the result file of its owner or of yours, "a::b" for entry b inside a)? Write the list into `$S/work_hbf_join/tests.toml`
   (`id = ["file.json#key", ...]`). What is not shown by any test gets one, or is named as open. Do not change the file in dev5.
6. Fix what does not fit. Defects in a part whose owner has finished: smallest right change, its own tests again, listed in your report. At least 10 planted bugs at the borders between the blocks; each must be caught.

Report: what the die delivers and what was in the path when it was measured; what is still a model (core dies, PHY); what does not work. Notes `docs/notes/notes_hbf_join.md`.

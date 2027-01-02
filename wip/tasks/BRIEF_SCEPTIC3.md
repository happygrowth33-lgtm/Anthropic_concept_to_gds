# Brief: independent second look at processor, DMA, step tables with their reference, and the complete base die (26 December 2026)

Read first: `$S/dbg/soc/BRIEF.md` sections 1 to 6 (task of the owner, places, rules, what "done" means), `$S/dbg/soc/RESTART.md` (rules for the machine and for stopping processes), `$S/dbg/soc/tasks/sceptic.md` (how a sceptic works), `$S/dbg/soc/BRIEF2.md` section 4, and the decisions D1 to D10 in `$S/dbg/soc/mail/round2.md`.
`S=$S`, `P=$S/push_new` (today's main, read only). Take times from `date -u`.
Your question: **may these circuits and programs go into the repository as "built and tested", with which limits, and what in the reports would mislead the owner?** The engineers have ended; their files stay as they are. You repair small errors in your own copy and hand them over as a patch; for larger ones the smallest test and a patch.
A green bench proves nothing until you have seen it red for the right reason.

## Where to work
- Never write into the engineers' copies. Copy what you need (about 100 MB at most) into your work folder and plant your faults there. `export PATH=$S/eda/bin:$PATH` before every simulation.
- Heavy commands through `$S/dbg/slot`: `$S/dbg/soc/work_ctl/sceptic`, `$S/dbg/soc/work_dma/sceptic`, `$S/dbg/soc/work_ref/sceptic` (places 2, 3, 5 for these three), `$S/dbg/chip/one_work/sceptic` (places 0, 1). One job at a time per person, JOBS=1, at most 3 GB. Runs below 20 seconds need no place. Disk: at most 300 MB each, 6 GB are free for everybody.
- Mail files `$S/dbg/soc/mail/{ctl,dma,ref}.md`, `$S/dbg/chip/mail_one.md` (create it): append what you find as you find it.
- Never commit, push, stash or reset. Before stopping a process read its command line; never hand the output of a search to `kill`.

## A. ctl:sceptic, the RISC-V controller and its program
Reports: `$S/dbg/soc/work_ctl/{DESIGNER,CHECKER}_REPORT_FINAL.md` and the report of the second round (newest file in `$S/dbg/soc/work_ctl/`); page `$S/dbg/soc/ctl/docs/design/ctl.md`; circuits, program and bench `$S/dbg/soc/ctl/{rtl/soc,sw/ctl,tb/soc/ctl}`. The owner asked: "is there cpu or bus at system now ?", "Check all is really done with risc c cpu".
1. Build the complete tile from the final files (core RV32MFast, BranchTargetALU 0, WritebackStage 0, program with `flash_ready`). Three seeds of the tests that decide: boot four ways on both dies, damaged programs, step tables with random answers, events, flash care.
2. The planted faults of the circuit that were missed or never played (4, 32, 42, 50, 51, 52), and the seven program faults that were not played to an end.
3. The rule "nothing before the links are up": try to break it (link lost between the question and the copy, after a repeated step, one stack up and one not, a channel reset under a play).
4. The core is unmodified Ibex with other settings: which of its own tests or proofs exist for exactly these settings, what did `tb/isa` cover (instructions, exceptions, interrupts in the middle of a load, sleep)? Name the holes.
5. Clock: 600 MHz between registers after the clock tree, 534 MHz at the memory pins at the typical corner. At the slow corner? With what the memories really need? Is 500 MHz safe, and if not, what does 400 MHz cost the models (cycles per record, `studies/soc_arch/play.py`)?
6. What does the program still not do that soc.md 13 asks for (answers to the host, admission, sampling, saving a context, drafts, faults)? A table: done and tested, written and not tested, missing.

## B. dma:sceptic, the DMA of the compute die
Reports: `$S/dbg/soc/work_dma/{DESIGNER,CHECKER}_REPORT_FINAL.md` and the report of the second round; page `$S/dbg/soc/dma/docs/design/dma.md`; circuits and bench `$S/dbg/soc/dma/{rtl,tb/soc/dma}`. The owner asked: "I think dma feature is needed as well for real performance".
1. With the final files: rates again on your own count (flash to HBM, HBM to flash with 64 and 128 programs, weights beside a copy), function runs with seeds that nobody has used, the planted faults, `reply` above all.
2. Switched off, is the strip today's in every cycle? What do the ten runs and the proofs compare, what not? Do it block by block with formal means where it is cheap.
3. The bound for a late page (reserve 4,000 cycles plus a read; HBM takes a read within 256 cycles): is it proved, simulated or hoped? `W/hold/hold_w.patch`. What happens to the flash and to the data when the bound breaks?
4. A lost link, a channel reset and a reset of the strip under a copy: which words can be wrong with a good answer (dma.md, table "No command before the link"), and does the program of the controller avoid all of them?
5. **What does the DMA bring?** Calculate for both models what it is needed for (writing worn blocks again, paging of keys and values, loading a model, saving a context): bytes per second needed and reached, and tokens per second with and without it. This is the sentence that the owner will read.
6. The DMA and the bound for a late channel (`$S/dbg/soc/late`) change the same modules: does the joined version (`$S/dbg/soc/late/rtl`) pass both benches?

## C. ref:sceptic, step tables from model files and the exact reference
Reports in `$S/dbg/soc/work_ref/`; page `$S/dbg/soc/ref/docs/design/tables.md`; programs `$S/dbg/soc/ref/{tools/soc,tb/soc/ref}`. They give the program of the small compute die and the right answer for every word; a mistake here would make a wrong circuit look right.
1. Designer and checker have calculated the same bits: did they share anything (functions of `records.py`, `rules.py`, formulas copied from each other)? Write the smallest part again from the text of soc.md 5 to 9 alone (one matrix, one attention record, one layer of experts) and compare.
2. Compare the reference with the real circuits where both exist: `attn_tile` (`tb/attn`), `norm_rope_q8`, `router_top4`, `expert_engine` with its flash: same bits?
3. The real models at 128 requests, M4 and V4.1-Flash: which files are complete, how long do steps take by the time model, what of the model is missing (index of pooled keys, drafts, sampling)?
4. Decisions D1, D2, D4, D7: are they in, and does the checker of the tables prove D4 (same tags for all tiles that share a mask)?
5. Does it use what the engine can really do: registers live (3,4), background (1,2), lead 2 for M4 (`$S/dbg/soc/mail/sim.md`)?

## D. base:sceptic, the complete base die with all 16 real channels
Report of the run: `$S/dbg/chip/one_work/` (newest report), log `one_work/logs/whole16_fast_s1_again.log`, bench `$S/dbg/chip/one/tb/hbf_die`. The owner asked: "Did you test full chip level including two die test ?"
1. What has really run: which files, which sizes (16 planes, short flash times), which parts are forced or replaced (clock handed over by force, decoder, core dies)? Compare the hashes with `$P/rtl`. Write the three sentences that the owner may read, and the one that must not be written.
2. Does the bench see faults? Plant five of different kinds with 2 channels (channels exchanged at the die level, one interrupt lost, a reset that reaches the neighbour, a wrong word from one channel only, heat limit ignored) and show that `whole` turns red.
3. The bench repairs (`$S/dbg/chip/one_work/die_bench.patch`) and `$S/dbg/chip/two_work/prop/phy_model_damage.patch`: right, and which stored results do they make older?
4. `fast` flash times: what would the usual ones show in addition? Is there a cheap run that covers it (2 channels, 128 planes)?
5. 3.07 TB/s with 16 real channels has never been measured in one simulation: 16 channels with stand-in flash give 3,509.9 GB/s, one real channel 219.4, two real channels with both dies 217 each. Which parts are shared between channels and could still slow all 16 down (supply of commands, heat control, always-on part, sideband)? Read and say.

## End
Three and a half hours after your start; first results in the mail file as they come. Final answer as plain text, at most about 1,300 words: (1) verdict in five lines that the owner can read; (2) table: statement, holds / holds with a limit / wrong, proof (command, log); (3) faults with file, line, smallest test, patch; (4) what may be printed and what not; (5) not done, with the command. Never report a number that you have not seen in a log of your own.

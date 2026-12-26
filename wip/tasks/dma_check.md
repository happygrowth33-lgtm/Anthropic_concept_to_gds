# Task: checker of the DMA
Work copy `$S/dbg/soc/dma` (you own `tb/soc/dma/`), work folder `$S/dbg/soc/work_dma`, mail file `$S/dbg/soc/mail/dma.md`. The designer works at the same time in `rtl/`.

Read BRIEF sections 2 and 7, soc.md 6.5, 8, 11.2, `docs/hbf_base_die.md`, the headers of the blocks named in `$S/dbg/soc/tasks/dma_design.md`. Write the reference from the meaning of the commands: two memories (flash pages of the channel, HBM words of the port) and what every command must do to them.
The bench has to show, or to refute:
1. **Contents:** random mixes of all commands (single, lists, windows, errors, empty and longest counts, neighbouring and overlapping places where the rules allow it) leave both memories exactly as the reference says; every command is answered once; no word is written that nobody ordered.
2. **The stream of weights is untouched:** the same words in the same order at the tiles, with copies beside it, with random stalls of HBM, link and flash; with the DMA idle not one cycle of difference to the old circuit (old and new strip side by side).
3. **Rules of the flash:** pages of a block are programmed in order, never two programs on one plane at a time, nothing starts that cannot end before the window closes, KEEP is used so that a page can be read during its rewrite and never gives old data after the answer.
4. **Faults:** a page that cannot be read, a program that fails, a command with an impossible address, reset in the middle, link that stops for a while: reported once with the right page, nothing else harmed.
5. **Joined with the real base die channel** (`rtl/hbf/hbf_channel.sv` with its flash model, through both link ends if the two-die bench allows it): load a small model from HBM into flash, read it back as weights, rewrite worn blocks in a window while other blocks are read.
6. **Rates, measured** (the list at the end of the designer's task). Write them to `$S/dbg/soc/work_dma/rates.json`.
7. At least 10 planted faults, every one caught.
End by 14:30 UTC.

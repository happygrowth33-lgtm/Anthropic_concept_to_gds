# Task: checker of the HBF side (processor and copies in the base die)
Work copy `$S/dbg/soc/hbf` (you own `tb/soc/hbf/`), work folder `$S/dbg/soc/work_hbf`, mail file `$S/dbg/soc/mail/hbf.md`. The designer works at the same time (task sheet `$S/dbg/soc/tasks/hbf_design.md`, read it).

1. While the designer writes the decision page, make your own list from the specification (`$S/spec/spec.txt`): every sentence that demands, allows or forbids a processor, firmware, copies, refresh, self test or firmware download in the base die, with line numbers; and from the RTL: which circuit does each job today, or nobody. Then compare both lists and settle the differences in the mail file.
2. Recalculate the numbers of the decision page on your own (rewrites per second from reads per block and pages per block, link and HBM load, planes that are busy with programs, energy). Say where the recommendation would tip.
3. Bench for what gets built: base-die channel with its real circuits (`rtl/hbf/hbf_channel.sv`) and the new parts; reference = contents of the flash as the host may see them.
   Copy engine: pages of worn blocks move while other blocks are read at full rate, window opened and closed at any time, failing programs, pages that cannot be corrected, power loss in the middle (after the next start old or new contents, never a mix that says "good"), host writes to the same block, no difference of a single cycle for the NPU while the window is closed.
   Processor: held in reset for ever = the die works as today; hanging program = the die works as today; firmware download with a damaged image keeps the old one; registers of all 16 channels reached; temperature alarm.
4. At least 10 planted faults, every one caught.
End by 14:30 UTC.

# Task: processor and DMA on the HBF side (base die): check, decide with numbers, build what is justified
Work copy `$S/dbg/soc/hbf`, work folder `$S/dbg/soc/work_hbf`, mail file `$S/dbg/soc/mail/hbf.md`. A checker works beside you (`tb/soc/hbf/`). The owner asks: "how about hbf side cpu & dma check this as well".

Read first: `docs/hbf_base_die.md`, `docs/hbf_spec_coverage.md`, `docs/design/round2.md`, `docs/design/hbf_die_errata.md` (T3, K10, points on refresh), `rtl/hbf/{hbf_base_die,hbf_base_die_ch,hbf_channel,hbf_route,hbf_blk,hbf_boot,hbf_csr,hbf_therm,hbf_sbreg,hbf_die_aon}.sv` (headers);
specification `$S/spec/spec.txt`: duties of the base die (l. 690 to 712), firmware and temperature (l. 812 to 822), controller and firmware (l. 3836 to 3846), firmware download (8.8, l. 4436 to 4520), self test by software (l. 4540 to 4580), wear levelling and "no garbage collection" (11.4, l. 4952 to 4990), refresh by the host (11.5, l. 4984 to 5110), address of a block (5.7).

Part 1, within the first hour, `docs/design/hbf_ctl.md`:
- a table: every job that a processor or a DMA could do in the base die; who does it today (which circuit, or nobody); what the specification demands (line); how fast it must be; fixed circuit, processor or neither, and why. Nothing that carries read data may depend on a program.
- Copies inside the base die: rewriting a block today means read over the link, write over the link. Calculate for M4 and V4.1-Flash (rewrites 0.8 to 3.4 GB/s per stack) what a copy engine beside the flash would save: link, HBM, energy, time; what it would cost (area, buffers), what it cannot solve (a program blocks its plane for 75 us wherever the data come from; the base die does not know the NPU's pauses unless told),
  and whether the specification allows it (vendor command; the host stays responsible). Compare with the DMA on the compute die (task sheet `dma_design.md`).
- Recommendation in five lines that the owner can decide on.
Part 2, build:
- **Processor of the base die**: the same core as on the compute die (`$S/dbg/soc/ctl`, `rtl/soc/ctl_core.sv`, parameter PKT = 0; its designer writes into your mail file when it can be used). `rtl/hbf/hbf_mcu.sv`: RAM, ROM, bridge to the existing registers of the 16 channels and of the always-on part, temperatures, interrupt causes, firmware download with check sum into a second image, self test by software, log.
  It must be possible to hold it in reset for ever without losing any function that the die has today. Do not change frozen files: put it beside them and write the connections in the die's top as a patch.
- **Copy engine** `rtl/hbf/hbf_copy.sv`, if part 1 speaks for it: sits between the link end and the ports of `hbf_channel` as the lowest of the requesters, reads a page with correction, writes it with KEEP to the same address, several planes at a time, only while the host's window is open, errors to the log. If part 1 speaks against it, do not build it and say so clearly.
Requirements: reads of the NPU lose nothing while the window is closed (cycle-exact with the old channel); a page that cannot be corrected is never written as good.
End by 14:30 UTC with what stands then.

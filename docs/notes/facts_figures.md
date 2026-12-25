> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# What the figures of the specification say (read from the pictures of the PDF by the coordinator, 25 Dec 03:40 UTC)

The text file `$S/spec/spec.txt` has no pictures. These are the ones that matter for the RTL; the PDF is `$S/spec_pdf/hbf.pdf` (page numbers = printed ones),
rendered pages in `$S/spec_pdf/fig/`.

**Figure 31, power-up (p. 83).** Numbers in circles run one ahead of the list on p. 84 from step 7 on.
1. VCCAON, VCCIO, VPLL rise. 2. REFCLK starts. 3. **RESETSB_n is high before**, gets one low pulse now, stays high. 4. sideband handshake. 5, 6. host reads the voltage list.
7. VCCE, then VCCQ, VCCT, then VPPH, VPPL rise. 8. host writes "voltages ready" over the sideband.
9. **RESETBD_n has been HIGH all the time from step 1 on and gets its only low pulse here.** 10. core-die operations. 11. READY rises.
- So RESETBD_n = high does *not* mean "out of reset": from power-up (RESETSB_n pulse) until the first pulse on RESETBD_n is over, the channels have to be held in reset by a flag of the always-on part, otherwise
  their registers start undefined, without supply. The same after the core rails were away.
- CATTRIP: undefined until the RESETSB_n pulse has begun, low from then on, valid at the end of step 10, just before or together with READY.
- READY: low from the RESETSB_n pulse on.

**Figure 32, power-down (p. 85).** VPPL and VPPH fall first, then VCCT, VCCQ and VCCE; they reach zero in the order VPPL, VPPH, VCCT, VCCQ, VCCE. All of it is the host's doing and no pin or command
announces it: the host has to stop the channels before (EN = 0, wait for SHST = 2). Nothing to build, but a test: supplies away after an orderly stop, and without one.

**Figure 36, throttling (p. 108).** Heating: full rate up to LTT, light from LTT to STT, severe from STT to shutdown, then nothing. Cooling: **severe ends at LTT and becomes light, light ends at RTT.**
Drawn levels by eye: light about 50 %, severe about 17 % of the full rate. The text (l. 4672-4684) lets no command pass in severe; the text goes first, the picture says "limited service".

**Figure 10, packet types of the sideband (p. 28).** 00000 / 00001 32-bit memory read / write, 00010 / 00011 32-bit DMS register read / write, 00100 / 00101 32-bit configuration read / write,
01000 / 01001 64-bit memory read / write, 01010 / 01011 64-bit DMS register read / write, 01100 / 01101 64-bit configuration read / write, 10000 completion without data, 10001 completion with 32 bits,
10010 message without data, **10011 HBF vendor specific**, 10111 / 11000 management port message without / with data, 11001 completion with 64 bits, 11011 message with 64 bits, everything else reserved.

**Figure 4, striping (p. 23).** Example with 4 dies of 16 banks: the low bits of the 4 KiB unit are the bank, the next two the die; dies 0 and 2 stand on core-die channel 0, dies 1 and 3 on channel 1. "It is up to
the HBF Base die architecture" (p. 22). Ours: plane = low 7 bits of the page; for the host's formula in 5.7 die = plane[6:5], bank = plane[4:0]. Every die is wired to both core-die channels, plane p uses channel p[0]:
this is inside the die and not visible to the host.

**Figure 1 (p. 17)** names the blocks that all 16 channels share: DA port, TSV repair, IEEE 1500, IEEE 1149.1, BIST. **Figure 37** (bump map): `facts_bumpmap.md`.

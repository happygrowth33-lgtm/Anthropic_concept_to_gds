<!-- Part of docs/hbf_sg3_plan.md, section 5. tools/filldoc.py puts it in. -->

### The adapter

The adapter stands between the protocol layer and the PHY. It makes sure that every flit reaches the other die exactly once, undamaged and in order.

- **Check sums.** Of the 256 bytes of a flit, 250 belong to the protocol layer. The adapter fills in the other six: a header of 2 bytes, and a check sum (CRC) of 2 bytes for each half.
- **Numbers.** Flits are numbered from 1 to 255, over and over. The header has room for one number only: that of the flit itself, or that of the last good flit from the other side. A flit that vanishes without a trace could therefore go unnoticed. That is why our adapter also includes the number of each flit in its check sums. This is our own addition to UCIe, and the two dies agree on it when the link starts. With plain UCIe flits, all 20 test runs with lost flits and all 20 with doubled flits let wrong data through; with the added number, none did.
- **Repeats.** The receiver passes a flit on at once and takes it back one cycle later if a check sum or the number is wrong. Then it asks for a repeat. The sender keeps up to 64 flits and sends everything after the last good one again. If this request is lost as well, a timer starts the repeat. If repeating does not help, the link is trained once more, and after that it reports an error.
- **Speed.** The two adapters add 3 cycles to the delay from one die to the other. One flit gets through in every cycle as long as PHY and wires take no more than 24 cycles one way. Beyond that, the buffer of 64 flits is too small.
- **How often.** At a bit error rate of 10⁻¹⁵, a module has to repeat flits about once every 8 minutes in each direction (calculated).

**Tests.** {{tests.adapter}} tests pass: {{tests.func}} with two adapters facing each other, {{tests.link_func}} with the protocol layer on top, {{tests.link_bw}} for the speed. They damage, lose and double flits, and reset or retrain the link at any moment. The tests found {{bugs.adapter}} planted faults. With other random start values of the registers (`SEED=1` to `7`), one or two of the 45 fail in each run (repeat of 2 January 2027); the cause is being looked for, see [HANDOVER.md](../HANDOVER.md), section 6.

**Area and clock.** After synthesis for 7 nm, without wires, an adapter takes {{adapter.area}} and reaches {{adapter.clock}} in the typical corner. The buffer for repeats, a RAM of {{adapter.ram}}, comes on top.

**Not checked yet.** The layout of the header, the rules for the numbers and the polynomial of the CRC were written from memory and have not been compared with the text of the UCIe specification. They all stand in one file, `rtl/ucie/ucie_adapter_pkg.sv`, where they can be corrected. The power-saving states L1 and L2, LinkReset, LinkDisable and tests of the link during operation are not built.

### The PHY

The PHY is put aside for now. In all runs, a model takes its place: it delays the flits and damages or loses some of them. Its digital part was begun (spreading the bytes over 64 lanes, scrambling, link training, replacing faulty lanes); the unfinished files are `ucie_logphy*.sv`, `ucie_phy_pkg.sv` and `ucie_sideband_*.sv` in `rtl/ucie/`. The analog transceivers are not designed.

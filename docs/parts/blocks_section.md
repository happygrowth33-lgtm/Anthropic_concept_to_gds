<!-- Part of docs/hbf_sg3_plan.md, section 4. tools/filldoc.py puts it in. -->

The host side is the read lane of the compute die ([npu_hbf_design.md](../npu_hbf_design.md), section 7). The base die is a circuit of our own, too. On 26 December 2026 it stands like this:

- **Written in RTL:** 16 channels with read path, error correction, write path, block management, registers and logs, start-up and heat control, the part that is always on, and the UCIe link down to the adapter (section 5).
- **Passed on 26 December:** the complete base die with all 16 real channels at once, at small sizes and with short flash times. 55.7 MB were written, 47.3 MB read back and compared, none wrong, while three channels were reset. A generator of traffic plays the compute die.
- **Under way:** most of the planted faults, a register stage each for the two connections between blocks that are too slow for 1 GHz, and the layouts. The circuits of a channel are frozen: only wrong data or a dead channel may change them.
- **Not started:** test port (IEEE 1500), self test, spare vertical connections.
- **Put aside:** the UCIe PHY. A model takes its place.

Where to read on:

- [block_status.md](../../docs/block_status.md) shows the state of every block, from the package down to the hard macros.
- [hbf_base_die.md](../hbf_base_die.md) explains what the blocks do, and gives their area and clock.
- [hbf_spec_coverage.md](../hbf_spec_coverage.md) lists 50 requirements of the specification, each with the module that should meet it and the state of its tests.
- [REVIEW.md](../../REVIEW.md), section 2, names the files and the stored results of every block, on the NPU side as well.

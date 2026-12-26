> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> The bench described here, tb/whole, was never made. What came in its place: [chip_level.md](../handover/chip_level.md).
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# Whole channel: every real block of one HBF channel in one simulation (folder tb/whole, results/whole_*.json)

So far each block was tested against models of its neighbours, and the headline number (3.07 TB/s per stack) comes from `tb/tb_m4.sv`: the NPU slice against a behavioural
flash channel (`tb/hbf_ch_model.sv`) and a crude HBM (`tb/hbm_model.sv`). This bench replaces both by the real blocks. Only the NAND cells, the HBM4 devices and the analog part of the UCIe PHYs stay models.

    NPU die                                                   | HBF base die                              | core dies
    m4_slice (4 read lanes, HBM staging, two FP4 tiles)       |                                           |
      |  AXI, 4 ports                                         |                                           |
      +--> hbf_link_host --> adapter --> logical PHY ==bumps==+==> logical PHY --> adapter --> hbf_link_dev --> hbf_channel --> NAND model
      |      (flits)        (CRC, retry)  (64 lanes)          |                                                (ECC, buffers, CSR)  (tR, planes, raw bit errors)
      |  256-byte words                                       |
      +--> adapter --> hbm_ctrl --> HBM4 model (8 pseudo-channels: 64 HBF channels share 8 stacks x 64 pseudo-channels)

Read `common.md`, `verify.md`, the notes of all blocks (`notes_hbf*.md`, `notes_link.md`, `notes_ucie*.md`, `notes_hbm.md`, `notes_ecc.md`). Work in the clone `$S/whole_repo`
(yours alone; it holds the newest version of everything). Never git commit or push.

## Build
- `tb/whole/tb_whole.sv`, `test_whole.py`, `run.py`: everything above, the token side of the bench as in `tb/tb_m4.sv` (parts announced in flash order, tokens after the attention gap), weights written into the NAND model
  through your own encoder or the one of `tb/hbf`, results compared bit by bit with `tb/m4.py`.
- An adapter between the 256-byte word port of `weight_stage` and `hbm_ctrl` if they do not fit directly (own file `rtl/hbm_port.sv`, small, synthesisable). Attention traffic to the same pseudo-channels comes from a generator
  with the rate and burst shape that `model/package_model.py` gives for the baseline.
- Glue only where needed: if two blocks do not fit together, find out which one departs from the specification or from its brief, change that one, run its own tests again, and list the change.
- The way between the dies is RTL on both sides: `rtl/ucie/` (adapter and logical PHY) joined by the lane model of `tb/ucie/d2d_rtl.sv` (skew, bit errors, delay of the analog part). `tb/link/d2d_model.sv` has the same ports and stays
  as a parameter for quick runs. The owner of the project requires that NPU and HBF meet only through UCIe: no signal may cross between the two dies any other way (check this in the hierarchy and say so).

## Measure (full-size MiniMax M4 experts, 4 layers x 8 experts, as in results/m4_ROWS2_HA_W17_gap_a.json; then DeepSeek-V4.1-Flash)
1. 128 planes per channel, tR 2 us and 3 us; attention gap 0 and 0.235; staging on and off: sustained GB/s per channel, share through HBM, latency of a page from request to last beat, outstanding commands, link use.
   The old bench gave 192.0 / 164.9 / 192.0 GB/s (2 us; gap 0 / 0.235 without / with HBM) and 162.2 GB/s (3 us, 0.235, with HBM). Explain every difference.
2. The same with raw bit errors at the rate the ECC is made for, and at ten times that rate: retries, bandwidth, no wrong result.
3. A block refreshed in the background (24 h retention and read disturb: writes of 0.8 to 3.4 GB/s per stack; corrected on 26 December: 5.7 for M4 and 4.6 for V4.1-Flash at full speed, 1.2 and 1.0 at the heat limit) while the experts stream: cost in bandwidth, longest wait of a read.
4. Refresh of the HBM4 devices on: does the ring still get its 205 GB/s? If not, which rate, and what does the stream do then.
5. A soak: 20 minutes of wall time or more in pieces, random gaps, stalls on every port, errors on; no hang, no protocol error, every result right.

6. The whole stack. The owner of the project requires that NPU and HBF meet only through UCIe and asked how many modules the base die needs (specification: 16 x UCIe-A x64 at 32 GT/s). `$S/ucie/` already runs sixteen modules side by side
   (`tb_stack.sv`, one hierarchical Verilator block `ucie_module`, read lanes + link + behavioural flash channel; results `stack.jsonl`). Do the same with the real `hbf_channel` behind each device end and, on the NPU side, the lanes and the staging circuit
   (no multipliers): 16 modules, 2 us and 3 us: TB/s of the stack, slowest and fastest channel. This replaces "one channel times 16".

Keep single simulations short (two layers where that is enough); the machine has four processors. Results in `results/whole_channel.json` with the command for each number. Plant ten bugs in the glue and at the block boundaries
(swapped lanes, wrong tag width, credits off by one, wrong address bit, ECC result ignored, ...); each must be caught.

## Report
What the whole channel really delivers against 192 GB/s, where every lost GB/s goes, what still is a model and how optimistic it is, and the changes you made to blocks. `docs/notes/notes_whole.md` as in `common.md`.

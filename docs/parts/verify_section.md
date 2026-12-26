<!-- Part of docs/npu_hbf_design.md, section 8. tools/filldoc.py puts it in. -->

- **What is a circuit and what is a model.** In the runs that gave the speeds of the NPU, everything from the read lanes to the FP4 tiles is the circuit. One behavioral model stands for the whole flash side, link included (`tb/hbf_ch_model.sv`), another one for HBM. The read path of the base die has been run as a circuit, with the NPU's read lanes at its ports and a model only for the NAND: 192.0 GB/s per channel at a tR of 2 µs, 174.6 GB/s at 3 µs (`results/hbf_read_bandwidth.json`).
- **A whole step is calculated.** The model of one channel agrees with all {{check.runs}} RTL runs within {{check.worst}} %, {{check.mean}} % on average (`model/package_model.py --check`). `model/whole_step.py` builds a step from it, with all work in its real order: attention, routing, HBM, and what lies between two steps. A first simulation of whole steps gives less ([README](../../README.md#results-so-far)).
- **Heat is calculated three times.** `model/heat.py` contains two methods, which agree for a stack that stands alone. A separate program for the whole package ([model/heat_3d.py](../../model/heat_3d.py)) gives the same speed with the same inputs. With its own, less favorable inputs, it gives {{third.16}} TB/s instead of {{heat.16.mid}}, with every value at its middle ([heat.md](../heat.md)). Section 1 names the middle of random draws instead, {{third.half}} and {{heat.16}}. Nothing is measured.
- **References of our own.** Every block is compared with a reference that shares no code with the circuit, in most cases written in Python and bit for bit. The tests are written with cocotb and run on Verilator.
- **Random traffic.** Each block runs with several seeds, with stalls in random places, reads that fail, flits that get lost, and resets in the middle of the work.
- **Real sizes.** The experts of nine models ran through the weight path at their real size, with random numbers as weights. Every result was exactly right (section 11).
- **Gates.** The netlists after routing were simulated in place of the RTL, for the INT4/INT8 row in all three processes and for our own layouts of the read lane in 7 and 2 nm. There was no difference.
- **HBM4 commands.** A second rule checker, written separately, went through every command of the long runs of the HBM4 controller. It found no violation, and no word was wrong.
- **Planted faults.** One fault at a time is put into the circuit, and the tests must notice it. The stored runs found {{bugs.attn}} in the FP8 attention tile, and {{bugs.vec}} in SwiGLU, norm, block choice and routing. In the read path of the base die {{bugs.read}} have been tried so far, and all of these were found. In error correction they found {{bugs.ecc}}; the one left only costs power. In the UCIe adapter they found {{bugs.adapter}}.

[block_status.md](../../docs/block_status.md) shows the state of every block, with its tests, planted faults and layout.

**Under way**

- Every block gets an independent check, with a second reference and a second test bench. For error correction, this is an encoder and a decoder in C++; it has found no wrong answer so far. The checks of the other blocks are not finished.
- Reviewers read the whole design, starting from a clean copy of the repository. Their reports go into [reviews/](../../reviews/README.md).

**What has not been verified**

- The final version of the base die beyond small sizes. One channel with all its real parts has passed all 35 tests on the final files, a random mixture of all commands among them, but at a small size and with one random start each. It also reads at the full rate with 128 planes. Only 2 of its 62 planted faults have been tried on these files; both were found.
- A whole stack, the whole chip or a whole step in one simulation. The largest runs are the complete base die with all 16 real channels at small sizes (55.7 MB written, 47.3 MB read back, none wrong, while three channels were reset; a generator of traffic in place of the compute die), 16 channels at full speed through the real adapters and the link ends of both dies (3,509 GB/s; with stand-ins for the flash channels, and the PHY is a model), one flash channel with all its real parts, and an expert engine with 4 channels whose tiles were stand-ins without arithmetic (2 channels of 4 rows with the real ones). On 26 December: both dies together with 2 of the 16 channels, at small sizes with all sums and at the timing of the product without arithmetic (a second engineer is checking them), and one channel of both dies at the size of the product with whole expert layers of both models ([notes](../../docs/notes/notes_perf.md)). [chip_level.md](../../docs/handover/chip_level.md) lists for every function whether the real circuits of both dies, one of them or none took part.
- Clock crossings, with a commercial tool.
- The PHY of UCIe, which is only a model, and the adapter against the text of the UCIe specification.
- The layouts against their circuits with a public rule set (LVS): there is none for these processes. A program of our own stands in for it on the base die (section 9).
- The weights of a real model. All runs use random numbers of the right size and shape.

# Our system on a KV260 board with an X31 SSD, running GLM-5.3-Flash

State of 2 January 2027: **the plan is decided ([PLAN.md](PLAN.md)); of the target itself only a measuring
script is here.** The owner asked for this test on 2 January 2027 (decision `d_fpga_glm` in
[ontology/objects.toml](../../ontology/objects.toml)). The study behind the plan is in [study/](study/README.md).

The aim: the circuits of this repository, at small sizes, compute a real open model right on real hardware,
with the weights coming from a real SSD in our flash format and through our own base-die logic.
The board's processor plays only what is a model in this project anyway: the flash cells (from the SSD) and
HBM (from the board's memory).

What such a test cannot show: speed, heat, the behaviour of flash cells, the UCIe PHY, or the sizes of the
real dies. The block layouts of one compute die, times their copies, add up to about 687 million standard
cells; the FPGA of the board has 117,120 look-up tables.

"X31" is read as the SK hynix Beetle X31 portable SSD on the board's USB port. The owner has not confirmed it.

## What is here

| File | What it does | State |
|---|---|---|
| [PLAN.md](PLAN.md) | What was decided, the two FPGA images, the stages with their pass rules, what may be said after each milestone, questions for the owner | decided on 2 January 2027; nothing of it has been on Vivado or a board |
| [study/](study/README.md) | Seven reports behind the plan: board and SSD, the model against our circuits, flash on an SSD, what fits into the FPGA, two proposals, the judge's report | kept as written |
| [image/](image/README.md) | Turns the files of the model into a disk image in our flash page format (pages of 4,608 bytes with our scrambler and BCH check bits), and checks an image against the model | built, attacked by a second engineer and repaired; its 11 tests pass, and our read-path circuits read an image in simulation. It has never seen a real file of the model. **Build no image yet:** the options of the board test (16 channels, blocks per plane) are being fixed in the contract, and the tool's default is still 1 channel |
| [ref/](ref/README.md) | Defines the right result for the routed experts of one GLM layer: the model's own arithmetic in float64, and beside it ours, bit for bit as the engine computes. A command judges a result from the board; a recorder takes the input of a layer from the real model | built, attacked by a second engineer and repaired; its 11 tests pass. A simulation of our whole expert engine with GLM-like numbers gave its bits (36,864 sums at 1,024 x 512, 2 channels, 4 rows). Only made-up weights so far; the recorder has never run |
| [board/measure_board.sh](board/measure_board.sh) | Reads the SSD (it never writes) and the settings of the board: negotiated USB speed, read rates in several patterns, memory, kernel settings, a rate of matrix products on the processor | tried on a file in place of a disk; not yet run on a KV260 |

## First step on the board (no bitstream needed)

```bash
sudo ./measure_board.sh /dev/disk/by-id/usb-NAME_OF_THE_SSD 10 | tee measure.txt
```

The second argument is the length of a long read in minutes; 120 shows heat and USB resets.
The output has no serial number. Its lines that start with `RESULT` decide the numbers below.

## Numbers the plan starts from

None is measured on this board. They come from the study of 2 January 2027 (five readers, two proposals,
one judge; [study/](study/README.md)).

| What | Value | From |
|---|---|---|
| FPGA of the board (XCK26) | 117,120 look-up tables, 234,240 flip-flops, 144 block RAMs of 36 kb, 64 UltraRAMs, 1,248 DSP blocks | Vivado reports of the other agent's runs on a KV260 |
| Memory | 4 GB, shared with Linux; the logic has none of its own | data sheet values quoted in published papers |
| GLM-5.3-Flash | 45 layers; 42 of them with 288 experts of 3 × 4,096 × 2,048 weights, 8 chosen per token; about 320 billion weights | [model/step/models/glm-5.3-flash.toml](../../model/step/models/glm-5.3-flash.toml) |
| Weights read for one token of one request | about 14 GB: 4.8 GB of chosen experts at 4 bits per weight, 9.1 GB that every token needs. About 21 GB if the published 4-bit build keeps everything outside the experts in 16 bits, which nobody here has seen | calculated from the model file |
| SSD to memory over the board's USB 3.0 port | 0.33 to 0.37 GB/s, range 0.24 to 0.40 | estimate from other people's measurements on the same USB controller, read in search results only |
| Time per token | about 43 s, or about 65 s with 16 bits outside the experts; range 36 to 95 s | the two rows above; [PLAN.md](PLAN.md), section 4 |
| The model as an image in our flash format | about 208 GB: experts with our check bits 193 GB, the rest 16 GB | calculated |

What today's circuits can compute of this model: the routed experts, which hold 97 % of the weights, except
for a limit at 10 (from above on the gate sum, on both sides on the up sum) and a factor of 2.5 that the
model applies. What they cannot: linear attention (34 of the
45 layers), the attention of the other 11 layers with keys of 512 numbers, and the four residual streams.
Neither the step tables nor the exact reference of this repository know these parts yet.

The cloud session that prepares this target reaches neither a board nor Vivado. It builds and simulates the
target with Verilator; the build with Vivado and the run on the board happen elsewhere.

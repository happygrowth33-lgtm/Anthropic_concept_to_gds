# Tests for a model split between compute dies

Use the [miniature package toolchain](../die/README.md) on a little-endian Linux host. Run from the repository root. Keep the same `BUILD_ROOT` for the builds and tests. The default is `build/`.

## Integrated miniature package

Run from the repository root. The first build is large. The compute-only test lets you check the arithmetic and compute bridge before running the flash simulation.

```sh
export JOBS=2
for model in demo_a demo_b; do
  python3 tb/soc/distributed/run.py --compute-only --model "$model" --seed 2
done
for model in demo_a demo_b; do
  python3 tb/soc/distributed/run.py --integrated --model "$model" --seed 2
  python3 tb/soc/distributed/run.py --integrated --phy real --model "$model" --seed 1
done
```

The default compute bridge uses behavioral PHYs. With `--phy real`, each of the two compute links uses two RTL logical PHYs, including training and lane repair. The lane and analog models remain in the test. Each receive direction gets one dead data lane and randomized skew. HBF uses its usual PHY models in both configurations. Logs and JUnit XML go to `$RESULTS_DIR/integrated` or `$RESULTS_DIR/integrated_phy`. The default results directory is `results/`. Use a separate build root for each checkout.

### Verified integrated runs

Both three-layer miniatures completed two steps with one wave per run. Seed 2 used the behavioral compute PHY. Seed 1 used the RTL logical PHY with modeled lanes. The seed and PHY changed together, so differences between the two runs cannot be attributed to the PHY alone.

| Miniature | Runs passed | CPU 1 commands | Pages programmed | Pages read | 64-byte beats checked | Writes checked | Token events |
|---|---:|---:|---:|---:|---:|---:|---:|
| MiniMax-like `demo_a` | 2/2 | 29 | 2,592 | 5,184 | 331,776 | 3,864 | 32 |
| DeepSeek-like `demo_b` | 2/2 | 39 | 4,608 | 9,216 | 589,824 | 3,336 | 32 |

Counts after the pass column are per run. Every stack booted 16 channels. The logs show one DMA completion per channel and exactly twice as many pages read as programmed on each channel. Both reference checks completed with zero reused regions skipped. Each die's arithmetic call counts and HBM reads matched the compute-only replay for the same model and seed. Each extra control record added two requests and one reply on the wide plane, counted in 256-byte words.

The [run records](../../../results/soc_integrated.json) include source revisions, firmware and log hashes, controller traffic, per-die arithmetic counts and per-stack totals. They also cover four short controller mesh tests, six compute-only replays including two with two waves, two sign-bit fault injections and the standalone bridge tests. Both bridge configurations replayed damaged traffic on all four adapters. The negative checks detected the injected sign bit at record 17 for `demo_a` and record 22 for `demo_b` in step 0.

The package builds emitted two warnings about multiple procedural writers of the controller testbench acknowledgement queue and one about unused state encodings in the compute test sequencer. The functional tests above did not exercise every possible reset, invalid state or concurrent queue access.

### What a run checks

1. Two Ibex controllers boot the same firmware. A test loader writes the initial images through four HBM controllers. Four DMA paths program the images into four HBF stacks, one descriptor per physical channel. The harness waits for all 64 channels before it requests PLAY.
2. CPU 0 executes PLAY for two steps. Layers 0 and 2 run on die 0 and layer 1 runs on die 1. The harness forwards the middle layer's records over the wide plane of the compute bridge. For each record the remote sequencer echoes the received word. The harness copies that word to CPU 1's modeled control memory and requests a RAW command. It waits for the firmware to complete and checks the packet emitted by CPU 1's mesh before dispatching the operation. It checks a separate setup record once on the remote path.
3. Both dies have a clocked eight-row attention tile, normalization and rotation unit, routers and an additional HBM controller slice for weights and KV blocks. The test checks every 256-byte HBM response against the submitted block. All remote arithmetic requests and results travel over the wide plane. Test sequencers drive these units in the package simulator. No external arithmetic simulators run in this mode.
4. Expert inputs and output packets for the middle layer travel over the small plane of the same compute bridge. Each die's two-channel expert engine uses its own two HBF stacks. The checker compares every 64-byte response beat against the original flash image and checks the exact page totals of each channel.
5. Each record waits for its results before committing writes and releasing dependencies. The harness uses the returned data for subsequent work. It checks the recorded writes, both steps' tokens, final memory and intermediate values against the software references. The test requires all six expert layer completions, activity on both dies, both controllers free of faults, a passing JUnit result and the final `INTEGRATED` marker.

### What remains modeled

This is functional verification of reduced RTL configurations. The package uses the [build-local SoC patch](../README.md#rtl-used-by-these-tests), reduced control meshes, test sequencers, modeled memory devices, small flash arrays and accelerated flash timing. Python still handles record dispatch, control memory, scalar operations, sampling and some data movement. It serializes arithmetic submissions. The six-way router is a test sequencer with RTL arithmetic. The production vector tiles, full-sized fabrics, all eight HBM stacks, physical links and autonomous scheduling of an entire model are outside this test. These runs establish neither throughput nor timing, power or thermal sign-off.

The compute-only test omits the CPUs, expert engines, DMA and flash. It uses software expert outputs and checks both clocked arithmetic slices and the wide bridge against the same miniature tables.

### Remote result fault injection

```sh
for model in demo_a demo_b; do
  python3 tb/soc/distributed/run.py --compute-only --bad-result --seed 2 --model "$model"
done
```

The short negative test flips the sign bit of the first FP8 lane in one normalization result after it arrives over the wide bridge from die 1. The checker must find exactly that bit at the write from the affected step, record and node. It fails on a missed fault, a different mismatch, a timeout or an incomplete transfer. The negative runs write separate `bad_result_*` logs and require a `BAD_RESULT_REJECTED` marker. This injection checks how the workload uses the received data. The bridge test below checks link error recovery independently.

## Compute bridge

```sh
JOBS=4 bash tb/soc/distributed/test_peer.sh
PHY=real JOBS=4 bash tb/soc/distributed/test_peer.sh
```

Both commands test two pairs of UCIe adapters. The second command also exercises the logical PHY RTL through the lane models. Each compute bridge sends small packets on one link and receives them on the other. Memory words travel in the opposite directions. The bridge packs up to three 634-bit packets per streaming flit. It carries each memory word in 133 units of 16 bits across flits of 125 units. The receiving bridge clears the far bit and tracks write places 96 through 127 for each destination port until that port acknowledges the write. The ACK goes back to the original sender with its original place number.

The bench applies independent backpressure, checks the data and routing in both directions, and sends more writes to one port than there are places. It holds acknowledgements until the places fill and returns them out of order. The second run injects link errors and requires replays on all four adapters. The FDI connection in `peer.sv` uses a common clock and coordinated reset. These simulations do not qualify independent power or reset sequences, physical PHYs, implementation timing or sustained throughput.

## Numerical checks

```sh
JOBS=4 bash tb/soc/distributed/build_kernels.sh
python3 tb/soc/distributed/check_kernels.py
python3 tb/soc/distributed/test_layout.py
```

The command driver supplies the operands for each job to Verilated RTL. The output of each job goes into subsequent operations. The test compares every recorded write and token event with a separate software execution, and checks that every required kind of arithmetic ran. It also checks tied and random inputs to both routers.

* `attn_tile` with eight rows performs matrix products and attention, including the block list and the causal length of each selected block.
* `norm_rope_unit` performs normalization, rotation and quantization. The drivers send BF16 input, gains and frequencies.
* The M4-like table uses `router_top4`. The DeepSeek-like table needs six of 24 experts. `route6.sv` is a test sequencer using the RTL sigmoid, a sorted list and an integer BF16 divider. It has no physical implementation or timing claim.

The RTL kernels have local clocks and blocking process interfaces. Python still dispatches records, supplies memory responses for these kernels, packs results and handles scalar operations and sampling. Expert arithmetic in this standalone check uses the reference. The layout unit test reconstructs both original flash images after assigning layers 0 and 2 to die 0 and layer 1 to die 1, striping groups of four pages over 16 channels.

## Controller mesh reset

```sh
JOBS=4 python3 tb/soc/distributed/run.py --mesh-startup --seed 2
```

The short test uses the same two controllers, routers and package binary as the model runs. It sends a reply from each HBM port to each controller while the firmware is starting. The receivers check packet data in the mesh and the test requires all four replies and idle meshes. The replies use a generation tag that the reset controller ignores. This test stops before model execution and flash programming.

In the original seed 2 run, the first reply to CPU 0 did not arrive. The firmware eventually trapped while writing `TX_TAKE` at PC `0x10000efa`, before sending any setup packets. The bench now lets the forwarded mesh clocks run for six controller cycles before asserting reset. That gives the node and receiver reset synchronizers a falling edge even when their initial state was low. The change applies only to benches with the control mesh. The startup test reproduced the missing reply at seed 2 with the previous sequence. Seeds 1 through 20 passed with the new sequence. A physical power-up sequence still needs separate verification.

## Combined package bench with separate arithmetic processes

```sh
JOBS=4 python3 tb/soc/distributed/run.py --build-only
JOBS=4 python3 tb/soc/distributed/run.py --model demo_a
JOBS=4 python3 tb/soc/distributed/run.py --model demo_b
```

The model commands use seed 1 and one wave by default. Add `--seed 2` to run the second case for each model. Each invocation runs one three-layer miniature over two steps. Both controllers boot. CPU 0 runs PLAY and CPU 1 remains idle. A Python endpoint delivers the engine inputs from the live records and selects an engine by layer. It sends the middle layer over the small plane of the two-link bridge. Returned expert writes from one layer are used as operands in later work. The wide plane is exercised separately by the bridge test. The arithmetic kernels above run in their own Verilator processes.

The package top has four HBM controller slices, four DMA paths, two two-channel expert engines and four HBF base dies. Every stack has 16 channels. A loader writes the starting images through each HBM controller. The bench issues a DMA descriptor per channel to program initially blank flash through AXI and UCIe. In the read phase each logical expert channel uses one local stack. The checker compares every response beat by lane and ID with the original, unstriped image. Each physical channel must return its exact page count. The script requires passing JUnit XML and a final `DISTRIBUTED` line in the same run. See `$RESULTS_DIR/distributed` for logs (default `results/distributed`).

This bench uses simulation clocks that stop on idle HBF channels, small arrays, shortened flash timing and models of the PHYs and memory devices. The sideband startup, DMA commands and layer placement come from the test harness. The production-size control and memory fabrics and CPU-controlled scheduling of the arithmetic kernels are outside the test. Timing and throughput conclusions would require a different setup.

### Checked runs

Both tables passed with seeds 1 and 2. Counts below are per run. All 16 channels on each of the four stacks supplied data. Each programmed page was read twice, once per step. The checker matched all model writes and token events to the reference.

| Miniature | Pages programmed | Pages read | 64-byte beats checked | Model writes | Token events |
|---|---:|---:|---:|---:|---:|
| `demo_a` (MiniMax-like) | 2,592 | 5,184 | 331,776 | 3,864 | 32 |
| `demo_b` (DeepSeek-like) | 4,608 | 9,216 | 589,824 | 3,336 | 32 |

The [run records](../../../results/soc_distributed.json) give the bench revisions, firmware and log hashes, kernel call counts and per-stack totals. The seed 1 runs used the original controller reset sequence. The first `demo_b` attempt hit the 1.2 ms startup timeout during programming. The passing run used a 2.4 ms startup bound and opened the last stack at about 1.90 ms. Both seed 2 runs used the longer bound and the revised controller reset. These times include test setup and artificial device timings.

The labels refer to randomly initialized miniature workloads. A token event is a checked sampling result in this test. It does not measure output quality on trained models.

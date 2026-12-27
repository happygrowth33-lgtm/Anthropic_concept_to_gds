# Tests for a model split between compute dies

Use the [miniature package toolchain](../die/README.md) on a little-endian Linux host. Run from the repository root. Keep the same `BUILD_ROOT` for the builds and tests. The default is `build/`.

## Compute bridge

```sh
JOBS=4 bash tb/soc/distributed/test_peer.sh
```

Two pairs of UCIe adapters face each other across a model of the physical link. Each compute bridge sends small packets on one link and receives them on the other. Memory words travel in the opposite directions. The bridge packs up to three 634-bit packets per streaming flit. It carries each memory word in 133 units of 16 bits across flits of 125 units. The receiving bridge clears the far bit and tracks write places 96 through 127 for each destination port until that port acknowledges the write. The ACK goes back to the original sender with its original place number.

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

## Combined package bench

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

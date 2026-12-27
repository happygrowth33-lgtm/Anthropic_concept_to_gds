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

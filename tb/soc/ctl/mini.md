# Fast controller check for the 3×4 demonstrator

Run from the repository root with Verilator, cocotb, NumPy, a C++20 compiler, and Clang, LLD and LLVM tools with RV32 support. The first command builds the firmware and controller simulator. KEEP reuses the simulator when the HDL is unchanged.

```sh
CASE=demo_a_w1 KEEP=1 JOBS=2 python3 tb/soc/ctl/run.py mini
KEEP=1 SEED=1 python3 tb/soc/ctl/run.py mini
```

The first command runs the M4-like table with one wave. The second runs both miniature tables, each with one and two waves. Use SEED=8 for a successful draft in demo B or SEED=9 for one in demo A. The firmware binary is shared by both models. Each test runs three layers for two steps.

## Coverage

The real controller boots the firmware and submits the setup packets and records. The bench compares masks, queues, order and data against the generated table. Modeled endpoints return credits, counters and sample events. Events come from the software reference, keyed by step, node and full sampling record so separate waves can complete independently. The bench checks the next request tables, token numbers and accepted count. It exercises controller RTL and the HBM window through a packet-level memory model.

The regular firmware tests use the production layout and its bridge. The miniature layout uses the last column for tiles and HBM port 1. Before the addressing fix the first setup write triggered a store access fault in all four cases. The controller tests do not verify arithmetic on real tiles, the physical mesh, DMA or HBF data flow.

## Additional checks

```sh
CASE=models KEEP=1 python3 tb/soc/ctl/run.py firmware
python3 tools/soc/mkpkg.py demo --check
python3 sw/ctl/build.py
SEEDS=1 STEPS=2 python3 tb/soc/ref/test_ctl.py demo_a demo_b
SEEDS=1 STEPS=2 python3 tb/soc/ref/test_engine_in.py
python3 tb/soc/ref/mini_directed.py
SEEDS=1-20 STEPS=2 LAYERS=3 WAVES=1,2 python3 tb/soc/ref/test_ref.py demo_a demo_b
```

The virtual controller assumes ready flash links. The engine input checker counts scheduled activation writes separately from the live addresses used by experts. In demo B, fourteen live slots in two sets of eight require 56 live words out of 64 sent. Directed numerical tests isolate accumulation order, expert slot order and unselected stack data. The last command compares the step simulator with the independent whole-matrix implementation.

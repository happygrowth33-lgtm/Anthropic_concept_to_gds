# Two controllers and four HBF stacks in one simulation

Run these commands at the repository root. Each invocation starts one Verilator simulation with both miniature workloads running concurrently.

```sh
JOBS=4 python3 tb/soc/connected/run.py --seed 1 --waves 1
JOBS=4 python3 tb/soc/connected/run.py --seed 1 --waves 2
JOBS=4 python3 tb/soc/connected/run.py --seed 2 --waves 1
JOBS=4 python3 tb/soc/connected/run.py --seed 1 --bad-weight
```

Use the [miniature die toolchain](../die/README.md). The bench was developed with Verilator 5.054, GCC with C++20, Python 3.12, cocotb 2.1, NumPy and LLVM 19 with RISC-V support. Set `FW` to an existing controller firmware directory to skip the firmware build. `--build-only` builds the simulator. The simulator and inputs live under `$BUILD_ROOT/connected` (default `build/connected`). Logs and JUnit XML go to `$RESULTS_DIR/connected` (default `results/connected`). For parallel runs, build once first with `--build-only`, supply a common prebuilt `FW` and choose different seed and wave combinations.

## What is connected

* Two reduced compute dies each have a `ctl_tile` with a RISC-V core, ROM and RAM, a miniature RTL mesh, an `eng_adapter` and a two-channel `expert_engine`. Both controllers boot the same firmware. Each uses its own local demo address space. Die 0 executes `demo_a` and die 1 executes `demo_b`. Each model runs three layers per step for two steps.
* Each of four `hbf_base_die` instances powers up, loads its flash map and enables one real channel over sideband. The read path includes the NPU host, UCIe adapters, device link, flash controller and ECC. The PHY and flash cells are models. Flash arrays start with the model data already programmed.
* Each engine uses both local stacks and both peer stacks. A two-entry registered FIFO carries each remote request stream and each return stream. Backpressure, address, ID, data and last-beat handling all run in RTL. The following table gives the physical stack for each logical channel and lane.

| Compute die | Model | Channel | Even lanes 0, 2 | Odd lanes 1, 3 |
|---|---|---|---|---|
| 0 | demo_a | 0 | 0 | 2 |
| 0 | demo_a | 1 | 1 | 3 |
| 1 | demo_b | 0 | 2 | 0 |
| 1 | demo_b | 1 | 3 | 1 |

The controller bench waits for all four stacks before issuing PLAY. A cocotb endpoint forwards the delivered constant and layer records and supplies the activations and expert choices computed from the current state. The adapter queues stay live across all six layers. After the RTL returns the result writes, their acknowledgements and the layer completion, the endpoint checks the packet log and uses the returned bytes for the next operations. A separate software calculation provides the expected results. The next step uses the controller's updated inputs.

## Checks and scope

The read checker watches the engine side of every lane. It checks aligned full-page bursts, tracks outstanding IDs, and compares all 64 bytes of every beat, the response code and the last flag against the original unstriped images. Each lane must return its expected number of reads. Both controllers must report success with no faults. The test checks mesh deliveries, output addresses and values, token events, request state, intermediate writes and final modeled memory. Require the final `PACKAGE` line and a passing XML test for each normal run.

The negative control flips the lowest bit of page 1 on stack 2 before the NAND model generates ECC. The expected data stays unchanged. This command succeeds only when the simulator rejects that exact bit at die 0, channel 0, lane 1, word 64. A simulator fatal message in the separate `_bad.log` is expected.

This is a reduced functional integration test. The compute dies run independent jobs sharing the four stacks. The production inter-die bridge, full-size meshes, all 16 channels per stack, and a model sharded across both compute dies remain outside its scope. The bench models vector and attention operations, the engine network endpoint, HBM, DMA and the controller's management peripherals. Stack initialization uses the test host. See the [staged package checks](../die/README.md) for DMA writes and 16-channel coverage. The synthetic models and shortened flash timings cannot establish checkpoint quality, product throughput or physical sign-off.

## Verified runs

The following results came from the single-top bench with both controllers and both expert engines active in each run. The value counts are the comparisons reported by the numerical checker for the two steps together.

| Seed | Waves | demo_a values | demo_b values | Checked beats | Result |
|---|---|---|---|---|---|
| 1 | 1 | 1,259,008 | 1,660,368 | 921,600 | Pass |
| 1 | 2 | 1,259,008 | 1,660,368 | 921,600 | Pass |
| 2 | 1 | 1,412,608 | 1,784,784 | 921,600 | Pass |

In every row, each stack returned 1,296 pages to die 0 and 2,304 pages to die 1. The controllers accepted 8 and 14 tokens respectively. The separate negative control caught the injected bit at word 64 on the expected remote path.

The first startup budget of 250 microseconds expired during the enable sequence. In the seed 1, one-wave run, the first enable-register read completed at 249.883 microseconds. All four enable bits read back as set by 251.239 microseconds. The startup budget is now 1.1 milliseconds, allowing for the 200,000-cycle boot limit at a 5 ns reference period and the power and register sequences. Each sideband transaction has a separate 25 microsecond limit.

Verilator reported two warnings about the existing `ak` queue in `tb_ctl.sv` being written from multiple processes. The controller bench disables automatic acknowledgements for this test. The mesh and acknowledgement checks passed in all three normal runs.

# Miniature compute die and HBF correctness test

From the repository root, run

```sh
python3 tb/soc/die/run_mini.py --jobs 4 --seed 1
```

Use the same build tools as the controller and DMA benches. The checked configuration uses Verilator 5.054, a C++20 compiler, Python 3.12 with cocotb 2.1 and NumPy, and Clang, LLD and llvm-objcopy 19 with RISC-V support. Use `--work DIR` to change the output folder from `build/soc_die`. On an unchanged checkout, `--reuse` reuses the Verilated executables and verified readbacks. Omit it after changing RTL, the simulator, or the transfer test. The loader always compares the readbacks with the packed weights for the requested model and seed. `--model-engine` uses software experts for a faster check.

## What runs

1. The linked DMA bench checks the assertion and release of ten HBF channel resets and six read-region resets over 256 randomized starts. It supplies a falling power and reset edge before the first clock. Protocol assertions pause for one clock under reset while nested synchronizers settle. The reset checks use explicit fatal errors. The engine bench uses the same one-clock settling interval. No payload is issued during that interval.
2. For each of two logical channels per model, `flash_image.py` programs the packed expert weights through the channel DMA, both link ends and an HBF channel. It copies them back to disjoint HBM addresses. The transaction checker and a byte comparison must both pass before a readback is published. The two channels are simulated separately. Flash storage, PHY, HBM and some datapaths use the existing accelerated bench models.
3. The controller boots the RISC-V firmware and executes PLAY for two steps of a three-layer model. The test runs `demo_a` and `demo_b` with one and two waves each. The RTL second plane has eight routers and two edge sockets. It carries the controller's multicasts and the replies. Each multicast must reach exactly its intended peers with the original payload. The driver serializes multicasts and replies independently.
4. `live.py` executes each delivered record when the corresponding modeled queue completes. The expert adapter and two-channel expert engine run as a separate Verilator process at each layer. The adapter receives the constant and layer records, activations and choices. It reads the DMA images and any resident weights from memory models. Its actual write packets supply the expert sums for subsequent operations. The checker verifies their addresses, contents and acknowledgments. Modeled attention and vector operations compute the token events returned to the controller. The next step uses the controller's updated numbers and checked request state.
5. The scoreboard checks every endpoint write against the schedule reference and compares numerical results, logits and token choices against `tb/soc/ref/plain.py`, which evaluates whole matrices. The controller-only regression remains available as `python3 tb/soc/ctl/run.py mini`.

## Scope

This is a staged functional simulation. The repository lacks a complete small-die RTL top and attention tile controller. There is no shared clock or backpressure between the DMA stage, controller mesh and engine process. The controller does not program the physical DMA in this test. The HBM data plane, peer-to-peer traffic, vector and attention tiles, and flash core dies are modeled. The run does not exercise the full 16-channel base die, multiple compute dies, production checkpoints, performance, power or thermal limits. The two demos use synthetic weights and requests.

The per-case logs under `logs/` report numerical comparisons, mesh traffic, issued records and engine output counts. The raw transfers and hashes are under `verified/<model>/<seed>/`. Each case keeps the engine logs in its simulator work folder.

## Verified run with seed 1

Both original linked DMA integration cases passed with `SMALL=1 TR=100 SEEDS=1,2`. All 256 reset checks passed with randomized register contents. The four readbacks contained 7,200 pages of 4 KiB, 29,491,200 bytes in total. The following cases used those readbacks with the RTL expert engine enabled. Each case completed six expert layers across the two steps. No region was skipped in the whole-matrix comparison.

| Model | Waves | Controller records | RTL result pieces of 64 bytes | Numerical values compared | Accepted tokens |
|---|---:|---:|---:|---:|---:|
| demo_a | 1 | 92 | 768 | 1,259,008 | 8 |
| demo_a | 2 | 154 | 768 | 1,259,008 | 8 |
| demo_b | 1 | 122 | 1,344 | 1,660,368 | 14 |
| demo_b | 2 | 202 | 1,344 | 1,660,368 | 14 |

The adapter regression `python3 tb/soc/eng/run.py rtl plain six chip0 chip3 seeds=1` checks both address maps, including both halves on the larger configuration. Set `OBJCACHE=env` if ccache is unavailable.

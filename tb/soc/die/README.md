# Miniature compute die and HBF correctness test

From the repository root, run

```sh
python3 tb/soc/die/run_mini.py --jobs 4 --seed 1
```

Use the same build tools as the controller and DMA benches. The checked configuration uses Verilator 5.054, a C++20 compiler, Python 3.12 with cocotb 2.1 and NumPy, and Clang, LLD and llvm-objcopy 19 with RISC-V support. Use `--work DIR` to change the output folder from `build/soc_die`. On an unchanged checkout, `--reuse` reuses the Verilated executables and verified readbacks. Omit it after changing RTL, the simulator, or the transfer test. The loader always compares the readbacks with the packed weights for the requested model and seed. `--model-engine` uses software experts for a faster check.

## Package check

For simultaneous execution of both miniature jobs with two controllers, two expert engines and four live single-channel HBF stacks, use the [connected package bench](../connected/README.md).

Run the package test from the repository root with a work path containing no whitespace.

```sh
python3 tb/soc/die/test_package_io.py -v
python3 tb/soc/die/run_mini.py --package --jobs 4 --seed 1
```

The default run builds and simulates each stage. On an unchanged checkout, add `--reuse` to use existing DMA images, simulator builds, a matching 16-channel capture and passing live two-die results for the same seed. The runner rechecks every captured beat against the DMA images before compute. Omit `--reuse` for a fresh capture or after changing a bench or RTL. Package mode needs the RTL engine to supply the packet traces.

The following checks cover different parts of the package. Files between stages preserve data and packet order. They do not preserve timing.

| Check | Hardware under test | What a pass establishes |
|---|---|---|
| 16-channel HBF transfer | One complete HBF base die, all 16 compute-side `npu_host` instances, adapters, link ends, flash channels, ECC and four register stages toward the core dies | Every page returns on its assigned channel, with no rejected or outstanding requests. The three reset targets recover and the other 13 each complete reads during reset and recovery. |
| Live compute-to-HBF connection | `tb/two_die` runs a two-channel engine and a reduced base die together on separate clocks | Both link ends boot, the bench loads weights through the compute-side write wires, and the engine reads flash and computes three layers. The test repeats with cell faults, link corruption and retraining. Both runs use their own small network. |
| Miniature models | Controller, control mesh and two-channel RTL expert engine in the stages below | Both models use the reconstructed 16-channel readbacks. The two wave counts for each model must match the independent matrix reference. |
| Package addresses | Four runs of the 16-channel RTL engine adapter, one per die and half, with synthetic FP32 sums | Every result write and acknowledgment matches the product address rules. Each source reaches all four halves. Together the runs must touch all 64 memory ports. |
| Die-to-die transport | One pair of RTL UCIe adapters, both directions, randomized backpressure and deliberate errors | The receiver gets the exact ordered packet stream once, including the cross-die writes from the address checks. The checker also examines CRC errors, retry counters and the wire log. |

The four verified DMA images are concatenated in model and logical channel order. For this test, 4 KiB page `p` goes to channel `p % 16` at local page `p // 16`. This striping exercises every channel with distinct data. The separate address check uses the product mapping. The 16-channel bench uses matched link clock periods, small flash arrays and shortened flash delays. It drains writes before issuing three planned resets with control register BUCR on channels 0, 7 and 15. The other channels are already reading. Responses can arrive out of order. A second checker rejects missing, repeated, misrouted, malformed or corrupted beats and rebuilds the four images from received bytes.

For transport replay, the bench puts activation and choice packets in one direction and the expert result writes in the other. It appends the actual remote writes from both dies' placement checks in their original directions. Up to three 634-bit packets occupy a format 6 flit. The bench adds a count and sequence tag in unused space. A behavioral PHY flips two bits in separate flits per direction. The bridge framing and traffic sources are test code. The production compute-to-compute bridge and host chiplet are outside this run.

Under the work directory, `package/logs/` contains the HBF, live engine, routing and UCIe logs. `package/traffic/` keeps the TX and RX files, verified images and SHA-256 manifest. `package/packets/` keeps packet streams and flits. The four model logs use the prefix `logs/package_rtl_`.

### Package results

With seed 1, the full base die completed 7,200 writes and 7,200 reads. All 460,800 returned beats matched, covering 29,491,200 bytes. Each channel held 450 pages. Channels 0, 7 and 15 reset while each of the other 13 completed 184 to 186 reads during the reset and recovery interval. A separate run with simulation seed 2 checked the first 256 pages of the seed 1 `demo_a` channel 0 image across all 16 channels. All 1,048,576 bytes matched.

In the live two-channel bench the progress chain between strips is connected and `cfg_ahead` is zero, keeping the original unrestricted read-ahead setting. The clean and error-injection runs each wrote 360 pages per channel. All 46,080 words and all 12,288 sums matched in each run. The compute-side adapters counted 493 and 550 CRC errors and one and two retraining events respectively in the error run.

The four product placement checks delivered 33,408 writes of 64 bytes. The 16,512 cross-die writes split into 8,304 from die 0 and 8,208 from die 1. The address checks also reached all 64 destination ports with seeds 2 and 3. Each placement uses the requested seed plus its stack number.

All four miniature cases reproduced the numerical counts and accepted tokens in the table below using the returned weights. Together they checked 5,838,752 values and 14,784 memory writes over 24 expert layer executions. The adapter replay combined 1,416 activation and choice packets, 4,224 miniature result writes and 16,512 remote placement writes. All 22,152 packets arrived in order in 7,384 flits. Each direction detected two injected errors and triggered two replays.

## What runs

1. The linked DMA bench checks the assertion and release of ten HBF channel resets and six read-region resets over 256 randomized starts. It supplies a falling power and reset edge before the first clock. Protocol assertions pause for one clock under reset while nested synchronizers settle. The reset checks use explicit fatal errors. The engine bench uses the same one-clock settling interval. No payload is issued during that interval.
2. For each of two logical channels per model, `flash_image.py` programs the packed expert weights through the channel DMA, both link ends and an HBF channel. It copies them back to disjoint HBM addresses. The transaction checker and a byte comparison must both pass before a readback is published. The two channels are simulated separately. Flash storage, PHY, HBM and some datapaths use the existing accelerated bench models.
3. The controller boots the RISC-V firmware and executes PLAY for two steps of a three-layer model. The test runs `demo_a` and `demo_b` with one and two waves each. The RTL second plane has eight routers and two edge sockets. It carries the controller's multicasts and the replies. Each multicast must reach exactly its intended peers with the original payload. The driver serializes multicasts and replies independently.
4. `live.py` executes each delivered record when the corresponding modeled queue completes. The expert adapter and two-channel expert engine run as a separate Verilator process at each layer. The adapter receives the constant and layer records, activations and choices. It reads the DMA images and any resident weights from memory models. Its actual write packets supply the expert sums for subsequent operations. The checker verifies their addresses, contents and acknowledgments. Modeled attention and vector operations compute the token events returned to the controller. The next step uses the controller's updated numbers and checked request state.
5. The scoreboard checks every endpoint write against the schedule reference and compares numerical results, logits and token choices against `tb/soc/ref/plain.py`, which evaluates whole matrices. The controller-only regression remains available as `python3 tb/soc/ctl/run.py mini`.

## Scope

This is a staged functional simulation. The repository lacks a complete small-die RTL top and attention tile controller. There is no shared clock or backpressure between the DMA stage, controller mesh and engine process. The controller does not program the physical DMA in this test. The HBM data plane, peer-to-peer traffic, vector and attention tiles, and flash core dies are modeled. The default test uses two logical flash channels. Package mode adds the checks above. Neither mode instantiates two complete compute dies with four simultaneous HBF stacks. The two demos use synthetic weights and requests. These tests do not establish production checkpoint accuracy, abrupt link-loss recovery, package signal integrity, timing, performance, power or thermal limits.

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

# Miniature package tests

Start at the repository root. For the most complete miniature check, use the [integrated package](distributed/README.md#integrated-miniature-package) with both tables.

| Command | Coverage |
|---|---|
| `JOBS=2 python3 tb/soc/distributed/run.py --integrated --phy real --model demo_a` | Both CPUs issue commands, clocked RTL arithmetic, both compute bridge planes, DMA and 64 HBF channels in one simulation. Repeat with `demo_b`. |
| `JOBS=2 python3 tb/soc/distributed/run.py --compute-only --model demo_a` | Clocked arithmetic, HBM controller response data and the wide bridge without the flash startup |
| `python3 tb/soc/die/test_package_io.py -v` | Fast checks of striping, return data, order, addresses and damaged captures |
| `KEEP=1 JOBS=4 python3 tb/soc/ctl/run.py mini` | Both miniature tables on controller RTL with one and two waves each |
| `python3 tb/soc/mem/run.py near MD=256 mode=random seeds=1-5 cycles=12000 period_e=1010` | One memory port with near link, HBM controller and HBM4 model, two clocks. See [its notes](mem/README.md) |
| `SEEDS=1,2,3 JOBS=4 python3 tb/soc/dma/run.py startup -DLINK PL_LG=5 BLK_LG=4` | DMA, link and HBF reset order with randomized startup |
| `python3 tb/soc/die/run_mini.py --package --jobs 4` | Staged package checks, including one HBF stack with all 16 channels |
| `JOBS=4 python3 tb/soc/connected/run.py` | Concurrent miniature jobs on two controllers, two expert engines and four stacks with one active channel each |
| `JOBS=4 python3 tb/soc/connected/run.py --bad-weight` | Rejection of a deliberately corrupted remote weight |
| `JOBS=4 python3 tb/soc/distributed/run.py --mesh-startup --seed 2` | Both HBM return paths on each controller after mesh reset |
| `JOBS=4 python3 tb/soc/distributed/run.py --model demo_a` | One model over two compute dies and four 16-channel stacks. Use `demo_b` for the other miniature. |

See the [controller](ctl/mini.md), [staged package](die/README.md) and [connected package](connected/README.md) notes for tools, expected results and modeling limits. The connected test runs independent jobs. It uses a test crossing and software attention and vector operations. These functional checks give no inference speed estimate.

## RTL used by these tests

The tests came from `codex/connected-package` at `4c1dd125`, including the earlier controller, DMA startup and package checks. Their engine and DMA require the copy path and progress signals from the in-progress SoC. The shared NPU and engine sources on main also serve existing layout and verification jobs.

The DMA and engine build scripts run [package_sources.py](package_sources.py) with GNU `patch` to apply [package.patch](package.patch) to private copies in the build directory. The patch includes the two additional DMA modules, write acknowledgement routing and the two-die progress chain. The staged runner selects the same variant in `tb/two_die` with `SOC_PACKAGE=1`. An ordinary two-die build uses its original sources. Use distinct build directories for distinct variants. Rebuild without `REUSE` after changing any inputs.

The patch was generated against `fc62555` from the differences in `rtl/engine`, `rtl/npu`, `rtl/weight_stage*.sv`, `tb/engine/tb_engine.sv`, `tb/two_die/strip.sv` and `tb/two_die/tb_two.sv`. When these interfaces land in the shared design, remove the corresponding patch sections and rebuild the package tests.

Both miniatures passed the [integrated package checks](distributed/README.md#verified-integrated-runs) once with a modeled compute PHY and once with RTL logical PHYs. The [integrated results](../../results/soc_integrated.json) record both active CPUs, the two compute bridge planes, in-simulator arithmetic and all 64 flash channels. The harness still handles dispatch and some data movement.

Both tables also passed the earlier [distributed workload checks](distributed/README.md) on two seeds. The [run records](../../results/soc_distributed.json) cover the two-step, three-layer split across both dies and all 64 HBF channels. The arithmetic kernels run in separate Verilator processes. See the test notes for the remaining modeled interfaces.

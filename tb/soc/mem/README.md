# Bench of the memory port

One memory port (`mem_node`, near link or far form, `mem_end`, `hbm_ctrl`) and the world around it: 64 attention tiles, 8 vector tiles, engine adapters, controllers, host, bridge and ring link with their limits. Every word that leaves the port is compared with a memory that knows all versions of every word and the time of its ACK. C++ around Verilator, no cocotb. What the port does: [mem.md](../../../docs/design/mem.md).

Start at the root of the repository. `BUILD_ROOT` is the folder for the builds (200 MB each, 600 MB at 2,048 bits), `RTL` the folder of the circuits (`rtl/soc`).

| Command | What it does |
|---|---|
| `python3 tb/soc/mem/run.py near MD=256 mode=random seeds=1-10 cycles=12000 period_e=1010` | near form, two clocks (here 1,000 and 1,010 ps), real controller, HBM4 model. Modes: quiet random r23 race quarters flood regs read |
| `python3 tb/soc/mem/run.py far MD=256 mode=random seeds=1-5 cycles=12000` | far form, one clock |
| `python3 tb/soc/mem/run.py near mode=conv seeds=1-2 cycles=8000 period_e=1010` | full width, every scale with every code |
| `python3 tb/soc/mem/run.py near MD=256 EASY=1 mode=read ahead=12 seeds=1-3 cycles=20000 period_e=1000` | a memory that gives a word in every cycle: the test for the room before the packer (`room_max` in the result, at most 62 of 64) |
| `python3 tb/soc/mem/run.py link` | the near link alone, nine pairs of clocks |
| `python3 tb/soc/mem/mutate.py [far near conv]` | planted faults, each has to be found |
| `python3 tb/soc/mem/prove.py [node end fifo count link]` | proofs; tools as in `formal/README.md`, `RTL` is here the folder `rtl` |
| `python3 tb/soc/mem/prove_faults.py` | faults planted for the proofs |

**The link that lost words.** The circuits of main up to 7cf2da7 fail the test for the room: take `rtl/soc` of that commit as `RTL`, `VFLAGS=+define+OLD_LINK` and the option `d14=0` (its answers do not name their port yet). First message: `mem_fifo: a word is lost`.

**Resets in a simulator.** The link makes resets of its own (`soc_rst`) for registers whose clock comes over the wires. An asynchronous reset works by its level, the simulator looks at its edge only: if such a reset stands at 0 by chance when the simulation begins, its registers keep their random start values. `tb_mem.sv` therefore begins with these resets at 1. Without that 14 of 60 seeds failed in the near form, with words that nobody had sent. Any other bench around `mem_port` with random start values and `NEAR` = 1 needs the same.

# On the board: the trial of the shell

State of 2 January 2027: tried against stand-ins and on emulated arm64 with Ubuntu's two kernels for Kria boards; **not on a KV260**.
`measure_board.sh` is explained in [../README.md](../README.md).

| File | What it is |
|---|---|
| `shell_test.c`, `xs_regs.h` | the program: gets and pins huge pages, writes the chunk table, runs copy, fill, check, stops; last line PASS or FAIL |
| `run_shell.sh` | loads the image, runs the program, stops the masters, puts the starter image back; writes a log |
| `xs-shell.dts`, `shell.json` | device-tree overlay and the description that `xmutil` wants |
| `xs_model.c` | the registers and the processor's cache as a model, for a machine without a board |
| `test_board.py` | tries program and script here; `test_board.py mutants` plants 24 mistakes, `test_board.py storm` sends signals at 120 moments |

## Steps

1. Build the image and the folder for the board: [../vivado/shell/README.md](../vivado/shell/README.md).
2. On the board, soon after a restart (pieces of 2 MiB become rare later), with the starter image loaded:

       sudo ./run_shell.sh; echo "exit code $?"                   # 8 rounds of 128 MiB, 400 small copies, 100 stops
       sudo RELOADS=10 ./run_shell.sh; echo "exit code $?"        # the same, then: does memory keep a pattern over 10 loads of the image?

   Everything also goes into `run_shell_<date>_<process>.log` beside the script, up to the last line. A `| tee` behind it is not needed and hides the exit code (the shell gives that of tee).
   Ctrl-C, a lost connection, or `kill` of the script: the program stops the masters and ends, then the starter image comes back. Only `kill -9` of the script leaves our image loaded.
   If nothing happens within some seconds, give the signal again: bash drops one now and then when it falls into a very short command (2 of 200 tries before the program had started, none while it ran); the run then goes on normally.

3. The last line is `PASS run_shell` or `FAIL run_shell ...`. **Exit code 3 means: the image was left in place because an access to memory may still be under way.
   Restart the board; load nothing before.**

The script refuses to start unless the starter image `k26-starter-kits` is loaded. It writes one folder under /lib/firmware/xilinx and the number of huge pages, and takes both back. It
touches nothing under /boot.

**What stays changed until the next restart** (settings of the processor side, which no image brings back by itself):

- the clock pl0: its rate stays at 50 MHz, and the driver `xlnx,fclk` switches it **off** when our overlay is taken out. An image that is loaded later and has no clock node in its overlay has no clock;
  a register access to it can stop the board;
- the widths of the ports: HP0, HPM0 and HPM1 stay at 128 bits. An image built for 32 bits has to set that in its overlay, as Xilinx's applications do.

## How memory gets to the logic

1. Huge pages of 2 MiB (`nr_hugepages`), or transparent ones with `--thp`.
2. **Pin.** `mlock` is not enough: it keeps a page in memory, but not at its address. On both of Ubuntu's Kria kernels (6.8.0-1047-xilinx, 5.15.0-1087-xilinx-zynqmp, in an emulator with two
   memory nodes) `move_pages` moved a locked huge page, reserved or transparent, and did not move one that io_uring had registered as a fixed buffer. So the program registers its chunks with io_uring first
   and reads the addresses (`/proc/self/pagemap`) afterwards. It looks at them again after every round.
3. **Caches.** The port HP0 does not see the processor's caches. The program cleans and invalidates the lines of a buffer before and after the logic works on it (`dc civac`, which Linux allows to programs).
   While the logic works on a buffer, the processor must leave it alone, also the rest of a 64-byte line at its edges.
   The unit that could translate or refuse addresses between the port and memory (SMMU, `iommu@fd800000`) is `disabled` in all eight KV260 device trees of Ubuntu's two kernels, so the port works with physical addresses. If
   the board runs another tree, look: `cat /proc/device-tree/axi/*mmu@fd800000/status`.
4. **If the program is killed.** A second small process holds the pin. When the program disappears, it stops the masters, waits for "nothing under way", and only then lets the pages go back to Linux.

## The clock

A bitstream cannot set its own clock: pl0 comes from the processor side and keeps the rate of its last setting, usually 100 MHz. The overlay asks for 50 MHz through the driver `xlnx,fclk` (built into both of Ubuntu's
kernels); the script refuses to touch a register before that driver has confirmed clock and rate, and the program measures the rate with a counter in the logic.

Between loading and the driver the logic runs at the old rate, perhaps 100 MHz. The trial image does nothing in that time. An image that does must hold its logic in reset until software has confirmed the
clock (`rtl/shell/README.md`).

## The overlay in the device tree

Merged with `fdtoverlay` into the eight KV260 trees of Ubuntu's packages linux-modules 5.15.0-1087-xilinx-zynqmp and 6.8.0-1047-xilinx (boards revision A and B, modules sm-k26 and smk-k26): all accept it. That shows that
the labels exist, not that the drivers do what they should. Before, only a tree of the KR260 had been tried.

## What has to be there

Root; the kernel options HUGETLBFS, IO_URING, PROC_PAGE_MONITOR, DEVMEM (or uio_pdrv_genirq), XILINX_FCLK, OF_OVERLAY; 4 KiB pages. Both of Ubuntu's Kria kernels have them. A C compiler, or a
`shell_test` built elsewhere for arm64: `aarch64-linux-gnu-gcc -O2 -static -o shell_test shell_test.c`.

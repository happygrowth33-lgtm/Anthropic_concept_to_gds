> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# Block `hbm`: HBM4 as a specification-true model, and the NPU's controller for it (folder rtl/hbm, tb/hbm)

The owner wants HBM to be **only modelled, but by the real HBM4 specification** (JEDEC JESD270-4 and later revisions), and the NPU to be real RTL.
So: the DRAM is a model with commands, banks and timing checks; the controller that issues those commands belongs to the NPU and is RTL.

## Step 1: the parameters, with sources
The JEDEC text itself is not available to us. Collect what is published: `$S/research/hbm4_sweep_1798141898`, `$S/research/chk_hbm4_1798142872`,
`$S/research/hbm4_tools`; simulators on github.com with HBM3/HBM3E/HBM4 configurations (Ramulator 2.x, DRAMsim3 and forks, DRAMSys,
gem5), controller IP documents, arXiv papers that quote JESD270-4, ISSCC/VLSI papers of SK hynix, Samsung and Micron quoted there.
Structure: 2,048 data pins, 32 channels of 64 bits, two pseudo-channels of 32 bits each, burst length 8 = 32 bytes, banks and bank groups per
pseudo-channel and stack ID, rows, page size, 8 Gb/s baseline and the faster grades in use (2.4 TB/s per stack is our nominal case: 9.6 Gb/s,
37.5 GB/s per pseudo-channel; also 8.0 and 11.0), 36 GB twelve-high, ECC and refresh management.
Timing: tCK, tRCD (read/write), tRP, tRAS, tRC, tRRD_S/L, tFAW, tCCD_S/L/R, tRTP, tWR, tWTR_S/L, read-to-write gap, RL, WL, tREFI, tRFCab, tRFCpb,
tRREFD, power-down if used. Every value in `tb/hbm/hbm4_params.json` gets: value, unit, source with exact place, and a class: `jedec-quoted` (a source
that cites the standard), `simulator`, `hbm3-carried-over`, `assumed`. Where sources disagree keep the slower value as default and note the other.

## Step 2: `tb/hbm/hbm4_pc.sv`
One pseudo-channel as a device: row commands (ACT, PRE, PREab, REFab, REFpb), column commands (RD, WR, with and without auto-precharge), one row and
one column command per clock as HBM allows, data storage, read data after RL on a 32-byte port at the right rate, write data after WL. It checks every
timing parameter and every illegal sequence and reports the first violation with its name; counts commands, row hits, refreshes, busy data cycles;
adds up energy per command class from published values (note the source). A second, independent check in Python over a dumped command trace must
agree with the model's own checks.

## Step 3: `rtl/hbm/hbm_ctrl.sv`, RTL of the NPU
One HBF channel owns eight pseudo-channels in lockstep (8 x 32 bytes = one 256-byte word; 8 HBM4 stacks x 64 pseudo-channels = 64 HBF channels x 8).
Client side:
- port R (ring), exactly the HBM port of `rtl/weight_stage.sv`: writes `hw_valid/ready/addr/data[2047:0]`, reads `hr_valid/ready/addr` with data in order
  on `hd_valid/hd_data` without back-pressure. A read accepted after a write to the same address returns the new data. Traffic: one sequential
  write stream (192 GB/s in phases) and one sequential read stream in the same circular buffer of about 16 MB per channel.
- port K (attention): read-only, 4 KiB blocks at random places (16 words each), tags, up to 32 outstanding, and long sequential weight reads; must keep
  a guaranteed share (programmable) without starving the ring.
Device side: command and data buses to the eight models; the PHY is a fixed delay in the bench.
Address map with bank-group and bank interleave so that sequential words never wait for tCCD_L or tRC; page policy; write/read grouping to limit bus
turnaround; per-bank refresh hidden behind other banks; all counters needed for tuning. Same clock as the NPU logic (1 GHz) is easiest if the device clock
is handled as a ratio in the PHY model; explain your choice.
Prove: no timing violation in long random runs (at least 20 million commands in total over several runs), data correct, order rules hold; sustained
bandwidth and efficiency for: write only, read only, 1:1 mix, the real pattern of the ring from `tb/tb_m4.sv` (trace files `*.trace`; gap 0.235 and 0.45
of the layer), random 4 KiB blocks, ring plus attention together. The number that matters: is a share of 205 GB/s for the ring available out of
300 GB/s raw (8 x 37.5) while attention takes the rest, and what is left for attention? -> `results/hbm_efficiency.json`
Then a wrapper `tb/hbm/hbm4_slice.sv` = controller + eight models with exactly the port list of `tb/hbm_model.sv` (module name may differ) so that `tb_m4.sv`
can use it. Synthesis of the controller, area and period.

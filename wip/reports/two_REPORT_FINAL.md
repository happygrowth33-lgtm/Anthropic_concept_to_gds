**Answer for the owner:** Yes, both dies have now run together in one simulation for the first time, and all weights and sums came out right. It was not a full-chip test. It had 2 of 16 channels and small flash dies, and of the compute die only the expert engine. No circuit in `rtl/` holds the finished channel strip (`npu_channel`), so there is no complete compute die to simulate.

## Summary
- **Passed:** cold start of both dies, writing the weights, and three layers of six experts, compared bit for bit. This held without errors (4 seeds) and with errors on the wires and in the flash cells (2 seeds).
- **Most serious finding:** the compute die cannot write its weights into the flash. The write wires are tied to 0 and no block drives them, so my bench had to drive them.
- **Lost link or channel reset during reads:** in 5 of 5 runs the engine stood still for ever once only the link was repaired. After a reset of the whole engine, all layers were right. This is the known open fault, now shown with both dies.
- **Planted faults:** all 22 were played and 21 found. Number 12 was not found, because of a gap in a shared test model.
- **Speed with 128 planes: no number yet.** The cold start works; the layers are still running.
- **After the restart** I had to redo the speed build and the hunt. Still missing are the speed number, `channel_reset_under_reads` seed 2 (cut off, not repeated), and the lost-link repair through both dies.

## What was simulated
| Part | Here |
|---|---|
| Compute die | Real: `expert_engine` with 2 channel strips (read lanes, link end, adapter, staging, FP4 tiles, SwiGLU, FP32 sums). Tiles have 4 rows instead of 32 |
| Base die | Real: all of `hbf_base_die`, with 2 channels |
| Models | PHYs and wires, flash dies, HBM |
| Played by the bench | Control processor, host, writer of the flash, source of the activations |
| Size | 16 planes per channel, 16 pages per block; 3 layers, 6 experts 256/256, 16 tokens |
| Data | 360 pages (1.47 MB) per channel, written once and read back |
| Length | 212,000 to 324,000 cycles at 1 GHz per run |

Compared bit for bit in each run: 46,080 words of 64 bytes from the lanes and 12,288 FP32 sums. The lost-link runs compare 16,384 to 20,480 sums, because layers are repeated.

## Results
Logs are in `$S/dbg/chip/two_work/logs/`.

| Test | Result | Log |
|---|---|---|
| Cold start and layers, seeds 1–4 | Passed. Links up after 1.6–1.7 us, READY after 139 us; written at 33–34 GB/s per channel | `cold1_4.log` |
| Layers with errors, seeds 1–2 | Passed. 468–517 wrong checksums and 284–318 repeats per channel at the compute die | `errors1_2.log` |
| Link lost, seeds 1–2 and hunt control | Passed. Link back after 12–13 us, layers right 83–89 us after the loss | `lost1.log`, `lost2_cut_off.log`, `hunt1.log` |
| Channel reset, seed 1 and hunt control | Passed. Link back after 56–59 us, layers right after 130–132 us | `lost1.log`, `hunt1.log` |
| Cold start with 128 planes | Links up after 1.6 us, READY after 242 us, tables and data kept | `speed2.log` |
| Speed without the link (reference) | 191.6 GB/s per channel, 121.2 us per layer (needed: 191.5) | `ref_speed.log` |
| Widths of both dies near product size (4 channels) | Lint only: 0 messages | `lint_product.log` |

- The recovery times use shortened limits, so they are not product values.
- The restart ended `link_lost` seeds 1 and 2 before the runner's return code. The simulator's own summary says PASS=1 FAIL=0 for both.

## Planted faults: 21 of 22 found
All control scenes without a fault passed.

| How it was found | Numbers |
|---|---|
| Wrong sums or words | 1, 2, 4, 7, 8, 9, 15, 18, 20 |
| Engine stands still | 3, 5, 13, 14, 16, 17 |
| Check in a circuit or model | 6, 19, 21, 22 |
| Link does not return, or no interrupt | 10, 11 |
| **Not found** | **12:** flit accepted although the checksum of its second half is wrong |

- 20 and 21 were played before the restart (`hunt1_cut_off.log`).
- **Why 12 was missed:** `tb/hbf_die/phy_model.sv:158–159` always damages the first 512 bits, so the first checksum already refuses the flit. The circuit is not in doubt: `tb/ucie/adapter` finds the same fault.
- I stopped the hunt by hand after its last control (return code 143). Fault 12 was therefore not played in the four scenes that damage no flits.

## Faults and gaps
None is repaired in the repository.
1. **No way to write the flash.** `rtl/npu/npu_rd_core.sv:44` and `:73`, `npu_edge_a.sv:21`, `npu_strip.sv:74`. The planned `eng_copy` exists only in `docs/design/soc.md`. No patch: a block is missing.
2. **`npu_channel` is used nowhere.** `rtl/engine/expert_engine.sv:153` still takes `eng_channel`.
3. **Lost link stops the read lanes.**
   - Place: `rtl/hbf_rd_lane_ctl.sv:218–223`; the addresses are swallowed at `rtl/link/npu_host.sv:93`.
   - Smallest test: `reviews/later_findings/lost_link/run.py`.
   - `proposal.patch` passes the small benches: 10,240 of 10,240 words arrive (4,096 before), and `tb/npu` passes 6 of 6. It has not run through both dies.
4. **No ADMIN commands from `npu_channel` over the main band.** The join exists only in `tb/hbf_client/npu_hbf_join.sv`.
5. **Nothing on the compute die drives `RESETSB_n`/`RESETBD_n` or reads READY/CATTRIP.** `soc.md` does not name them.
6. **Reset instruction is wrong if the link is already down** (`docs/notes/notes_hbf_die.md:35`).
   - The link comes up after 1,180 ns and drops again at 2,260 ns. It stays up if the own reset comes 5 us later (`race1.log`).
   - Firmware must wait for the base die's reset, or read register 0x25C.
   - Smallest test: `$S/dbg/chip/two_work/trial/race.py`.
7. **Gap in the PHY model (fault 12).**
   - Patch: `$S/dbg/chip/two_work/prop/phy_model_damage.patch`.
   - It is lint clean but not run. It changes the random course of all stored `tb/hbf_die` runs, so applying it is your decision.
8. **Minor:**
   - `LB_W=1` cannot be built (`rtl/hbf/hbf_blk_eng.sv:237, 928, 932`, `hbf_csr.sv:445`); the product has 6.
   - `BANK_LG` is not passed on, which is right for 128 planes.
   - A type 10 reset also clears the interrupt mask 0x374.
   - `tb/engine/tb_engine.sv:184` can take a random start at time 0.

## Not shown by any run
- `npu_channel` itself, 16 channels on both dies, or the registers to the flash dies
- upper address bits, product-size limits, or blocks going bad
- full tiles with real arithmetic, or a real PHY

## Files for the repository
No existing file was changed.
- `$S/dbg/chip/two/tb/two_die/` (12 files with README)
- `$S/dbg/chip/two/reviews/later_findings/lost_link/proposal.patch`
- `$S/dbg/chip/two/results/two_die_tests.json`
- `$S/dbg/chip/two/results/two_die_faults.json`

| Command | Processor time |
|---|---|
| `python tb/two_die/run.py small` | 11–12 min build, 3–4 min per test |
| `python tb/two_die/run.py faults` | 12 min build, about 20 min run; ends as failed until fault 12 is found |
| `EXPERTS=6 LAYERS=3 SKIP=1 python tb/two_die/run.py speed` | 6 min build; run time not known yet |

Memory is 1.3 GB while building and about 170 MB per simulation.

## About the evidence
- `two_die_tests.json` holds only channel reset seed 1 and link lost seed 2. The cold-start and error seeds ran with earlier bench files; the hunt's controls repeated those scenes with the final ones.
- `two_die_faults.json` has no rows for 20 and 21. I corrected its seed field and removed machine paths; no result was changed.
- The hunt's simulator also contained my lost-link repair, switched off.
- After the runs I changed one array size in `tb_two.sv`, so a fresh build gives other checksums than the stored ones. With the old value they match exactly.
- The first two speed starts failed at time 0 through mistakes in my bench. The current run uses the 15:06 simulator with a workaround; the repaired bench has not been built.

## Still running, as you agreed
The speed run holds place 7. Its priority goes back to 0 at 15:30, and it stops by 19:10 at the latest. I expect it to end between about 16:00 and 17:00. Handing in this report ends my run, so I cannot send the number myself. It will be in `$S/dbg/chip/two_work/logs/SPEED_RESULT.txt`; compare it with 191.6 GB/s and 121.2 us.

## Question for the owner
Should the lost-link fault be repaired in the circuit? The repair adds a pin to the read-lane blocks, so their layouts have to be done again. Without it, one lost link means resetting the whole engine of that stack, including its healthy links.

Nothing here comes from memory, and there is nothing new to save.


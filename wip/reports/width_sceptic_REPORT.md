# Check of the bus-width study (sceptic), 26 December, 14:30 UTC

## Summary
- **Verdict: into main after the repairs below.** No recalculated number was wrong, but several texts are, and `--check` is too weak.
- **The planned widths hold.** Page by page at 294K tokens, ring link (way back), near link and store at their planned widths cost neither main model anything measurable. With the flash link at 219.4 GB/s, a wider bus brings at most 0.6 % in the step model.
- **Two result ports: really too small.** I get the same loss in three ways for V4.1-Flash: step model -11.9 %, page by page -10 % (two seeds), by hand -11.6 %. 85 of the 98 µs lost per layer come from one product (1,280 inputs, 32,768 outputs). M4 loses nothing.
- **288 bits into the store: too small only with 8-bit activations.** V4.1-Flash loses 3.5 % (step model) or 3.0 % (page by page). Today's engine takes only 4-bit activations; with those it is 0.7 %. The page does not say so.
- **Four lanes: they cost the two main models nothing.** The loss is in other files (mean 3.5 | 1.4 %). With 4-bit activations the mean is 0.9 | 0.4 %.
- **The order of the changes should be turned round.** The "first change" (link at 219.4 GB/s) brings **0.0 % for hours** in the study's own table (page line 247). Full speed lasts 29 to 37 ms, a quarter of an M4 step. The result ports count in bursts and for hours (-12 to -13 % with spare HBM filled).
- **The cost of a 1,024-bit network is not settled.** The study says -10.7 % for V4.1-Flash and -4.8 % for M4 at 294K. Limiting only the rate out of each port, I get -1.9 to -4.7 % and 0 to -0.1 %. The area saved is about 5 mm², not 8.
- **`--check` found none of four planted wrong results**, although two of them stood in the answer. My patch finds five of five.
- Redone after the restart: the M4 series with half of all layers, and the HBM bench. Still missing: my own RTL run of the result ports, and the network inside the page simulator.

## Claims
| # | Claim | Verdict | What I did |
|---|---|---|---|
| 1 | Check passes, widths agree | confirmed, with a limit | Repeated: 42 widths, 25 buses. 5 of 5 planted widths found, 0 of 4 planted results |
| 2 | Plan right, three widths of today too small | confirmed for the plan and the ports; the other two only with 8-bit activations or other models | Page simulator, hand calculation, step model with 4-bit activations |
| 3 | Bottleneck is the flash link, then HBM | confirmed | All 14 rows of `limits` recalculated, 0 differ. By hand 191.4 of 192 GB/s for M4. "98 \| 94 %" is the busiest millisecond; the mean at 114K is 90 \| 86 % |
| 4 | Link at 219.4 GB/s: M4 +12.2 \| +11.1 \| +9.0 %, page by page +6.4 % | confirmed for bursts only | M4 +6.4 % with two seeds, and with 33 instead of 8 of 64 layers played. V4.1-Flash +1.4, +1.4, +0.2 % with three seeds. Nothing at 3 µs per sense |
| 4b | At 240 GB/s M4 is slower because HBM writes at most 214 GB/s | number confirmed, **reason wrong** | HBM bench: 256 GB/s when only writing, 217.7 with 240 offered. In the simulator four layers run faster (1,786 to 1,797 µs), then the ring backlog collapses |
| 5 | Eight result ports, 0.34 mm² | confirmed | See summary; area recalculated. The RTL value of 75.2 cycles was not repeated; the plan has 75.5 from another measurement |
| 6 | 576 bits and eight lanes | confirmed with the limit above | Load formula agrees with the engine bench in RTL (531 against 528 words per pair, 357 against 356). Loss by hand for four files within about 2 points |
| 7 | Network keeps 2,048 bits; 1,024 saves 8 mm² | decision plausible, **costs and area not settled** | 93 and 80 % of the tracks confirmed by hand. With the faster link the step model gives M4 -6.0 \| -7.3 \| -10.1 % |
| 8 | Ring link keeps 1,792 bits | confirmed, even stronger | Way back alone at 898 bits, page by page: V4.1-Flash -9.4 %, M4 -32 % (settings unchanged). "224 GB/s in RTL" holds only for the packing circuit |
| 9 | No cut pays; 5 J of buses, 186 J elsewhere | confirmed | Energy added again; 256 bits for results cost 0 to 0.5 % page by page |
| 10 | For hours heat counts | confirmed | All 12 rows recalculated, 0 differ |

All 43 rows of the sweep and combinations came out identical for the two main models. For all 38 files I repeated 8 rows, also identical. Without the three invented files no conclusion changes.

## Numbers (294K tokens, 128 requests, page by page)
Base: V4.1-Flash 11,452 tok/s, M4 3,809. The neighbour's simulator of 13:42 gives the same two.

| Change | V4.1-Flash | M4 | Step model, V4.1-Flash \| M4 |
|---|---|---|---|
| 2 result ports | -10.1, -10.0 % (two seeds) | not run | -11.5 \| -0.1 |
| Store 288 bits | -3.0 % | 0 | -3.4 \| -0.1 |
| Both | -12.5 % | not run | -14.9 \| -0.1 (with four lanes) |
| Bridge, one module | -7.1 % | -0.4 % | -9.8 \| -0.2 |
| Bridge, four modules | +1.9 % | not run | +1.3 \| 0 |
| Near link 1,792 bits | 0 | 0 | base |
| Ring link back, 1,796 bits | 0 | 0 | base |
| 1,024-bit network, 102 GB/s per port | -1.9 % | 0 | -7.6 \| -1.4 |
| Same, every port at the slowest rate (75 GB/s) | -4.7 % | -0.1 % | - |

- If HBM had to wait for the 102 GB/s port, the losses would be -8.2 and -14.6 %. The plan's 32-block buffer in the node should prevent that.
- Command: `python psim2.py m=v41f,act=2` in my folder (`psim3.py` for the network rows). Logs: `log/psim.jsonl`, `log/psim_near.jsonl`, `log/runs13.log`.
- Other logs in the same `log` folder: `hbm_fast.log`, `own_hand3.log`, `own_act.log`, `own_act_all.log`, `own_chain.log`, `own_mix.log`, `own_rest.log`, `own_real.log`, `own_planes.log`, `plant_json.log`, `plant_check2.log`.

## Faults and proposed texts
Lines are in `$S/dbg/soc/pkg/model/bus_widths.py` unless marked "page" (`$S/dbg/soc/pkg/docs/bus_widths.md`). I repaired nothing in `pkg`.

**Must change before main**
1. **1434-1438 (link).** Put the result ports first, and add: "For hours it brings nothing: heat allows 0.60 TB/s per stack, and full speed lasts 29 to 37 ms, a quarter of an M4 step. With the 114 planes that fit on a die a sense may take 2.1 µs; at 3 µs the gain is zero."
2. **1418 (answer 2).** "The link brings nothing" contradicts +6.4 % in answer 4, because it uses the 240 GB/s run. New: "219.4 GB/s bring +6.4 %, 240 GB/s nothing with the settings tried".
3. **1259-1261 (page 267-268).** Replace the 214 GB/s reason by: "the ring then asks HBM for more than it can write beside the reads of the attention tiles. Few settings were tried, and the link can always run slower."
4. **1444-1447 (answer 6).** Add: "Both belong to 8-bit activations (step 13 of the plan), which today's engine cannot take. With 4-bit activations 288 bits cost V4.1-Flash 0.7 %. Four lanes cost neither main model anything."
5. **1448-1453 (answer 7).** "saves about 5 mm² per die (8 by the plan's area formula, 5.0 with the synthesised router)", and "page by page, with only the rate of the ports limited, V4.1-Flash loses 2 to 5 % and M4 nothing; the network itself is not in that simulation."
6. **932 and 1500-1533 (`--check`).** Apply `$S/dbg/soc/work_width/sceptic/check.diff`. It passes on today's results, needs 26 s of processor time, and applies cleanly (dry run). Then change page line 467 ("four rows of the sweep").
7. **Page 362-363 (two DMA rows, 123.7 and 140.7 GB/s).** Measure again or mark them. The DMA checker found at 13:06 that the tiles never read the ring in runs before 13:05.
8. **Files named by the page but missing in `push_new`:** `rtl/soc/{beat_pack,chan_dma,mesh_node}.sv`, `tb/soc/{mesh,dma}`, `model/sim`, `docs/notes/notes_package_sim.md`. The last still holds the placeholders `@@ANSWER@@`, `@@SHORT@@`, `@@FULL@@` and `@@REASONS@@`. Bring them along or write "not yet in main".
9. **Run `--page` last.** One line number of `soc.md` has moved (304 to 302).

**Should change**

10. **1439-1443 (answer 5).** Add: "`attn_head`, `attn_trunk` and `attn_group` then have to be laid out again".
11. **1406 and 1454 (answer 8).** "The packing circuit carries 224 GB/s in RTL; the link with registers and credits is not built yet." Call the losses at 896 bits "at least".
12. **1425 (answer 1).** "38 model files (35 real, 3 invented)".
13. **1431 (answer 3).** Add "in the busiest millisecond".
14. **Page 252.** Not "every page of a step": 8 of 64 layers are played for M4 and 13 of 40 for V4.1-Flash; they count for the others.

Side finding for the simulator's owner: two runs with `b_ns=2.286` never ended; with 2.28125 they do. I suspect rounding at `tB - t > 512 * c->b_ns` in `model/sim/channel.h` (not proven).

## Done and not done
- **Done:** statements tested, faults planted, gaps looked for, repair of the check written and tested. The designer's three patches: `benches.diff` and `studies_paths.diff` apply to `push_new` (dry run only); I did not test `index_entry.toml`.
- **Not done: result ports in RTL.** Command, after `benches.diff`: `dbg/slot python tb/attn/run.py ports ROWS=128 NR=64`.
- **Not done:** the means over all files in the other 35 rows, page-by-page runs at 8K and 114K, and new settings of share and ring for each narrower width.
- **Not possible yet:** eight lanes and 576 bits with 8-bit activations in RTL, because no such circuit exists.

## Files
- All mine are in `$S/dbg/soc/work_width/sceptic` (16 MB). Outside it I only added two notes to `$S/dbg/soc/mail/width.md`.
- None of my processes is still running.

## Questions for the owner
1. Eight result ports: yes or no? This should be decided before `attn_head`, `attn_trunk` and `attn_group` are laid out further.
2. May the plan count with 219.4 GB/s? It needs our own base die and helps only in bursts, so it is less urgent than the first question.


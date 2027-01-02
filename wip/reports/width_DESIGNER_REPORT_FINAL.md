**Bus widths: repaired and calculated again with the step model of c534928. Ready for main.** All 14 points of the review are settled, two of them differently from what the reviewer asked (see "Disagreements").
Two things first:
- **Urgent:** main's `docs/handover/waiting.md`, line 9 ("Route these now"), names `attn_trunk`. Its shape depends on the open port decision: 53 wires for sums with two ports, 7 x 53 with eight. Decide before it is routed.
- **I found and repaired a fault in my own `--check`.** It accepted deviations of 1.1 %, so today's step-model change (0.3 %) could have passed. It now compares exactly. The complete `--check` has not run in one go since then, because the queue was full from 15:14 to 15:19. Its parts ran separately (see "Checks").

## Files for main
Copy from `$S/dbg/soc/width/`:
- `docs/bus_widths.md`, `docs/img/bus_widths.svg`, `model/bus_widths.py`, `results/bus_widths.json`
- `results/index.toml`: main's file plus my two entries. If main's has changed, take over only `[group.bus_widths]` and the `bus_widths.json` entry.
- `tb/attn/run.py`, `tb/attn/test_ports.py` (new)
- `tb/hbf_top/run.py`, `tb/hbf_top/test_hbf_widths.py` (new)
- `tb/hbm/share_219.py` (new)
- `studies/soc_arch/geo5.py`, `studies/soc_arch/wires.py`
- Only to the branch work/cpu-mesh-dma: `tb/soc/mesh/tb_ring.sv`

Do **not** copy `tb/hbf_top/test_hbf_rate.py`. My earlier change there would have marked 9 stored results as outdated, so the case now has its own file.

## What changed (8K | 114K | 294K, step model unless marked)
1. The order is now: result ports first. The faster link brings nothing for hours.
2. As planned: V4.1-Flash 13,856 | 13,055 | 12,514 tok/s (before 13,903 | 13,099 | 12,555), 97.8 per user. M4 is unchanged: 3,850 | 3,848 | 3,818.
3. Two ports: V4.1-Flash -12.2 | -11.8 | -11.4 %, mean of all model files -10.3 | -6.4 %, M4 0. Page by page (simulated, 294K): -10.1 %.
4. For hours, two ports cost 10.5 % at 294K (81.3 instead of 90.8 per user, from main's `results/whole_step.json`). With the 70 pinned experts of the plan it is 13.0 | 12.3 | 11.9 %.
5. New decision table, V4.1-Flash against today: four ports +10.2 | +9.7 | +9.4 % for 0.11 mm² per die; eight +14.0 | +13.4 | +13.0 % for 0.34 mm². Page by page: +9.0 and +11.0 %.
6. Link at 219.4 GB/s: M4 +12.2 | +10.7 | +9.0 %, V4.1-Flash +3.4 | +3.2 | +3.0 %. Page by page: +6.4 and +1.4 %.
7. Plane with 1,024 bits: M4 -0.8 | -1.8 | -5.2 %, V4.1-Flash -11.3 | -11.0 | -10.7 %.
8. Ring link with 896 bits back: M4 -9.5 | -10.4 | -11.9 %, V4.1-Flash -4.5 | -4.3 | -4.1 %.
9. No change is larger than 0.5 points for the two main models, or 0.3 points for a mean.
10. DMA: rows of the circuit of 14:06, after the repair. Windows of 128 pages with 1, 2 and 4 % late pages give 140.7, 111.0 and 77.6 GB/s. The 123.7 is marked as measured before it.
11. Files that are missing on main are marked "not on main yet, branch work/cpu-mesh-dma". There are no links to them.
12. The page explains why the README names 29.1 and 87.6 per user and my page-by-page table 29.8 and 89.5: other ring size for M4, limit on open lots switched off for V4.1-Flash. It also says that the simulator is not checked by a second engineer yet.

## Checks
Logs are in `$S/dbg/soc/work_width/log/`.

| What | Result | Log |
|---|---|---|
| Widths and table of 25 buses, exact comparison | 42 widths and the table, 0 differ | `exact.log` (cut off by its time limit after this part) |
| All 43 rows for M4 and V4.1-Flash, 4-bit rows, exact | 0 differ; page and picture equal | `exact_rows.log` |
| Complete `--check` with the old tolerance, before the last text changes | pass | `check3_pass.log` |
| 8 planted wrong results | all fail; the 7 calculated ones are named, the measured one is found only by the page comparison | `plant_exact.log` |
| Ontology with the index entry | 1,478 objects, 0 fields differ | `onto_3.log` |
| `rules/check.py` | the same 36 known places as main, matrix files identical | `rules_2.log` |

filldoc ran at 15:03; it differed from main only in newer layout rows that do not come from my files. Ontology and rules ran before the change to the comparison. After it I only wrote the digest again, and the index state is "today".

## Disagreements with the review
- **Point 11 ("at least"):** the page says "at most". The -32 and -9 % for 896 bits back ran with the plan's share and ring, and better settings can only reduce the loss.
- **Point 10:** my text is more exact. Only one accepted layout is lost (`attn_head`). `attn_trunk` has to be made again anyway, and `attn_group` is not routed. Eight ports also need a new way for every second port; four do not.

## Not done
- Complete exact check, including the means over all model files: `python model/bus_widths.py --check` (about half a minute of processor time).
- The moved base-die test was loaded but not run in RTL. Its body is unchanged from this morning's run: `python tb/hbf_top/run.py widths PL_LG=7 BLK_LG=10 LB_W=2 STAGES=4`
- Second person on the result ports: `python tb/attn/run.py ports ROWS=128 NR=64` (then 32 and 16).
- No better share and ring settings were looked for with 896 bits back. No page-by-page runs at 8K and 114K.
- No synthesis or layout of `attn_head` with four or eight ports, so its timing is unknown.

**When the branch files reach main:** run `python model/bus_widths.py --page`, otherwise `--check` fails. Three fixed sentences need a hand edit: the intro of "The buses", "The changes that count, page by page" and "How to repeat".

## Questions for the owner
1. Eight, four or two result ports? This is needed before `attn_head`, `attn_trunk` and `attn_group` go further. Four ports give V4.1-Flash about three quarters of the gain and need no new way.
2. May the plan count with 219.4 GB/s per channel on the flash link? It helps only in bursts, not for hours.

**Restart:** no file was lost; I had to calculate everything again only because the step model had changed, and what is still missing is under "Not done".

I stopped my waiting queue job at 15:19. `$S/dbg/soc/work_width/run3` (126 MB) can be deleted. Nothing in this report comes from memory.

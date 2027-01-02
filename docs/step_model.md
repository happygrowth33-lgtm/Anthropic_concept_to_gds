<!-- model/whole_step.py and model/explore.py write the two tables; change the rest here. -->

# How long a whole decode step takes

A decode step gives every request its next tokens. `model/whole_step.py` calculates its length with all work in the real order. `model/package_model.py` lets all work between two layers of experts overlap; no schedule is faster than that, so it gives the upper limit. **Both are calculations.** No circuit has run a whole step yet. **A simulation of whole steps, page by page (`model/sim`), gives less, and a second engineer has checked it on 26 December:** 29.1 tokens per second and user for M4 and 87.6 for V4.1-Flash instead of 29.8 and 97.8, for hours 6.4 and 28.3 instead of 6.5 and 29.1, with experts in spare HBM 73.8 to 76.3 instead of 90.8, and 79.8 with the two result ports that the layouts have ([README](../README.md#results-so-far), [notes](notes/notes_package_sim.md)). Where the two differ, take the simulation; this page explains the calculation. Single layers of both models have run in the circuits of one channel (see [How far it is tested](#how-far-it-is-tested)).

<!-- steps -->
| 128 requests of 294,000 tokens | MiniMax M4, tok/s per user | per package | TB/s per stack | DeepSeek-V4.1-Flash, tok/s per user | per package | TB/s per stack |
|---|---|---|---|---|---|---|
| Upper limit (`package_model.py`) | 31.2 | 3,991 | 2.86 | 128.4 | 16,437 | 2.65 |
| The same work, all of it at once | 30.1 | 3,851 | 2.76 | 111.4 | 14,264 | 2.30 |
| **Base case: work in its real order** | 29.8 | 3,818 | 2.74 | 97.8 | 12,514 | 2.02 |
| Attention tiles with the two result ports of today's circuit | 29.8 | 3,816 | 2.74 | 86.5 | 11,073 | 1.79 |
| Experts in spare HBM | 31.8 | 4,069 | 2.70 | 101.2 | 12,954 | 1.33 |
| With new requests | 25.7 | 3,283 | 2.35 | 75.0 | 9,601 | 1.55 |
| 3 µs to read a page, 114 planes that fit on a die | 24.9 (85 requests) | 2,114 | 2.28 | 92.9 | 11,885 | 1.92 |
| Compute die and flash stacks from the slow corner | 15.8 | 2,018 | 1.45 | 63.8 | 8,164 | 1.32 |
| For hours, flash at 85 °C (0.60 TB/s per stack at most) | 6.5 | 833 | 0.60 | 29.1 | 3,719 | 0.60 |
| For hours at 85 °C, experts in spare HBM (0.60 TB/s per stack at most) | 7.0 | 897 | 0.60 | 90.8 | 11,623 | 0.51 |
| For hours at 105 °C (0.90 TB/s per stack at most) | 9.7 | 1,236 | 0.89 | 43.2 | 5,526 | 0.89 |
| For hours at 85 °C, eight stacks of 8 dies, 4 HBM4 (1.20 TB/s per stack at most) | 24.8 (96 requests) | 2,385 | 1.14 | 81.2 | 10,388 | 0.84 |
<!-- end of steps -->

Every row, with its planes, its GiB per stack, its number of requests and what holds it up most, is in `results/whole_step.json`. The rows "for hours" let a stack read no faster than heat allows, on average over every layer. An average over a whole step would not do, because a step at full speed heats the flash above its limit. The rates come from `model/heat.py` ([heat.md](heat.md)); nothing is measured. A separate program agrees with it when both get the same inputs; with its own it gives less. If the chips may get up to 105 °C, the hottest flash has about 102 °C, and its data last about 5 hours. Blocks with experts are written again within half an hour anyway, because reads disturb them. But the maker of the flash has to confirm how many reads and writes a block stands at that temperature.

## Which package keeps its speed for hours

<!-- packages -->
| For hours at 85 °C | MiniMax M4, tok/s per user | life in years | tok/s per user for 5 years | DeepSeek-V4.1-Flash, tok/s per user | life in years | tok/s per user for 5 years | Interposer |
|---|---|---|---|---|---|---|---|
| 4 stacks of 16 dies, 8 HBM4 | 7.0 | 1.4 / 11.4 | 2.0 / 7.0 | 90.8 | 1.7 / 13.4 | 32.9 / 90.8 | 4,956 mm² |
| 6 stacks of 16 dies, 6 HBM4 | 9.8 | 1.4 / 11.5 | 2.8 / 9.8 | 79.7 | 1.6 / 12.8 | 25.5 / 79.7 | 5,460 mm² |
| 8 stacks of 16 dies, 4 HBM4 | 12.8 (110 requests) | 1.4 / 11.6 | 3.7 / 12.8 | 68.7 | 1.6 / 12.8 | 22.0 / 68.7 | 5,460 mm² |
| 8 stacks of 12 dies, 4 HBM4 | 17.4 (110 requests) | 0.8 / 6.4 | 2.8 / 17.4 | 87.9 | 1.0 / 7.7 | 17.2 / 87.9 | 5,460 mm² |
| 8 stacks of 8 dies, 4 HBM4 | 25.0 (110 requests) | 0.4 / 3.0 | 1.9 / 14.5 | 88.2 | 0.6 / 5.0 | 11.5 / 81.5 | 5,460 mm² |
<!-- end of packages -->

Every row is the fastest package with so many stacks: HBM4 of 36 GB, one or two expert tiles per flash channel (today's circuit has two), as many attention tiles as have a place beside them, with or without experts in HBM. The first number of a pair is for the flash as built (blocks of 1,024 pages that stand 0.5 million reads), the second for published values (256 pages, 1 million reads). The columns "for 5 years" slow the package down until its flash lives that long.

- **MiniMax M4** reads nearly all its experts from flash. For hours it needs many stacks with few dies. Eight stacks of 8 dies hold no more flash than today's four of 16 but read it four times as fast, so they wear out four times as soon.
- **DeepSeek-V4.1-Flash** has most of its experts in spare HBM when the flash has to stay cool. The package of today remains the fastest.
- As built, wear is a harder limit than heat for every package. The size of a block and the reads that it stands decide how fast a package may be for years.
- Stacks of 8 dies need two UCIe modules in each of the four groups at the edge of the die, a new floor plan of the compute die, and a larger interposer than today's package.

All variants, also with 105 °C and with HBM4 of 48 GB, are in `results/lasting.json`.

## What it counts

- **Order.** A layer is a chain: matrix products and attention on the FP8 tiles, then a program on the vector tiles, then the next product. Each part waits for its operands. Up to four groups of requests pass through the chain at the same time. The experts of the next layer come from flash meanwhile and wait in a ring in HBM until the router has chosen.
- **Shapes.** A product is cut into rectangles of tiles and whole rounds of requests; outputs are filled up to 32, 64 or 128. This is why 128 tiles do not work all the time.
- **Result ports.** The sums of an output also need their time to leave the tile. The base case counts on eight result ports per tile. Today's circuit has two of them, with room for two outputs: an output then takes 75.5 cycles at least, however short its product is (measured with 128 rows on 26 December, `tb/attn`). M4 has next to no product that short. V4.1-Flash loses 12 % with cool flash and 10 % for hours with experts in HBM. The number of ports is a setting of the circuit (`NR`); four of them bring back three quarters of the loss ([bus_widths](bus_widths.md)).
- **HBM.** Single entries of keys and values count as pieces of 512 bytes; today's controller reads whole blocks of 4 KiB. That costs M4 nothing and V4.1-Flash 9 % (89.0 instead of 97.8 tokens per second and user; with two result ports 81.0 instead of 86.5; for hours with experts in HBM 85.5 instead of 90.8). The controller for pieces is being built. The rates that the circuit of the controller reached, the share it gave attention while the ring was filling, and at most half a layer or 128 half experts in the ring.
- **Two dies.** The fixed weights stand in one place, small matrices in both dies. Operands and results cross at 236 GB/s each way.
- **End of a step.** Output matrix for every token that is computed (15 per request with M4), draft model, 60 µs for the control processors.
- **Other work of the flash.** Blocks that are written again after too many reads, and new keys and values. They go into the pauses of the reads; what does not fit makes the step longer. **Nothing places them there yet:** the base die only reports which block is due, and the control processor that should do the rest is a plan ([soc.md](design/soc.md), step 18). If the rewrites come at any moment, M4 falls from 29.8 to 6.7 tokens per second and user or less, V4.1-Flash from 97.8 to 26.2; for hours from 6.5 to 3.2, and from 90.8 to 47.5 with experts in HBM (rows "nobody plans the writes" of `results/whole_step.json`).
- **Crowded experts.** Every token chooses its experts at random. An expert with more than 32 tokens (16 with 8-bit inputs) is computed again from HBM, and the busiest stack ends the layer.
- **Room.** Requests that fit into HBM and flash, blocks that fit on the compute dies, stacks that fit on the interposer.

## What it leaves out

- The first pass over a long prompt. The row "with new requests" adds 650 new input tokens for every 770 tokens of an answer ([trace](https://arxiv.org/abs/2612.09588), section 8.1).
- Second reads of pages whose read voltage has moved. One such page in 1,000 costs a channel that only reads 8 to 9.5 % of its rate, 20 in 1,000 cost 44 to 46 % (simulated, `python tb/npu/run.py long` and `cells`). In whole layers of V4.1-Flash, which leave the channel time to catch up, 1 in 1,000 cost 5 % (one channel, 12 such pages, 26 December). A stack loses far more than a channel: in the simulation of whole steps ([README](../README.md#results-so-far)) one late channel holds up the other 15, and with the circuits of today 1 such page in 100,000 takes V4.1-Flash from 87.6 to 63.0 tokens per second and user. A repair is being built. A [study](https://arxiv.org/abs/2611.14776) counts on 1 read in 10,000; no maker has published a number.
- Refresh of old data, and channels that differ from each other: the slowest one would set the time.
- Attention that waits longer than the measured shares of HBM say, when all parts run together for the first time.

Assumed or calculated, not measured: 0.8 µs between two parts of a chain, 95 % of the cycles for a tile that has its operands, 3 ms to erase a block, and the network on the compute die, which is not built. The accepted tokens per step are published values; for M4 they come from a simulation (4.16) and were measured between 4.23 and 4.6.

## How far it is tested

`python model/whole_step.py --check` runs these tests on all model files and ends with an error if one fails:

- The experts take as long as in `model/channel.c`, within 1.5 %. That program meets the 113 runs of one channel in `results/m4_*.json` within 2.2 %. The runs with both dies are below; the small ones among them are up to 27 % longer than calculated.
- With everything but the flash free, the flash never waits (0.2 %). With all work at once, the step meets `package_model.py` within 6 %; the difference is tiles that are not filled, which that model does not know.
- More of any part never makes a step longer (0.15 %), and half of it never shorter. A longer pause between two layers never makes it shorter.
- Writes of the flash, the heat limit and stacks of 8 dies change the step by what they take.

- Five errors are planted, one after the other. Each of them is found.

**Beside the circuits** (26 December, the full layer of V4.1-Flash repeated by a second engineer to the cycle, [notes](notes/notes_perf.md)). One flash channel of the product size, with the circuits of both dies and the timing of HBM4, ran whole layers with the load of 128 requests, 114,400 tokens each, V4.1-Flash with 4-bit activations. The pause of attention is the one of this model; only the time behind it was measured:

| 96 experts per stack, µs | Pause, given | Circuits, link 219.4 GB/s | This model, 192 GB/s | `model/channel.c`, 219.4 GB/s |
|---|---|---|---|---|
| MiniMax M4 | 941.4 | 1,061.5 | 1,005.7 | 917.8 |
| DeepSeek-V4.1-Flash | 376.1 | 290.8 | 316.8 | 276.9 |

The model counts 192 GB/s for the link, as the standard promises; its circuits carry 219.4. With that rate in the calculation, too, the experts need 5 % (V4.1-Flash) and 16 % (M4) longer in the circuits. The model leaves out that the first tile waits at the start of every layer (9 to 16 µs with V4.1-Flash, 41 to 46 µs with M4), and M4 loses time by a register setting: better ones are being tried. The other 63 channels, the circuits of attention and the network were not in these runs. These layers are not put into the steps of this page: they have another link, another number of tokens and, for V4.1-Flash, other activations.

## Other models, other packages

A model is one file: its layers, its experts, what it keeps per token. `model/step/models/` holds the public ones that we described and, in `future/`, some that do not exist yet. `model/step/format.toml` explains every field; a new kind of layer is written down as a list of its products and reads. Every part of the package can be changed on the command line:

```
python model/whole_step.py kimi-k3 ctx=32000 requests=64 flash=6 hbm=6 fp4=1 tiles=80 tr=3 planes=96
```

`model/explore.py` searches through thousands of packages with the fast model, calculates the best ones again with this one (`results/explore.json`).

<!-- Template of docs/heat.md: change the text here, then run tools/filldoc.py, which puts in the numbers and the tables from results/heat.json. -->

# How fast an HBF stack can be read for hours

At full speed, an HBF stack of 16 dies gets too hot after {{heat.ms}} ms. This page says how fast it can be read for hours, how that was calculated, and what would raise it.

**Nothing here is measured.** No heat measurement of an HBF stack has been published, so every value comes from a calculation with published material data. Two programs with different methods, written separately, give the same results. `model/heat.py` contains both and writes `results/heat.json`.

## Result

| Stack | Read speed for hours, TB/s | Likely range | What the link allows |
|---|---|---|---|
| 16 dies, hottest flash at 85 °C | **{{heat.16}}** | {{heat.16.low}} to {{heat.16.high}} | {{heat.16.peak}} |
| 12 dies, 85 °C | {{heat.12}} | {{heat.12.low}} to {{heat.12.high}} | {{heat.12.peak}} |
| 8 dies, 85 °C | **{{heat.8}}** | {{heat.8.low}} to {{heat.8.high}} | {{heat.8.peak}} |
| 16 dies, up to 105 °C | {{heat.16w}} | {{heat.16w.low}} to {{heat.16w.high}} | {{heat.16.peak}} |
| 8 dies, up to 105 °C | {{heat.8w}} | {{heat.8w.low}} to {{heat.8w.high}} | {{heat.8.peak}} |

- The likely range holds 80 % of {{heat.draws}} random draws in which the uncertain values change together. The value in the first column is their middle. If every value stands at its own middle, 16 dies reach {{heat.16.mid}} TB/s: the unfriendly ends weigh more than the friendly ones.
- **A package** with four stacks of 16 dies can be read at 2.4 TB/s for hours. With eight stacks of 8 dies, it is 9.6 TB/s from the same 2 TiB of flash. A stack of 8 dies has 8 channels, because every channel has its own dies.
- **Full speed is only for bursts.** From rest, the hottest flash reaches 85 °C after {{heat.ms}} ms at 3.07 TB/s, and from the temperature of the liquid after {{heat.ms_cold}} ms. A stack of 8 dies at 1.54 TB/s needs {{heat.ms8}} ms.

**Why 85 °C.** The specification wants data to last 24 hours at 85 °C with the power on (table 33). It lets the chips themselves go up to 105 °C (section 9.1), but data fade faster there. By our conversion (1.04 eV, [arXiv 2609.09800](https://arxiv.org/abs/2609.09800)), the hottest place would have to be written again about every {{heat.hours}} hours. That takes little time from the reads. Whether the data really last that long, only a flash maker can say.

## Where the heat comes from and where it goes

- **Flash:** 8 pJ per bit that is read, measured on another flash prototype ([arXiv 2607.10186](https://arxiv.org/abs/2607.10186)). At {{heat.16}} TB/s these are 38 W.
- **Base die:** {{heat.rest_w}} W at rest and {{heat.per_tbs}} W more for each TB/s. This is the sum of our own layouts and synthesis runs, published energies for memories, and the link.
- **The way out** goes up through all flash dies to a cold plate. About 3 W leave sideways: the compute die beside the stack is cooler as long as heat holds the flash back, and the silicon under both dies connects them.
- **The hottest place** is the lowest flash die, above the circuits of the channels, 2 to 3 mm behind the edge that faces the compute die. When it has 85 °C, the uppermost flash die has 45 °C, and the far edge of the lowest one 64 °C. The temperature sensor must therefore sit at the hottest place.

## What changes the value

One change at a time, for 16 dies, all other values at their middle ({{heat.16.mid}} TB/s):

{{table.heat}}

- **Reading with less energy** helps most, then better bonds between the dies. A better cold plate adds little, because most of the resistance lies inside the stack.
- Spreading the channel circuits over the whole base die would bring only 7 %. The floor plan therefore stays as it is.
- With 8 dies, the 8 channels must be spread over all four groups of UCIe modules. If they stand in one half of the edge, such a stack falls from {{heat.8.mid}} to {{heat.8.half}} TB/s.

## Values that went in

{{table.heat_values}}

As a check, the same layers were calculated as an HBM stack of 55 W, cooled as in the [OCP coolant paper](https://www.opencompute.org/documents/30-coolant-a-durable-roadmap-for-the-future-rev1-0-pdf). It gets {{heat.hbm}} °C hotter than the liquid; that paper plans with 65.

## What this means for the design

1. **Models that do not fit into HBM** gain most from stacks of 8 dies. MiniMax M4 gets {{m.low8.user}} instead of {{m.hot.user}} tokens per second and user.
2. **Models that fit** keep most of their experts in HBM. V4.1-Flash then loses about a tenth of its speed.
3. **The base die controls the heat by itself.** It spaces the reads out as soon as the hottest place gets to its threshold ([hbf_base_die.md](../hbf_base_die.md)).
4. **Power at rest counts.** If the base die took half as much while it waits, the stack could be read {{heat.rest_gain}} % faster.
5. **Heat is not the only limit for hours.** Frequent reading also uses up the flash, see section 10 of [npu_hbf_design.md](../npu_hbf_design.md).

Earlier versions of our documents said 0.94 TB/s. That value was converted from a [published curve](https://arxiv.org/abs/2608.11668) that fits cooling water of 20 to 23 °C and a base die that never takes more than 5.6 W. With 35 °C and our base die, the same curve gives 0.58 to 0.64 TB/s.

## Run it again

```bash
python3 model/heat.py            # everything, about 10 minutes
python3 model/heat.py --check    # both methods against each other and against the stored file, a few seconds
```

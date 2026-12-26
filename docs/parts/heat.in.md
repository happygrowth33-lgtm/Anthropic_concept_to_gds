<!-- Template of docs/heat.md: change the text here, then run tools/filldoc.py, which puts in the numbers and the tables from results/heat.json and results/heat_3d.json. -->

# How fast an HBF stack can be read for hours

At full speed, an HBF stack of 16 dies gets too hot after {{heat.ms}} ms. This page says how fast it can be read for hours, how that was calculated, and what would raise it.

**Nothing here is measured.** No heat measurement of an HBF stack has been published, so every value comes from a calculation with published and assumed material data. `model/heat.py` contains two methods and writes `results/heat.json`. For a stack that stands alone, both give the same speed. They share the values, the places and the power, so this checks only how the temperatures are calculated. Only one of them can include the compute die beside the stack; the values on this page come from it.

**A third calculation confirms the method, but not the inputs.** It is a program of its own for the whole package ([model/heat_3d.py](../../model/heat_3d.py)):

- **With the same inputs** it gives {{third.same}} TB/s for 16 dies, ours {{heat.16.mid}} (every value at its middle).
- **With its own inputs** it gives only {{third.16}} TB/s for 16 dies and {{third.8}} for 8, where ours gives {{heat.16.mid}} and {{heat.8.mid}}. For 16 dies, 80 % of its random draws lie between {{third.low}} and {{third.high}}, with the middle at {{third.half}}.
- **Two inputs explain nearly all of the difference.** Heat passes less well from one flash die to the next (16 mm²K/W instead of 9.9), and the liquid is 5 °C warmer. With our two values instead, it gives {{third.ours}} TB/s.

Nobody has published a measurement of how well heat passes between the dies of an HBF stack. One published model has six times our resistance; the table under "What changes the value" shows what that means. Until a flash maker gives the value, a speed below our likely range is possible.

## Result

| Stack | Read speed for hours, TB/s | Likely range | What the link allows |
|---|---|---|---|
| 16 dies, hottest flash at 85 °C | **{{heat.16}}** | {{heat.16.low}} to {{heat.16.high}} | {{heat.16.peak}} |
| 12 dies, 85 °C | {{heat.12}} | {{heat.12.low}} to {{heat.12.high}} | {{heat.12.peak}} |
| 8 dies, 85 °C | **{{heat.8}}** | {{heat.8.low}} to {{heat.8.high}} | {{heat.8.peak}} |
| 16 dies, up to 105 °C | {{heat.16w}} | {{heat.16w.low}} to {{heat.16w.high}} | {{heat.16.peak}} |
| 8 dies, up to 105 °C | {{heat.8w}} | {{heat.8w.low}} to {{heat.8w.high}} | {{heat.8.peak}} |

- The likely range holds 80 % of {{heat.draws}} random draws in which the uncertain values change together. The value in the first column is the middle of the draws. If every value stands at its own middle, 16 dies reach {{heat.16.mid}} TB/s: the unfriendly ends weigh more than the friendly ones.
- **The energy of a read stays at 8 pJ/bit in these draws,** although it matters most. If it is drawn as well, between 2.4 and 20 pJ/bit, the range for 16 dies becomes {{heat.wide.low}} to {{heat.wide.high}} TB/s.
- **A package** with four stacks of 16 dies can be read at 2.4 TB/s for hours. With eight stacks of 8 dies, it is 9.6 TB/s from the same 2 TiB of flash. A stack of 8 dies has 8 channels, because every channel has its own dies.
- **Full speed is only for bursts.** From rest, the hottest flash reaches 85 °C after {{heat.ms}} ms at 3.07 TB/s, and from the temperature of the liquid after {{heat.ms_cold}} ms. A stack of 8 dies at 1.54 TB/s needs {{heat.ms8}} ms.

**Why 85 °C.** The specification wants data to last 24 hours at 85 °C with the power on (table 33). It lets the chips themselves go up to 105 °C (section 9.1), but data fade faster there. By our conversion (1.04 eV, [arXiv 2609.09800](https://arxiv.org/abs/2609.09800)), the hottest flash would then have to be written again about every {{heat.hours}} hours, which takes little time from the reads. It has about 102 °C in that case, because the base die below it gets to 105 °C first. Whether the data really last that long, only a flash maker can say.

## Where the heat comes from and where it goes

- **Flash:** 8 pJ per bit that is read, measured on another flash prototype ([arXiv 2607.10186](https://arxiv.org/abs/2607.10186)). At {{heat.16}} TB/s these are 38 W.
- **Base die:** {{heat.rest_w}} W at rest and {{heat.per_tbs}} W more for each TB/s. This is the sum of our own layouts and synthesis runs, published energies for memories, and the link.
- **The way out** goes up through all flash dies to a cold plate. About 3 W leave sideways: the compute die beside the stack is cooler as long as heat holds the flash back, and the silicon under both dies connects them.
- **The hottest flash** is the lowest die, above the circuits of the channels, 2 to 3 mm behind the edge that faces the compute die. When it has 85 °C, the uppermost flash die has 45 °C, and the far edge of the lowest one 64 °C. The temperature sensor must therefore sit at this place.

## What changes the value

One change at a time, for 16 dies, all other values at their middle ({{heat.16.mid}} TB/s):

{{table.heat}}

- **Reading with less energy** helps most, then better bonds between the dies. A better cold plate adds little, because most of the resistance lies inside the stack.
- Spreading the channel circuits over the whole base die would bring only 7 %, because the longer wires take power, too. The floor plan therefore stays as it is. With the inputs of the third calculation, the heat of the base die matters more: spread evenly, and without longer wires, it would give {{third.even}} instead of {{third.16}} TB/s.
- With 8 dies, the 8 channels must be spread over all four groups of UCIe modules. If they stand in one half of the edge, such a stack falls from {{heat.8.spread}} to {{heat.8.half}} TB/s.

## Values that went in

{{table.heat_values}}

As a check, the same layers were calculated as an HBM stack of 55 W, cooled as in the [OCP coolant paper](https://www.opencompute.org/documents/30-coolant-a-durable-roadmap-for-the-future-rev1-0-pdf). It gets {{heat.hbm}} °C hotter than the liquid; that paper plans with 65.

## What this means for the design

1. **Models that do not fit into HBM** gain most from stacks of 8 dies. MiniMax M4 gets {{m.low8.user}} instead of {{m.hot.user}} tokens per second and user.
2. **Models that fit** keep most of their experts in HBM. V4.1-Flash then loses about a tenth of its speed.
3. **The base die controls the heat by itself.** It spaces the reads out as soon as the hottest place gets to its threshold ([hbf_base_die.md](../hbf_base_die.md)).
4. **Power at rest counts.** If the base die took half as much while it waits, the stack could be read {{heat.rest_gain}} % faster.
5. **Heat is not the only limit for hours.** Frequent reading also uses up the flash, see section 10 of [npu_hbf_design.md](../npu_hbf_design.md).

These speeds count on rewrites of worn blocks that are placed into the pauses between the reads; nothing does that yet. If the rewrites come at any moment, a package with stacks of 16 dies gives {{m.freehot.user}} tokens per second and user with M4, and {{v.freehotpins.user}} with V4.1-Flash and experts in HBM ([step_model.md](../step_model.md#what-it-counts)).

Earlier versions of our documents said 0.94 TB/s. That value was converted from a [published curve](https://arxiv.org/abs/2608.11668) that fits cooling water of 20 to 23 °C and a base die that never takes more than 5.6 W. With 35 °C and our base die, the same curve gives 0.58 to 0.64 TB/s.

## Run it again

```bash
python3 model/heat.py               # everything, about 10 seconds
python3 model/heat.py --check       # everything again, against the stored file, and the two methods against each other
python3 model/heat_3d.py            # the third calculation, one or two minutes
python3 model/heat_3d.py --check    # its cases (not the fine grid, not the random draws) against the stored file and, with the same inputs, against model/heat.py
```

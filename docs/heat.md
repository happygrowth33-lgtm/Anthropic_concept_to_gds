<!-- Made by tools/filldoc.py from docs/parts/heat.in.md. Change the text there. -->

# How fast an HBF stack can be read for hours

At full speed, an HBF stack of 16 dies gets too hot after 29 ms. This page says how fast it can be read for hours, how that was calculated, and what would raise it.

**Nothing here is measured.** No heat measurement of an HBF stack has been published, so every value comes from a calculation with published and assumed material data. `model/heat.py` contains two methods and writes `results/heat.json`. For a stack that stands alone, both give the same speed. They share the values, the places and the power, so this checks only how the temperatures are calculated. Only one of them can include the compute die beside the stack; the values on this page come from it.

**A third calculation confirms the method, but not the inputs.** It is a program of its own for the whole package ([model/heat_3d.py](../model/heat_3d.py)):

- **With the same inputs** it gives 0.71 TB/s for 16 dies, ours 0.71 (every value at its middle).
- **With its own inputs** it gives only 0.35 TB/s for 16 dies and 0.98 for 8, where ours gives 0.71 and 1.37. For 16 dies, 80 % of its random draws lie between 0.07 and 0.50, with the middle at 0.31.
- **Two inputs explain nearly all of the difference.** Heat passes less well from one flash die to the next (16 mm²K/W instead of 9.9), and the liquid is 5 °C warmer. With our two values instead, it gives 0.69 TB/s.

Nobody has published a measurement of how well heat passes between the dies of an HBF stack. One published model has six times our resistance; the table under "What changes the value" shows what that means. Until a flash maker gives the value, a speed below our likely range is possible.

## Result

| Stack | Read speed for hours, TB/s | Likely range | What the link allows |
|---|---|---|---|
| 16 dies, hottest flash at 85 °C | **0.6** | 0.47 to 0.79 | 3.07 |
| 12 dies, 85 °C | 0.8 | 0.66 to 1.04 | 2.30 |
| 8 dies, 85 °C | **1.2** | 0.91 to 1.49 | 1.54 |
| 16 dies, up to 105 °C | 0.9 | 0.71 to 1.13 | 3.07 |
| 8 dies, up to 105 °C | 1.5 | 1.28 to 1.54 | 1.54 |

- The likely range holds 80 % of 400 random draws in which the uncertain values change together. The value in the first column is the middle of the draws. If every value stands at its own middle, 16 dies reach 0.71 TB/s: the unfriendly ends weigh more than the friendly ones.
- **The energy of a read stays at 8 pJ/bit in these draws,** although it matters most. If it is drawn as well, between 2.4 and 20 pJ/bit, the range for 16 dies becomes 0.41 to 0.92 TB/s.
- **A package** with four stacks of 16 dies can be read at 2.4 TB/s for hours. With eight stacks of 8 dies, it is 9.6 TB/s from the same 2 TiB of flash. A stack of 8 dies has 8 channels, because every channel has its own dies.
- **Full speed is only for bursts.** From rest, the hottest flash reaches 85 °C after 29 ms at 3.07 TB/s, and from the temperature of the liquid after 37 ms. A stack of 8 dies at 1.54 TB/s needs 284 ms.

**Why 85 °C.** The specification wants data to last 24 hours at 85 °C with the power on (table 33). It lets the chips themselves go up to 105 °C (section 9.1), but data fade faster there. By our conversion (1.04 eV, [arXiv 2609.09800](https://arxiv.org/abs/2609.09800)), the hottest flash would then have to be written again about every 5 hours, which takes little time from the reads. It has about 102 °C in that case, because the base die below it gets to 105 °C first. Whether the data really last that long, only a flash maker can say.

## Where the heat comes from and where it goes

- **Flash:** 8 pJ per bit that is read, measured on another flash prototype ([arXiv 2607.10186](https://arxiv.org/abs/2607.10186)). At 0.6 TB/s these are 38 W.
- **Base die:** 5.4 W at rest and 8.1 W more for each TB/s. This is the sum of our own layouts and synthesis runs, published energies for memories, and the link.
- **The way out** goes up through all flash dies to a cold plate. About 3 W leave sideways: the compute die beside the stack is cooler as long as heat holds the flash back, and the silicon under both dies connects them.
- **The hottest flash** is the lowest die, above the circuits of the channels, 2 to 3 mm behind the edge that faces the compute die. When it has 85 °C, the uppermost flash die has 45 °C, and the far edge of the lowest one 64 °C. The temperature sensor must therefore sit at this place.

## What changes the value

One change at a time, for 16 dies, all other values at their middle (0.71 TB/s):

| Change | TB/s |
|---|---|
| 2.4 pJ per bit read instead of 8 | 1.27 |
| 20 pJ per bit read, as some papers assume | 0.37 |
| Dies bonded copper to copper instead of with micro-bumps | 1.01 |
| Word lines and wiring that conduct heat twice as well | 0.88 |
| 218 word lines instead of 128 | 0.54 |
| Resistance of a flash die as in [another published model](https://arxiv.org/abs/2609.09800), six times ours | 0.12 |
| Base die takes half as much power at rest | 0.83 |
| Memories of the base die as in our own layouts, not as published | 0.81 |
| Channel circuits spread over the whole base die | 0.76 |
| No silicon under the gap between stack and compute die | 0.59 |
| Best published cold plate | 0.80 |
| Weak cold plate | 0.49 |
| Liquid of 30 °C at the stack instead of 35 | 0.81 |
| Liquid of 45 °C | 0.52 |
| Hottest flash at 95 °C instead of 85 | 0.91 |
| Base die at 105 °C, hottest flash at about 102 °C | 1.05 |
| All values at their friendly end | 1.71 |
| All values at their unfriendly end | 0.08 |

- **Reading with less energy** helps most, then better bonds between the dies. A better cold plate adds little, because most of the resistance lies inside the stack.
- Spreading the channel circuits over the whole base die would bring only 7 %, because the longer wires take power, too. The floor plan therefore stays as it is. With the inputs of the third calculation, the heat of the base die matters more: spread evenly, and without longer wires, it would give 0.53 instead of 0.35 TB/s.
- With 8 dies, the 8 channels must be spread over all four groups of UCIe modules. If they stand in one half of the edge, such a stack falls from 1.34 to 0.99 TB/s.

## Values that went in

| Value | Used | From friendly to unfriendly | Unit | Kind | Source (numbers are arXiv papers) |
|---|---|---|---|---|---|
| Liquid at the stack | 35 | 30 to 40 | °C | assumed | liquid at the place of the stack. The OCP paper '30 °C Coolant - A Durable Roadmap for the Future' (rev 1.0) wants 30 °C at the inlet of the servers and lets the liquid warm by about 10 K; 5 K of it are taken here |
| Cold plate to liquid | 25 | 10 to 85 | mm²K/W | modelled | from the copper into the liquid: 40,000 W/m²K, better plate 100,000 (both [2611.35524](https://arxiv.org/abs/2611.35524), section IV). Figures 5 and 16 of the OCP coolant paper give about 70,000 for an HBM4 stack (8 % of some 65 K at 55 W). Unfriendly: 11,700, which the curve of [2608.11668](https://arxiv.org/abs/2608.11668) implies (see part curve); [2608.22787](https://arxiv.org/abs/2608.22787) gives about 11,000 (eqs. 7 and 10) |
| Top die to cold plate | 5.9 | 5 to 11.8 | mm²K/W | modelled | phase change material: 50 µm at 8.5 W/mK ([2408.15024](https://arxiv.org/abs/2408.15024), section I); 5.0: 20 µm at 4 W/mK ([2608.23977](https://arxiv.org/abs/2608.23977), table IX), 100 µm at 20 W/mK ([2607.09742](https://arxiv.org/abs/2607.09742), table III); unfriendly: twice as thick, assumed |
| Silicon | 120 | 130 to 100 | W/mK | measured | OCP coolant paper, section 6.1; 130 in [2512.05823](https://arxiv.org/abs/2512.05823) (table II) and [2612.32492](https://arxiv.org/abs/2612.32492) (table I); 100 in [2607.09742](https://arxiv.org/abs/2607.09742) (table III) |
| Thickness of a flash die | 0.03 | fixed | mm | assumed | 30 µm as in [2503.04049](https://arxiv.org/abs/2503.04049); with 12.2 µm between the dies the stack has the 0.775 mm of the specification |
| Bond between two dies | 4.9 | 3.6 to 6.3 | mm²K/W | modelled | micro-bumps with underfill between two dies: 13 µm at 3.6 W/mK ([2609.24343](https://arxiv.org/abs/2609.24343)) = 3.6; 10 µm at 1.6 W/mK ([2608.23977](https://arxiv.org/abs/2608.23977), table IX) = 6.3; mean as base |
| Word lines and wiring of a flash die | 5 | 2.6 to 8.2 | mm²K/W | assumed | word lines and wiring of one flash die, own estimate, no source gives it: 128 layers of 55 nm (assumed), half of it oxide at 1.36 W/mK (measured, [2601.03106](https://arxiv.org/abs/2601.03106)) = 2.6; 256 borders at 150 MW/m²K (measured, same paper) = 1.7; 2.5 µm of wiring at 0.65 W/mK (measured, [2508.07740](https://arxiv.org/abs/2508.07740)) = 3.9 |
| Thickness of the base die | 0.1 | 0.1 to 0.06 | mm | assumed | logic die of [2612.32492](https://arxiv.org/abs/2612.32492) (table I) |
| Base of the cold plate | 2 | 4 to 0.5 | mm | assumed | base of the cold plate: 0.3 mm in [2408.15024](https://arxiv.org/abs/2408.15024), 4 mm in [2608.22787](https://arxiv.org/abs/2608.22787) |
| Energy of a read | 8 | 2.4 to 20 | pJ per bit read | measured | [2607.10186](https://arxiv.org/abs/2607.10186), which cites a measured flash prototype with hybrid bonds (another chip). Others: 3 ([2512.03608](https://arxiv.org/abs/2512.03608)), 6.8 ([2609.39131](https://arxiv.org/abs/2609.39131), which also tries 10.2 and 13.6), 10.5 ([2609.09800](https://arxiv.org/abs/2609.09800)), 20 ([2612.02987](https://arxiv.org/abs/2612.02987) and [2608.25062](https://arxiv.org/abs/2608.25062), assumed), 30 ([2608.11668](https://arxiv.org/abs/2608.11668), last point of a sweep; [2603.01175](https://arxiv.org/abs/2603.01175) names about 30 for today's flash). 2.4 is a what-if value. Drawn at random only in the last case of the draws; the rows for single changes show it |
| Silicon under both dies | 0.11 | fixed | mm of silicon | modelled | 110 µm at 100 W/mK, bumps of 10 µm at 1.6 W/mK ([2608.23977](https://arxiv.org/abs/2608.23977), table IX); in the draws 0.045 to 0.165 mm |
| Gap between the dies | 0.5 | 0.1 to 1.07 | mm between base die and compute die | assumed | the specification lets the UCIe link reach 2 mm; in figure 37 the PHY stands 0.83 mm inside the edge of the base die |

As a check, the same layers were calculated as an HBM stack of 55 W, cooled as in the [OCP coolant paper](https://www.opencompute.org/documents/30-coolant-a-durable-roadmap-for-the-future-rev1-0-pdf). It gets 63 to 78 °C hotter than the liquid; that paper plans with 65.

## What this means for the design

1. **Models that do not fit into HBM** gain most from stacks of 8 dies. MiniMax M4 gets 24.8 instead of 6.5 tokens per second and user.
2. **Models that fit** keep most of their experts in HBM. V4.1-Flash then loses about a tenth of its speed.
3. **The base die controls the heat by itself.** It spaces the reads out as soon as the hottest place gets to its threshold ([hbf_base_die.md](hbf_base_die.md)).
4. **Power at rest counts.** If the base die took half as much while it waits, the stack could be read 16 % faster.
5. **Heat is not the only limit for hours.** Frequent reading also uses up the flash, see section 10 of [npu_hbf_design.md](npu_hbf_design.md).

These speeds count on rewrites of worn blocks that are placed into the pauses between the reads; nothing does that yet. If the rewrites come at any moment, a package with stacks of 16 dies gives 3.2 tokens per second and user with M4, and 47.5 with V4.1-Flash and experts in HBM ([step_model.md](step_model.md#what-it-counts)).

Earlier versions of our documents said 0.94 TB/s. That value was converted from a [published curve](https://arxiv.org/abs/2608.11668) that fits cooling water of 20 to 23 °C and a base die that never takes more than 5.6 W. With 35 °C and our base die, the same curve gives 0.58 to 0.64 TB/s.

## Run it again

```bash
python3 model/heat.py               # everything, about 10 seconds
python3 model/heat.py --check       # everything again, against the stored file, and the two methods against each other
python3 model/heat_3d.py            # the third calculation, one or two minutes
python3 model/heat_3d.py --check    # its cases (not the fine grid, not the random draws) against the stored file and, with the same inputs, against model/heat.py
```

<!-- model/bus_widths.py writes the parts between the marks; change the rest here. -->

# How wide every bus has to be

The way of the data runs from the flash cells over the base die and the link to the expert tiles, from there to HBM and back, and from HBM over the network
to the attention and vector tiles, to the other die and to the host. This page lists every bus on that way: its width, what it can carry, what MiniMax M4 and
DeepSeek-V4.1-Flash ask for, and what half or twice the width would do to the speed.

## Answer

<!-- answer -->
<!-- end of answer -->

<img src="img/bus_widths.svg" alt="Use of every bus in the busiest millisecond of a step, as bars for MiniMax M4 and DeepSeek V4.1-Flash" width="900">

## The buses

One row for each bus, in the order of the way. "Carries" is what is left for data in one direction. "Today" means that the circuit of today carries less than the plan.

<!-- buses -->
<!-- end of buses -->

- **1 GHz and 256 bytes** are the measure of the flash side: a channel moves one word of 2,048 bits per cycle at most. The link counts with 75 % of that, the share that the
  HBF standard calls "maximum user bandwidth" for 64 lanes at 32 GT/s. The other widths up to the expert tiles have a quarter in reserve.
- **HBM** gives less when it reads (200 GB/s, limited by its bank groups) than the 256 GB/s that its port could pass on. So its row shows the share of its time that is taken.
- **The network** has no single bus. Its two rows show the line that is used most. For the memory plane that is a line between the attention tiles or one of row 6, for the
  second plane a line on which activations, sums and the messages of a quarter of the tiles meet.

## What the models ask for

Three numbers stand for requests of 8,000 \| 114,400 \| 294,000 tokens, 128 at a time. "Busiest ms" is the highest mean over any millisecond of a step. All needs are calculated:
the step model (`docs/step_model.md`) puts the work of a layer into its order, and `model/bus_widths.py` plays this order again and writes down what moves when.

<!-- needs -->
<!-- end of needs -->

## Half and twice the width

The first row shows tokens per second of the whole package, the others the change in per cent. The mean is taken over all model files of the step model.
"Tracks" is the share of the wires that fit through the narrowest place of a bus; the plan allows 60 %. Areas are cells at 60 % filling and memories, for one compute die.
J per step holds memories, links, wires, routers and the power that flows without work, but not the arithmetic; 114,400 tokens.

<!-- sweep -->
<!-- end of sweep -->

Several changes at once:

<!-- pairs -->
<!-- end of pairs -->

- Widths that are fixed by a standard were not changed: 64 lanes of a UCIe module, read ports of 512 bits, 256 data pins of an HBM port. Two read ports instead of four are
  allowed by the standard, but every port passes 64 GB/s.
- Four lanes for writes to the flash, the store of the down results, the copies and the registers do not appear in the step model. Half their width would double their use: writes
  to flash and down results stay below 20 % even then.

## For hours

At 85 °C a stack of 16 flash dies can be read with 0.60 TB/s, a fifth of its peak (`docs/heat.md`). The flash then holds everything up. Left: every expert comes from flash. Right: as many
experts as are best stay in spare HBM.

<!-- hours -->
<!-- end of hours -->

## Rates measured for this page

<!-- rates -->
<!-- end of rates -->

## Memory plane in a cycle model

Half a die of the plan: 8 x 4 attention tiles, 16 ports with 200 GB/s each, every tile reads blocks of 4 KiB as fast as it can. "Own blocks": every tile reads others. The words of a
fixed weight go to four or eight tiles at once.

<!-- network -->
<!-- end of network -->

A plane of 512 bits has not enough lines out of the ports. At 1,024 bits attention of M4 and weights for eight tiles still run at full speed; blocks of their own at 64 bytes per cycle and
weights for four tiles do not. The sweep uses the runs with 32 blocks ahead, as planned; the attention tile of today asks for eight.

## Where these numbers stop being valid

- **Step model** (`model/step`): it counts rates, not single words. Waiting that comes from short bursts is in it only as a fixed latency. The share of HBM's time that attention gets while the ring
  fills was measured with 192 GB/s of ring writes, not with 219.
- **Network** (`studies/soc_noc/noc.py`): one plane, half a die, no vector tiles, no results on their way back, ports filled evenly. A plane of 4,096 bits is the one of 2,048 bits with a clock
  twice as fast.
- **Lines of the network** (`plane_lines`, `second_line`): flows are spread evenly over ports and tiles. A step table that puts two busy tiles into one row fills a line faster.
- **Wires and areas** (`studies/soc_arch/wires.py`, `geo5.py`): formulas, calibrated on two routers and on RAM densities, with the places of the drawn floor plan. No layout with these widths exists.
- **Ring link, near link, network, bridge** have no measured rate of their own yet, unless the table above has one.

## How to repeat

```
python model/bus_widths.py            # everything except the cycle model of the network, a few minutes
python model/bus_widths.py --mesh     # with it
python model/bus_widths.py --check    # reads the widths from the RTL and the plan again, repeats the table and four rows of the sweep, under a minute
```

`--check` fails if a width in the RTL or in `docs/design/soc.md` no longer agrees with the table, if the step model gives other numbers, or if this page shows others than
`results/bus_widths.json`.

# One flash channel is late: the bound `cfg_ahead`

One weak page that is read again stops its channel for some microseconds. Without a bound the 15 other channels of the stack run on, and the layer loses ten times that time or more. With the bound they wait
for the late one, and the layer loses the time once.

Marks: **C** calculated, the formula stands beside it; **M** measured with the circuits (Verilator); **S** simulated with the package simulator (`docs/notes/notes_package_sim.md`), which is a model.

| File | What changed |
|---|---|
| `rtl/weight_stage_ctl.sv` | the rule: `weight_stage_far` counts the lead, `S_PICK` asks it before a group goes into the ring |
| `rtl/engine/eng_xnet.sv` | the news "all channels have this part" turns round in the first station and goes down the chain (`gn_i`, `gn_o`, `first`) |
| `rtl/npu/npu_mid_core.sv`, `rtl/npu/npu_strip.sv`, `rtl/npu/npu_channel.sv`, `rtl/engine/eng_channel.sv` | pass the news and two bits of configuration on |
| `rtl/engine/expert_engine.sv` | input `cfg_ahead[1:0]`; point 4 of "why it does not lock up" |
| `formal/props/late_chain.sv`, `formal/late_model.py` | proofs, section 4 |

`npu_disp` with `eng_dispatch` and `eng_maker`, whose layout is accepted, is as it was.

## 1. The problem
A space for the inputs of a lot becomes free when **all** channels have its results. The live maker therefore gives out tokens at the pace of the slowest channel. The others meet parts without tokens and store them
in the ring at once. From then on tile B has to do what tile A was meant for, at half the rate; its lots hold their spaces longer, the next tokens come later still, and tile A stands still until the layer is over.

## 2. The rule
While the experts of a layer run, a channel puts a part of this layer into the ring only if it is fewer than `cfg_ahead` parts ahead of the slowest channel of its stack. Else its stream stands until the tokens
of the part come or the slowest channel has moved on. A part that has its tokens is never held. `cfg_ahead` = 0 switches the rule off.

- **"Parts ahead"** are parts that have come to this channel and not yet to all of them.
- **"While the experts run"**: the part at the head belongs to the layer whose tokens came last. Between two layers, while attention runs, all parts go into the ring as fast as they come.
- **`cfg_ahead` must not be more than `cfg_lead`.** The live maker takes only parts that lie at least `cfg_lead` behind the slowest channel. With `cfg_ahead` <= `cfg_lead` no channel can have stored such a part already.
  With 3 and `cfg_lead` 2 the rule has no effect any more (S, V4.1-Flash, 8 us late: 77 us more than the delay, mean of 16 places; without a bound 102, with 1 it is 2).

**Why not in the pause, too.** That rule is simpler (no layer number to compare) and better in small cases: no loss at all, wherever the delay falls. In whole steps it costs a tenth of the speed when nobody is late.
Attention takes the port of HBM differently in every channel, so in the pause the channels are many parts apart although no page is weak, and a bound makes all of them as slow as the slowest one at every moment:

| V4.1-Flash, 294K tokens, whole step (S), tokens/s per user | no weak page | 1 page in 100,000 weak |
|---|---|---|
| no bound | 87.6 | 63.0 |
| **`cfg_ahead` = 1, only while the experts run (built)** | **88.6** | **88.1** |
| 1, in the pause, too | 78.8 | 78.2 |
| 1, and in the pause 4 / 8 parts | 79.4 / 80.3 | not run |

## 3. The circuit
    every channel: last word of a part --> ev_part --> eng_join, station by station --> first station: all have it --> EV_PART to the dispatcher (as before)
                                                                                                   |
    every channel: lead = own parts - news  <-- gn, one register per strip, down the chain <-------+

- The join of `EV_PART` over the 16 stations existed; the dispatcher counts it as `n_gone`. New is the way back: one wire from strip to strip with one register each, beside the lanes of the activation words.
  An answer about the last channel is at most 2 x `NCH` + 3 = 35 cycles old with 16 channels (proven for 2 and 3 channels, section 4).
- In every channel: a counter of `PART_LG` + 1 = 8 bits, the layer number of the last tokens (2 bits), a register `far`. `far` is right three cycles after the last word of a part, when the first group of the next one asks;
  the check of the room in the ring takes as long. So nothing is slower, and no new path goes through the choice in `S_PICK`: `far` is a register.
- The part is asked group by group. When the tokens come in the middle of a hold, the rest of the part goes straight into tile A.
@@SYNTH@@

## 4. Why nothing locks up
1. The slowest channel has a lead of 0, so it is never held.
2. What a held channel does not do is take new words from flash. Everything behind that point goes on: ring, tiles, sums, commands. To all others it looks like a channel whose flash is late, and that the engine had to stand before.
3. What the slowest channel waits for never needs the stream of a held one. It waits for flash, for a tile, or for room in its ring. Room comes from the background lots; these belong to parts that all channels have passed,
   so their weights lie in the ring of every channel, also of the held ones, and they have spaces of their own.
4. So the slowest channel moves on, the lead of the others shrinks, and they move on.

Special cases:
- **Experts in HBM** do not come with the stream. They have no `ev_part`, are never held, and their lots count as background lots (point 3).
- **Parts that nobody wants** get tokens of the kind "leave it out". Until these come the part is held like any other; the slowest channel stores it.
- **End of a layer**: the next parts have another layer number and are not held. The number has two bits; a part four layers ahead looks like the layer in work. That can only happen with layers of less than 32 experts from
  flash (128 parts are known at most); the part then waits in the pause for the slowest channel, which costs time and locks nothing up (points 1 to 4 do not use the layer number).
- **After a reset** all counters are 0, and the layer number begins with 3 while the first layer is 0, so nothing is held before the first tokens. The chain and the channels have the same reset.
- **Copies of the DMA** stand between the parts of the stream. A copy behind a held part waits as behind a late flash word. In the pause nothing is held, so copies that attention waits for come as before.
- **A channel that stops for good** stops the layer, as before: today the other channels run until their rings are full or their spaces are taken, now they stop after `cfg_ahead` parts.

Shown by:
- `formal/props/late_chain.sv` (M: `python formal/run.py late`): the real `eng_xnet` and `weight_stage_far` of 2 and 3 channels, streams that begin and end parts whenever they like, bounds 1, 2 and 3. For all times: the count is
  right and never overflows; the last channel is never held once the news are round; whoever is far enough ahead is held, nobody else; as long as every channel that may go on does so, the last one moves on. @@FORMAL@@
- `formal/late_model.py`: every order of events in a small engine with the rules of `eng_maker`, `eng_lots` and `weight_stage_ctl`: 2 and 3 channels, up to six experts in up to three layers, all splits of the spaces, rings of two
  experts (the smallest that the engine allows). @@MODEL@@

## 5. Registers for the two models
`cfg_ahead` = 1 for both. In the controller's record `eng_const` ([soc.md](soc.md), section 8) it is the field `ahead`, bits 26 and 27 of word 13; the table maker takes it, the spaces and the lead from `[engine]` in the model file.

| | V4.1-Flash | M4 | M4 as in `tb/engine` today |
|---|---|---|---|
| spaces of the live maker: gate+up, down | 2, 3 | **3, 4** | 1, 3 |
| spaces of the background maker | 2, 3 | **1, 2** | 1, 1 |
| `cfg_lead` | 2 | **2** | 1 |
| **`cfg_ahead`** | **1** | **1** | 1 |
| `cfg_smask` live / background | 0011 / 1100 | 0111 / 1000 | 0001 / 0010 |
| `cfg_qmask` live / background | 00000111 / 00111000 | 00001111 / 00110000 | 00000111 / 00001000 |
| lines of a gate+up space / a down space | 80 / 36 | 112 / 80 | 112 / 80 |
| lines of the activation RAM, of 1,024 | 536 | 928 | 544 |

- The spaces of M4 come from the independent check of the package simulator: with (2, 3), (2, 2) a layer keeps 2,000 us only at some lengths of the context, with (3, 4), (1, 2) at all that were tried.
- M4 with today's registers also gains from the bound (table below), but it stays 5 % slower than with the new ones, and in a small case some delays still cost up to 90 us more (S). The bound does not replace the registers.
- `cfg_ring` stays as it is. The ring must hold two experts at least (`a_ring` in `expert_engine.sv`).

## 6. Numbers
@@CIRCUIT@@

Whole steps with weak pages (S, 294K tokens, 128 requests, tokens/s per user; a weak page is read 2 to 4 times). `python model/sim/late.py steps v41f weak=0,10,100,1000 bound=1`, the same with `m4`, without the
bound `bound=0`, M4 as today `m4 spaces=1,3,1,1 live_lead=1`:

| Weak pages | V4.1-Flash, off | **`cfg_ahead` = 1** | M4 new registers, off | **1** | M4 as today, off | 1 |
|---|---|---|---|---|---|---|
| none | 87.6 | **88.6** | 29.1 | **29.1** | 26.7 | 27.5 |
| 1 in 100,000 | 63.0 | **88.1** | 20.3 | **29.0** | not run | 27.7 |
| 1 in 10,000 | 58.8 | **85.8** | not run | **27.2** | not run | not run |
| 1 in 1,000 | not run | **78.7** | not run | **22.8** | not run | not run |

With `cfg_ahead` = 2 the first two rows are the same within 0.1 tokens/s for both models. 1 is chosen because it leaves more room against `cfg_lead`.

One delay at 16 places of a layer (S, 4 channels, V4.1-Flash with 16 experts, M4 with 8; `python model/sim/late.py places v41f hold=4,8,14,20,40 bound=1`): time lost beyond the delay, mean and worst, us.

| Delay | V4.1-Flash, off | **`cfg_ahead` = 1** | of these, while the experts run | M4 new registers, off | **1** |
|---|---|---|---|---|---|
| 4 us | 39 / 42 | 15 / 40 | 0 | 0 / 0 | **0 / 0** |
| 8 us | 102 / 129 | 2 / 36 | 0 | 0 / 0 | **0 / 0** |
| 14 us | 67 / 81 | 29 / 77 | 0 | 0 / 0 | **0 / 0** |
| 20 us | 84 / 138 | 16 / 54 | 0 | 0 / 7 | **0 / 0** |
| 40 us | 86 / 139 | 3 / 50 | 0 | 37 / 58 | **0 / 0** |

What is left for V4.1-Flash comes from delays in the pause before the experts (section 8).

## 7. Looked at and not taken
| Idea | Why not |
|---|---|
| the dispatcher holds the announcements of parts back | changes `npu_disp`; the parts already announced (up to 128) would still run ahead |
| a new command "go on" from the dispatcher | the same; the news on the chain needs no command |
| a counter in every channel that waits some time for tokens | tried by the package simulation: a layer of V4.1-Flash still loses 135 us; the channel does not know whether the tokens are late or will never come in time |
| the bound also for parts that have their tokens | the same speed in whole steps (S, 88.1), but a part that could run would stand still |
| a wait of 0.5 to 3 us of the slowest channel before it stores a part, besides the bound | does not help up to 1 us, costs 1 to 4 us per layer from 2 us on (S) |

## 8. Open points
- **A delay in the pause** that the late channel cannot make up before the choices come still costs up to 80 us beyond itself, as today (S, 16 experts, 14 us late: 77 us; without the bound 81). The live maker counts from the last channel
  and takes a part that the others are storing already. It needs a ring that is not full at the end of the pause, so in whole steps it hardly shows (table in section 2). A repair needs a sign to the channels at the moment when the
  choices are there, that is a new command from `npu_disp`.
- Pins for the layouts: `flow/npu_mid_core_pins.tcl` needs `gn_$in` in the line of `dn_*`, and its `cfg_*` are two bits wider. `weight_stage_ctl` (`cfg_ahead`, `ev_all`) and the strip take the new pins by their rules. No layout has been tried.
- The model files of the table maker still have `ahead = 0`, and for M4 the spaces (2, 3), (2, 2).
@@OPEN@@

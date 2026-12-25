> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# Block `engine`: the expert engine of one HBF stack (folder rtl/engine, tb/engine)

So far every piece of the expert path exists on its own: `rtl/m4_slice.sv` (one HBF channel: four flash read lanes, HBM staging, two FP4 tiles),
`rtl/vec/swiglu_q4.sv` (activation function and quantiser), `rtl/vec/router_top4.sv` (which token goes to which expert). In the tests the bench plays
the rest: it makes up activations and says when tokens are there. This block replaces the bench: from the routing decisions and the activations of a
layer to the finished outputs of the routed experts, for the 16 channels of one stack, bit-exact.

    y_t = sum over the experts e of token t on this stack:  gate(t,e) * D_e . Q4( SiLU(G_e . x_t) * (U_e . x_t) )

Work in the clone `$S/engine_repo` (yours alone; same rules as in `docs/design/common.md`, with this clone in place of
`this repository`). Own folders `rtl/engine`, `tb/engine`, `results/engine_*.json`. `rtl/vec` and `tb/vec` there are a copy of work that
another agent is finishing in `this repository`; read-only for you, copy them again when they changed. The files directly under `rtl/` and
`tb/` are the owner's: if you need a change there, make it in your clone and list it in the report with the reason.

## What the channel does today (read `weight_stage.sv`, `m4_slice.sv`, `mac_tile_fp4.sv`, `tb/tb_m4.sv`, `tb/m4.py`, `tb/test_m4.py` first)
- An expert is spread over all 16 channels of a stack: each channel holds 1/16 of the outputs of gate, up and down, and needs ALL inputs of them.
  The parts of all experts of a layer are read in a fixed order GU0, GU1, D0, GU2, D1, ... and are announced long before routing is known (`pt_*`).
- Tokens of a part come as `tk_*`: slot, number of tokens (0 to ROWS = 32), address of the activations, `tk_last`. More than 32 tokens: several lots; `nx_valid/nx_slot`
  says that a slot can take its next lot; results carry {lot modulo 4, slot}. 0 tokens: the part passes by unused.
- Which tile works on a group is decided when its weights arrive: tile A for weights that come straight from flash, tile B for those that waited in HBM. Both tiles hold
  the activations of every part today (one write port `x_*`, 72 bits, one word per cycle, 2**XA_W words per row).
- `y_*` has no ready: results leave the tile when they are done, one row per cycle, up to 32 rows in a burst per group.

## Numbers (N = 128 requests, four stacks; per stack)
| | MiniMax M4 | DeepSeek-V4.1-Flash |
|---|---|---|
| experts per layer and stack | 96 | 96 |
| time per expert at 3.072 TB/s, cycles at 1 GHz | 20,160 | 6,144 |
| tokens per layer, choices per token | 1,024, 4 | 768, 6 |
| tokens per expert, average (skew: some have none, some more than 32) | 10.7 | 12 |
| words of 72 bits per token: input of gate/up, input of down | 448, 320 | 320, 144 |
| groups per channel: gate/up, down; cycles per group at link rate | 20, 14; 672 | 9, 10; 453 |
So the activation network carries on average 0.24 + 0.17 (M4) and 0.63 + 0.28 (V4.1-Flash) words per cycle for one stream, twice that while tile B catches up with staged experts, and
three times that for experts with 32 tokens. One 72-bit port per channel is too slow for V4.1-Flash. That is the first thing to solve: width of the broadcast, split of the RAMs
(input of gate/up and of down in separate RAMs, banks of 4 words with one wide write and one narrow read, or whatever is cheapest), and whether both tiles really need every part.
RAM is not free: 16 channels x 2 tiles x 32 rows x 2,048 x 72 bits are 151 Mbit per stack already.

## Parts (suggestion)
1. `eng_lists`  from the choices (token, slot, expert, gate) of a layer to one list per expert of this stack, one choice per cycle in, lists readable while the next layer is written.
2. `eng_dispatch`  announces the parts of this and the next layers to all channels; when the routing of a layer is complete, walks the experts, forms lots of at most ROWS tokens, finds room in the
   activation RAMs, copies the activations, sends `tk_*` to all channels at once. Down lots follow their gate/up lots as soon as all 16 channels have delivered. The live stream (the part that
   arrives next from flash) comes before the staged ones: a part that is not ready in time takes the detour through HBM. Experts with no token get an empty lot. Unwanted waiting must not
   stop the flash stream: show the share of time in which it stops.
   Deadlock: a part with several lots needs ring space, ring space is freed in stream order, a gate/up lot needs room for the activations of its down lot. Keep one gate/up lot and one down lot free for the oldest
   unfinished expert and argue (or prove with an assertion and a hard random test) that this suffices; the ring must hold two experts.
3. `eng_xnet`  broadcast of activation words to the RAMs of all channels, registered like a real network (a tree or ring over about 16 mm; no wire longer than 1 mm per cycle: say how many stages).
4. `eng_gather`  16 channels x `swiglu_q4` results (a word of 72 bits per token and group: block number = group x 16 + channel) back to all channels. State the peak and the average load and the queues it needs.
5. `eng_out`  down results x gate, summed per token. Choose where the sums live (a RAM per channel or HBM: 7,168 numbers x 1,024 tokens per layer; traffic is small, 30 to 80 GB/s per package) and the format (for
   example each 58-bit sum rounded to FP32, times the BF16 gate, added in FP32, in stream order), define every rounding, bit-exact in the Python reference.
6. `expert_engine`  the top: NCH channels (parameter, 16 in the product), `m4_slice` inside, ports towards flash (NCH x 4 AXI read ports), HBM (NCH x the 256-byte word port of `weight_stage`), activation writes, choices, sums.

## Proof
- Bench with NCH = 2 (and one run with 4), each channel with `tb/hbf_ch_model.sv` and `tb/hbm_model.sv`, small experts (`small`, `small32` in `tb/m4.py`; give each expert its OWN weights, the present bench has only two
  different ones), 8 to 16 experts, 3 or more layers, 12 to 96 tokens with ROWS = 4 or 8, top-4 and top-6, routing with strong skew (an expert wanted by all tokens, experts wanted by none), gates in BF16.
  The bench only does what the attention part of the NPU would do: a time after the last output of layer L it delivers activations and choices of layer L+1, computed in Python FROM the outputs of layer L. Every sum of every token is compared bit by bit.
- Speed: a run with timing as in the product (cycles per expert, attention gap 0.235 of a layer, HBM 205 GB/s per channel, ring half a layer): flash bandwidth per channel, share of weights through HBM, time in which each
  network is busy, longest queues, time from the last weight to the last output. Both models (their real shapes if a channel builds in reasonable time, otherwise a scaled version with the same ratios: say which).
  -> `results/engine_speed.json`. Target: 192 GB/s per channel sustained with even routing; report what skew costs (use for example a Zipf distribution with exponents 0.5 and 1.0 and with the measured rule that only 25 to 59 % of the tokens
  of a batch behave like independent draws, `(file of the working session) line 9).
- At least 10 planted bugs, all caught.
- Synthesis (asap7, 1,000 ps) of the modules without RAM; RAM bits listed; a table: area and RAM of the engine without the FP4 rows, for one stack.
Write `docs/notes/notes_engine.md` as described in `common.md`.

## Added 22:42 UTC by the owner: experts that stay in HBM
`weight_stage`, `m4_slice`, `tb_m4`, `tb/m4.py`, `tb/run.py`, `tb/test_m4.py` and `tb/mutate.py` have a new version in `$S/dev9/{rtl,tb}` (17 of 17 functional tests pass; planted bugs and speed runs are under way). Take it before you build on the slice.
HBM has space left, so some experts of every layer can stay there for good and never cross the link. They get a port of their own, with no slot, no ring space and no order relative to the stream:

    rj_valid / rj_ready    one part with one lot of tokens, held until taken: rj_tag (your name for it), rj_kind (0 gate+up, 1 down), rj_layer (modulo 4),
                           rj_addr (256-byte words, HM_W bits, from 2**HA_W on: `cfg_ring` limits only how full the ring gets, all
                           2**HA_W words belong to it), rj_tok, rj_x

Tile B reads such a job whenever no group in the ring can be used. Give a job only when its tokens are there; several lots are several jobs. Results carry `y_tag = {1, rj_tag}`; results of streamed parts carry `{0, lot, slot}`, so `y_tag` is
one bit wider than before. The first results come back before the job is taken (`rj_ready` is given with its last group), so note what a tag stands for when you offer the job.
For the engine: a list of resident experts per layer (configuration: the last `cfg_res` experts of a layer, as in `tb_m4.sv`, is enough), the dispatcher sends their lots as jobs, gate+up first, the down part as soon as the 16 channels have delivered.
Residents compete with staged parts for tile B, not for the live stream. Expected use: MiniMax M4 8 of 96 experts per stack, DeepSeek-V4.1-Flash about 35 of 96. If this does not fit into the first version without risk, tie `rj_valid` to 0, say so in
the notes and leave the hook in the dispatcher.

06:57 (coordinator): see $S/engine_repo/COORDINATOR.md - your builds have more share, weight_stage.sv is repaired in your copy, exit codes of the runners.

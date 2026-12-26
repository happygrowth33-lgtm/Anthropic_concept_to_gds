# Step tables, reference and checker of the compute die

A step of the machine is a table: a list of records that the controller sends to the nodes. The table has no loops and no conditions, everything is written out; from step to step only the four patches of an entry change. This page says how
the tables are made from a model file, what every program of a vector tile computes, which faults the checker finds, and what came out for MiniMax M4 and DeepSeek V4.1-Flash. The rules themselves stand in [soc.md](soc.md), sections 6 to 9 and 14.

| File | What it does |
|---|---|
| `tools/soc/dies.toml` | the sizes of the chip and of the small die as data |
| `tools/soc/models/demo_a.toml`, `demo_b.toml` | two small models, same form as `studies/soc_arch/models` |
| `tools/soc/rules.py` | ports, tokens and lines, shares of the tiles, packing of records and entries, arguments of the vector programs. Fields come from `studies/soc_arch/records.py` |
| `tools/soc/mktable.py` | model file + die -> memory plan, records, counters, set-up packets, constants, image as the firmware reads it |
| `tools/soc/soc_ref.py` | plays a table on real data: every byte that every record writes, in any order that the counters allow; the traffic of every node |
| `tools/soc/check_table.py` | plays a table without data and refuses it for the faults of section 14 |
| `tools/soc/mkchip.py`, `check_chip.py`, `table_time.py` | tables at product size (no data), their check, their time record by record |

```
python tools/soc/mktable.py demo_a --waves 2 [--reuse] [--out a.bin]        # table and image
python tools/soc/check_table.py demo_b --waves 2                            # accepted or a list of faults
python tools/soc/soc_ref.py demo_a --steps 2 --orders 2 [--traffic]         # the table order and two random orders must leave the same memory
python tools/soc/mkchip.py deepseek-v4.1-flash --waves 2                    # records per layer, memory, shapes
python tools/soc/check_chip.py minimax-m4 --layers 5
python tools/soc/table_time.py minimax-m4 --waves 2 --layer 5 --short
```

## 1. From the model to the table

**Plan.** Everything in memory is a region: name, layer, wave, first unit (64 bytes), step from line to line, number of lines, format. Line v of a token is its number T without the half: v = {T[10:3], T[1:0]}, with the die in it. The same places are used in
every half. Fixed regions (weights, gains, biases, embeddings, parameter blocks, the table itself, lists) lie behind ring, residents and store; then come the working regions, those of all waves first, then one arena per wave. With `reuse` a
region may take the place of another one of its wave as soon as the counters say that all its readers are done.

**Stages and counters.** The work of a wave is a list of stages. Records of one stage may run at the same time; the next stage waits until all of them have added to their counter. Entries go out stage by stage, in every stage wave by wave;
the records of the experts go ahead as far as their queue has places. A counter may be shared by later stages only if everybody who adds later waits for all who added before: then a value names its records for certain.

| Counter | Task |
|---|---|
| 1 to 58 | stages of the waves, given out in turn |
| 59 | sums of the experts of a layer. One `eng_layer` per layer serves all waves, so its counter belongs to none |
| 60 | errors, at the controller |
| 61 | end of the step, at the controller |
| 62 | flash has nothing left to read, at the controller |
| 63 | order of the choices: CHO packets carry no layer, so the router programs of layer l + 1 also wait until all choices of layer l are out |

**Patches.** `wait_val` and `wait2_val` grow by what their counter gets per step (modulo 2^16), `step` of `eng_layer` and the third argument of `sample` grow by 1. Nothing else changes.

**Before the first step** the head sends raw packets: counters 1 to 63 of all nodes to 0, the place for errors, `k_share` at the ports, 32 rotation frequencies at the vector tiles, `eng_const` for every engine. `first` differs from stack to
stack, so the lists of two dies differ. All words of the head stand in one function, `Table.head`; it has a place for `pause`, which is not in `table_t` yet.

**Order rule of the DMA.** Copies that belong to layer n + 1 (keys and values that were moved out) come before the weights of layer n in a flash queue, never behind them: a queue is read in order. The tables here hold no copies (`eng_copy`) yet.

## 2. Programs of the vector tiles

A `vec_run` names a program, the tokens it works on and a parameter block of 256 bytes. args: a0 = {first set 0+8, sets 8+8, part 16+4, parts 20+4, flags 24+8}, a1 = place of the block, a2 .. = places. A program goes through the groups of four
tokens that live on its tile, sets rising, in each set the halves; group i belongs to the record with i mod parts = part, so the three clusters of a tile share the work without talking to each other.

| Program | Reads | Writes |
|---|---|---|
| `embed` | token numbers, embeddings | residual of layer 0; zeros if the request of the token is not live |
| `forward` | residual, results of tiles or sums of the experts, gain | new residual, operands of the next matrix; on demand activations to all engines |
| `rope` | results of W_Q and W_KV, gains | queries, the new entry of the list of its request |
| `relay` | results of a matrix or of the attention | operands of the next matrix (with a gain: normed). Lines without a live request are not read and become zeros |
| `choose` | router scores, bias | the k best experts and their gates, to memory and to the engines |
| `sample` | logits, token numbers | event to the controller: largest logit, whether the next draft is right |

The six programs with all their arguments: `rules.py`, `PROG` and `PAR`. At product size a block is a list of streams (place, step, size, pieces, flags) with the numbers per token through `norm_rope_q8` and the steps with 32-bit numbers: enough for
places, order and time, not for the values.

## 3. What a step computes, and where it rounds

Rounding is to the nearest, ties to even, everywhere. **What rounds to zero is +0 in every format.** BF16 and FP32 never become infinite, the largest finite number stays. e(..) are exponents of the model file (`[exp]`), chosen by the converter of real weights.

1. r = embedding[number], BF16.
2. x = norm(r, gain) in E4M3 (`norm_rope_q8`, exact as in `tb/vec/ref.py`).
3. y_q = W_Q x, y_kv = W_KV x: exact sums of products E4M3 x E4M3, times 2^e, rounded once to BF16. Model B: W_QA, norm, W_QB.
4. Query and new entry = norm and rotation at position p = len + tau, E4M3. The entry goes to place p of the list of its request.
5. o = attention over the listed units of 16 entries, only entries up to p (`tb/attn/ref.py`: score, softmax, sum, BF16), then times 2^e to E4M3 (A) or BF16 (B). A list is filled up with units behind the token's own one; they are not read.
6. y_o = W_O o in BF16. A: two slices, two parts. B: relay, W_OA in 4 groups, relay, W_OB.
7. r1 = r + parts of y_o in rising order, sums in FP32, rounded once to BF16.
8. xr = norm(r1) in E4M3 for the router; the same norm in FP4 with a scale per 16 numbers goes to the engines.
9. Router scores W_R xr in BF16; the k best of score + bias (`tb/vec/ref.py`, `route`; A: 4 of 40, B: 6 of 24), gates in BF16.
10. Experts: sum over the chosen experts of a stack of gate x down(SwiGLU(gate and up)), exact in `tb/engine/ref_engine.py` and `tb/m4.py`, added in the order of the choices in FP32, rounded to BF16 per stack.
11. r of the next layer = r1 + sums of the stacks 0, 1 .. that have a choice of this token, FP32, rounded once to BF16.
12. After the last layer: norm, head, largest logit (of equal ones the lowest number).
13. Between two steps (program of the controller): drafts hold as long as each equals the choice before it; the length grows by the number a of tokens that hold; `live` ends when len + q > 1,024 cap.

A row whose request is not live gets operands of zero (embeddings and relays) or old content; its results count for nobody, no entry is written, no choice is sent. A sender of choices without a live token sends one packet with only the mark `last`.

**The small models.** A follows MiniMax M4 (4 choices, a scale per 16 numbers, three drafts), B follows DeepSeek V4.1-Flash (6 choices, a scale per 32, low-rank W_Q, grouped W_O, one draft). Left out: scans and pooled index keys (lists are given),
several residual streams, sqrt(softplus) gates, shared experts, windows. Their circuits come with steps 14 and 15.

## 4. The reference

`soc_ref.run(table, memory, steps, order)` keeps the queues of all nodes and starts a record when its counters allow it. With `order` = a number the start, the stores and the ADDs come in a random order; the memory after the step must be the same. `log.writes`
holds (step, record, node, die, half, first unit, bytes), `log.reads`, `log.act`, `log.choices`, `log.flash`, `log.tokens` the rest.

With `trace=True` every record on every node also gets its packets, for the test bench of one node:

| Function | In | Out |
|---|---|---|
| `tile_traffic(log, step, d, x, y)` | records, answers | request fields (port, word, words, group and members, place of the answer), words of 256 bytes, ADD |
| `vec_traffic` | records, answers | requests, words, ACT, CHO, events, ADD |
| `eng_traffic` | records, ACT, CHO, flash pages | quarters of 256-byte words (in the order token, group, channel), ADDs |
| `port_traffic(t, log, step, d, h, p)` | requests as they come, words | one answer per single field or complete group |
| `ctl_traffic(t, log, step)` | events | records in the order of the table |

`totals(t, log)` adds all this up.

## 5. The checker

`check_table.check(table)` returns a list of texts, an empty one means accepted. It works in four steps.

1. **Every record alone**: fields fit, masks hit nodes of the right kind and all of them, rectangles and shapes are possible, results fill whole words, tags count up, the record is one that today's circuits can do.
2. **The table is sent and played** with the places of the queues (4 for tiles, 16 for vector tiles, 4 / 4 / 1 for engines, 4 CHO packets per vector tile). If all stand still, it says who waits for what. Counters only rise, so one order that comes to the end proves all.
3. **Counters**: a wait names the sum of whole records; everybody who adds later must wait for all who added before. From this follows for every record who is surely done when it starts. The patch of a value equals what the counter gets per step. A counter is never
   32,768 or more away from the value that a waiting record looks at (16 bits). Choices of two layers cannot mix. The end of the step covers all records.
4. **Memory**, with one place per 64 bytes: a read needs a writer that is surely done *and* belongs to the same region (activations: to the same layer); a write needs that all readers of the old content are surely done; a word of 256 bytes is written once, whole, by one
   node; nothing is written that nobody reads; every access lies in the line of its token and in a region of the right kind, format and layer. Members of a group read are as many as the port is told. `keep` finds the operands it expects.

@@CHECK@@

## 6. Product size

@@PRODUCT@@

## 7. Where the rules cannot be used as written

@@RULES@@

## 8. Open

@@OPEN@@

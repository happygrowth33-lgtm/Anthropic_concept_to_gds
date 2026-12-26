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
python tools/soc/check_chip.py minimax-m4 --context 92096 --layers 6        # with every place of the working memory; whole tables: --no-memory; one layer of every kind: --kinds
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
| 59 | sums of the experts of a layer. One `eng_layer` per layer serves all waves, so its counter belongs to none. At product size every `eng_layer` also adds at the controller: the last one says that nothing reads the flash any more |
| 60 | errors, at the controller |
| 61 | end of the step, at the controller |
| 58 at product size | the stage that the first `eng_layer` of a step waits for, see "Care of the flash" |
| 62 | free |
| 63 | order of the choices: CHO packets carry no layer, so the router programs of layer l + 1 also wait until all choices of layer l are out |

**Patches.** `wait_val` and `wait2_val` grow by what their counter gets per step (modulo 2^16), `step` of `eng_layer` and the third argument of `sample` grow by 1. Nothing else changes.

**Before the first step** the head sends raw packets: counters 1 to 63 of all nodes to 0, the place for errors, `k_share` at the ports, 32 rotation frequencies at the vector tiles, `eng_const` for every engine. `first` differs from stack to
stack, so the lists of two dies differ. All words of the head (`table_t`, 22 words) stand in one function, `Table.head`.

**Registers of the expert engine** come from the model file, there is no default: `[engine]` with `live` and `back` (spaces for the inputs of gate and up, and of down, for running tokens and for those from the ring), `lead` (lots ahead of the
results) and `ahead` (a channel stores a part only if it is fewer than this ahead of the slowest one, at most `lead`; 0 = off). `ahead` travels in `eng_const`, bits 26 and 27 of word 13, which were free.

**Care of the flash.** Worn blocks are written again while nothing reads the flash: from the last sums of the experts over the end of a step to the first read of the next one. One erase and one program take 64 x (46,875 + 1,266) cycles = 3.08 ms, more
than the end of a step of DeepSeek V4.1-Flash leaves. Five words of the head speak of it, times in cycles of 1 ns:

| Word | Meaning | From where |
|---|---|---|
| `quiet` | {adds per step, counter 59}: the window opens | number of `eng_layer` records |
| `lead` | first record of a step to its first read of the flash, at least | proven from the table: the first `eng_layer` waits for a stage of the last wave, and `table_time.soonest` gives the earliest end of that stage from bytes over the pins, without latency and without any loss |
| `window` | `quiet` to the first read of the next step, at least: tail + pause, or tail + lead without a pause | tail = `[care]` of the model file, from the simulation of the package |
| `pause` | the next step begins when only `lead` of the window is left | lead + `hold` of the model file; 0 = never |
| `may_wait` | only if more blocks than this wait | model file |

The tail cannot be proven from the table: drafts are not in it as records, only as sums of the model file.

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
A CHO packet holds whole tokens: two with up to four choices per token, else one. Choice 0 of every packet names the sender by its token (only the bits of die and vector tile count), also in a packet that carries nothing but the mark.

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
| `eng_traffic`, `eng_inputs(t, log, step, record)` | records, flash pages; ACT and CHO of all vector tiles of both dies | quarters of 256-byte words (in the order token, group, channel), ADDs |
| `port_traffic(t, log, step, d, h, p)` | requests as they come, words | one answer per single field or complete group |
| `ctl_traffic(t, log, step)` | events | records in the order of the table |

`totals(t, log)` adds all this up. It is the traffic of the mesh. Three more users of a memory node do not go over the mesh; `beside(t, log)` gives their bytes per port, and the packets come from two functions:

| Function | What | Exact? |
|---|---|---|
| `link_traffic(t, log, step, d, h, p)`, `.residents` | experts that stay in HBM: first word at the port, words, how often (once per lot of `eng_rows` tokens), only if a token has chosen the expert | yes |
| `.down` | results of the down matrix of every choice: 64 bytes into the store behind ring and residents, and back for the sum | yes |
| `.ring` | parts of the experts that wait for their tokens in the ring | no, an upper bound: whether a part comes before its tokens depends on time |
| `ctl_memory(t)` | the controller of a die in half 0: it reads the entries (128 bytes each per step), once the head, the set-up packets and the request tables, and writes the token numbers | yes |

Channel c of a stack belongs to port 15 - c (small die: 1 - c); all channels of a stack carry the same number of bytes, an expert lies in equal parts on all of them.

## 5. The checker

`check_table.check(table)` returns a list of texts, an empty one means accepted. It works in four steps.

1. **Every record alone**: fields fit, masks hit nodes of the right kind and all of them, rectangles and shapes are possible, results fill whole words, tags count up, the record is one that today's circuits can do.
   Tiles that read a block of weights together find each other by the last two bits of the tag. That is safe because every tile record goes to all tiles of the die, idle ones too, the tags count up by one, and a tile holds at most four records until they end:
   all tiles see the same tags in the same order, and none is more than three records ahead of the slowest one.
2. **The table is sent and played** with the places of the queues (4 for tiles, 16 for vector tiles, 4 / 4 / 1 for engines, 4 CHO packets per vector tile). If all stand still, it says who waits for what. Counters only rise, so one order that comes to the end proves all.
3. **Counters**: a wait names the sum of whole records; everybody who adds later must wait for all who added before. From this follows for every record who is surely done when it starts. The patch of a value equals what the counter gets per step. A counter is never
   32,768 or more away from the value that a waiting record looks at (16 bits). Choices of two layers cannot mix. The end of the step covers all records.
4. **Memory**, with one place per 64 bytes: a read needs a writer that is surely done *and* belongs to the same region (activations: to the same layer); a write needs that all readers of the old content are surely done; a word of 256 bytes is written once, whole, by one
   node; nothing is written that nobody reads; every access lies in the line of its token and in a region of the right kind, format and layer. Members of a group read are as many as the port is told. `keep` finds the operands it expects.

A matrix lies in memory once, cut for one shape. So every record that reads it, whatever its wave, must have the same shape (`cuts`); operands, slices and results must fit the piece of the weights that the record names; slices are added by somebody.

**The flash** (only if the head speaks of it): the window opens after the last read, not before (`quiet`); `lead` is not longer than the records allow; `window` is tail + pause and holds an erase and a program; and

- **`lead` rule.** A block that is erased when a step begins must be ready before the step reads. So either `lead` is at least one erase and one program, or no step begins before the window has run out: `pause` above `lead`, and `may_wait` = 0. V4.1-Flash has experts
  in its first layer and cannot give 3.08 ms of lead; it takes the second way.
- **Order of pages, rule KEEP.** Copies into the flash must fill the pages of a block in their order, from page 0 of its first plane to the last one; the base die frees the old block only after the last page. A rewrite that stops earlier is refused: the program must
  finish the block or release it. (The tables of today hold no such copies; the rule is there for the pool of section 6.5 and has its own planted faults.)

**What this checker cannot see**: wrong numbers in a parameter block or a constant that no rule forbids. For the small models `tb/soc/ref/test_ref.py` finds them: it multiplies whole matrices, without tables, tiles or ports, and compares every number in memory bit by
bit. At product size `tb/soc/ref/cover_chip.py` works out from the fields alone whether every output of every token is made once from all its inputs. Both were written apart from the files here, and so was the order of the counters in `tb/soc/ref/order.py`.

| Test | What it plants or plays |
|---|---|
| `tb/soc/ref/mutate.py tables` | faults of 81 kinds in the small tables |
| `tb/soc/ref/faults_chip.py` | faults in tables at product size, the first five are faults that these tables really had |
| `tb/soc/ref/test_ctl.py` | the images through the real program of the controller, every packet compared |
| `soc_ref.py --orders n` | the same step in n random orders: the memory must be the same |

## 6. Product size

`mkchip.py` makes the whole step table of a model for the chip: all layers, both dies, 128 requests. `check_chip.py` plays it without data. "Accepted" in the table stands for whole tables without the map of the working memory: records, order, counters, places of
the plan, shapes, head. With every place of the working memory of both dies are checked: the first six layers of M4 (its two kinds) and one layer of each of the five kinds of V4.1-Flash, with one and two waves.

@@T1@@

- **M4 needs the pool above 92,096 tokens** (two waves; 94,144 with one): keys, values and index take 0.61 GB of a half for every 1,024 tokens. At 114,400 tokens @@NEED@@ would be needed. With the pool of section 6.5 most of them lie in the flash; it is step 18
  of the plan and not in these tables.
- V4.1-Flash has 6 tokens per request, so three sets per wave with two waves. Four waves would need gaps between the request numbers, see section 7.

@@T2@@

The time model `play.py` counted 26 records per layer for M4 with one wave and 116 for V4.1-Flash with four. The tables have more: matrices with the same operands are records of their own (they keep the operands in the tile), W_O of M4 needs a fourth slice, the router
has slices, the shared expert and the record of the engine were not counted.

**Time.** `table_time.py` adds up the table record by record with the rules of `play.py`: load, work and store of a record, one queue per kind of node, HBM shared with the stream of the experts, bridge, writing ports. Time per layer with experts, in microseconds:

@@T3@@

One wave agrees within 1 %. With two waves the records of today cost more, because a wave may not fill up the rectangles that the wave before has left empty: `tile_mat` knows a last set, but no first one. With the field `slow` two waves come within 4 % of the time model.
For V4.1-Flash with two waves this field is the largest single gain of section 7.

**Before the first read of the flash.** The first `eng_layer` waits for the stage named here; `lead` is the proven lower bound, the time model gives the likely time. Values for the whole tables in microseconds:

@@LEAD@@

## 7. Where the rules cannot be used as written

Numbers of sections are those of [soc.md](soc.md). "Tables" says what they do today, the last column is the smallest change that would settle it.

**Records and fields**

| Point | Tables | Proposed change |
|---|---|---|
| `eng_layer.lasts` had 5 bits, the senders of choices of all waves are 48, 96 or 192 | `lasts` = w8 24+8 | done in `records.py` |
| `tile_mat` is idle only for sets below 0 or above `slast`: rectangles of a later wave cannot be filled up with slices of the same matrix | own rounds for every wave | field `slow` = first set of the wave, w2 20+4 (free). Two waves then cost as much as one, see section 6 |
| `tile_att` and `tile_scan` have no upper limit for requests | chains of a record divide the requests of a wave | none needed; mktable must keep the rule |
| `eng_layer.kstep` has 16 bits, sums of two stacks 114,688 units apart do not fit | the sums of the stacks stand side by side in a line | none needed |
| `eng_layer` has one wait, no second one | it waits for the last wave only; that is enough, because the waves go out in order | none needed |
| choices carry no layer: those of layer l + 1 may not come before the last one of layer l | counter 63 and the second wait of the router programs | none needed; a bit "layer modulo 2" in the CHO packet would save a counter |
| form of the CHO packets: who sent it, tokens cut over two packets, senders without a request | sender in choice 0, whole tokens, one packet with the mark alone (section 3 here) | write it into section 9 |
| the engine keeps a store for bounds between channels (`cfg_ahead`) | `ahead`, `eng_const` w13 26+2 | take the field over into `records.py` once the bound is decided |

**Registers and memory**

| Point | Tables | Proposed change |
|---|---|---|
| `k_share` stands in bits 1 to 8 of a word of `hbm_cfg_t`: a REG packet cannot set it alone | register +0x200 of a port | give it this address |
| the rotation frequencies have no address | +0x200 + 8 i at the vector tiles | give them this address |
| `eng_const.first` differs from stack to stack | set-up lists of two dies differ | say so in section 8 |
| table, token numbers, request tables and buffers of the flash care | all in one part of 2 GiB, because the window of the controller shows one part | say so in section 6 |
| lines without a request, and with `own` = 1 the lines of a neighbour wave, are read though nobody has written them in this step | results count for nobody | the loader writes the working area once (error correction needs a first write); a row must not stop at a code 7F there |
| the pool of section 6.5 | not in the tables: M4 with 128 requests fits only up to the length of section 6 | step 18 of the plan |

**Shapes**

| Point | Tables | Proposed change |
|---|---|---|
| a value of 192 bytes (M4: 96 numbers per head) is rounded up to 256 bytes, W_O then needs a fourth slice | as written; the holes get weights of zero | allow three units per head if one tile writes the whole line: a third less work for W_O |
| operands of a slice begin at a word of 256 bytes, the last slice ends with the line; results that are operands have at least 64 numbers per share | rule of `check_table.py` | say so in section 7 |
| slices are added in BF16 by a program; a matrix with E4M3 results goes straight into the next matrix | E4M3 results come in one slice | say so in section 7 |
| a matrix is cut once, for all waves | one shape per matrix | say so in section 7 |
| `own` = 1 works on pairs of sets | three sets of a wave cost as much as four | none |
| a grouped matrix with fewer groups than shares | not possible | none today, no model needs it |
| four waves with 6 tokens per request break "sets x 32 divides by q" | V4.1-Flash: one or two waves | gaps between the request numbers of the waves (0 to 7, 11 to 18, 22 to 29, 32 to 39), known to the admission of the controller |

**Arithmetic and programs**

| Point | Tables |
|---|---|
| zero | every rounding to zero gives +0. The adapter must clamp to the largest finite BF16 instead of rounding to infinity |
| old list entries behind the token's own one | not read, nothing is added |
| `vec_norm` and `vec_move` | not used: the RAM of a cluster keeps nothing between two records, so everything is `vec_run` |
| when does a place in the queue of a node come back? | at the end of the record, with its ADD. Group reads rest on it: two bits of the tag tell them apart, so a tile may have at most four records open, the running one among them |
| "read" is not "stored": choices that have arrived prove only that the router has read the scores | `forward` waits for the sums and for its own operands |
| lists of `eng_copy` | end with an item of ones |


## 8. Open

1. **Drafts** are sums in the model files (time, bytes, operations), not matrices. So they are not in the tables, and the time from the last read of the flash to the end of the step comes from the simulation of the package.
2. **Pool and copies** of keys and values (section 6.5): no records yet. `check_table.py` tests the pages of a copy, not its places in HBM.
3. **Values at product size**: records, places, order and time are there; the vector programs are lists of streams, not a definition of the numbers. The small models define the numbers.
4. **Four waves** of V4.1-Flash, see section 7.
5. **`eng_const` values** at product size (exponents) come with real weights.

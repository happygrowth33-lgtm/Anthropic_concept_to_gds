export const meta = {
  name: 'npu-hbf-verify-blocks',
  description: 'Independent verification of the finished design blocks: own reference, attacks, planted bugs, reruns, fixes',
  phases: [
    { title: 'Verify', detail: 'one verifier per block who did not write it', model: '(name of the model)' },
  ],
}

const S = '$S'
const MODEL = '(name of the model)'

const RESULT = {
  type: 'object',
  properties: {
    block: { type: 'string' },
    verdict: { type: 'string', description: 'What can be relied on now and what cannot, in at most 150 words' },
    defects: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          what: { type: 'string', description: 'the defect and how it shows' },
          where: { type: 'string', description: 'file and line' },
          kind: { type: 'string', enum: ['rtl', 'test', 'model', 'documentation', 'specification misread', 'number not reproducible'] },
          severity: { type: 'string', enum: ['wrong results', 'hang or lost data', 'slower than claimed', 'test blind spot', 'minor'] },
          state: { type: 'string', enum: ['fixed', 'open'] },
          evidence: { type: 'string', description: 'failing test before, passing after, or why it stays open' },
        },
        required: ['what', 'where', 'kind', 'severity', 'state', 'evidence'],
      },
    },
    measurements: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          name: { type: 'string' },
          value: { type: 'string' },
          kind: { type: 'string', enum: ['measured', 'calculated', 'assumed'] },
          command: { type: 'string' },
          file: { type: 'string' },
        },
        required: ['name', 'value', 'kind', 'command', 'file'],
      },
    },
    synthesis: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          module: { type: 'string' },
          parameters: { type: 'string' },
          area_um2: { type: 'number' },
          min_period_ps: { type: 'number' },
          ram_bits: { type: 'number' },
          note: { type: 'string' },
        },
        required: ['module', 'parameters', 'area_um2', 'min_period_ps', 'ram_bits', 'note'],
      },
    },
    planted_bugs: { type: 'object', properties: { planted: { type: 'integer' }, caught_by_old_tests: { type: 'integer' }, caught_now: { type: 'integer' }, note: { type: 'string' } }, required: ['planted', 'caught_by_old_tests', 'caught_now', 'note'] },
    files_changed: { type: 'array', items: { type: 'string' } },
    open_points: { type: 'array', items: { type: 'string' } },
    changes_wanted_elsewhere: { type: 'array', items: { type: 'string' } },
  },
  required: ['block', 'verdict', 'defects', 'measurements', 'synthesis', 'planted_bugs', 'files_changed', 'open_points', 'changes_wanted_elsewhere'],
}

const ATTACK = {
  ecc: `Error-correction code of the HBF base die (rtl/hbf_ecc, tb/hbf_ecc; brief ecc.md). It got less review than the other blocks, so take nothing in it for granted.
- Build GF(2^10), the generator polynomial of the t = 6 code, an encoder and a decoder of your own from the algebra, not from gen_gf.py, before you open the designer's.
- All single and all double errors over the 576 cells; random patterns of weight 3 to 6 through the RTL (at least 50,000 each); weight 7 (must always be detected, never miscorrected); weight 8 to 12 (rate of
  miscorrection against what the code predicts); bursts; errors only in check, parity or marker cells.
- Erased pages: the all-ones word with a growing number of flipped cells against real codewords close to it. What is the smallest distance between an erased word and a valid codeword, and what does the decoder answer in between?
- Neighbouring words with different error counts and stalls in every pattern (state leaking from one word into the next), reset in the middle.
- The claimed strength: recompute the raw bit error rate at which the page failure rate meets the specification's limit (Table 33) with exact binomials, and check results/ecc_*.json.
- Who instantiates the decoder (rtl/hbf/hbf_ecc_dec.sv) and with which latency: does it still fit after your changes? Do not edit rtl/hbf; report it.`,
  link: `AXI over UCIe link (rtl/link, tb/link, third_party/tt-oca-harness-aou; brief link.md).
- Which parts come from the open core and which are ours: a table with file names. What of the HBF profile of the specification (sections 5.1, 6) is missing or done differently? Go through the specification's list line by line.
- AXI rules on both ends: several bursts with the same ID stay in order, different IDs may pass each other, data of a burst complete, response codes and user bits arrive with the right burst, 4 KiB boundary, back-pressure on every channel for thousands of cycles.
- Full rate: count the bytes on the wire yourself (flits x 256) and the payload; compare with 192 GB/s and the 75 % of the specification, for four ports with 4 KiB bursts and for single 64-byte reads.
- Both ends leave reset at different times; long idle, then a burst; low-power entry and exit while requests arrive; flits with errors (if there is no replay, say plainly what a corrupted flit does).
- Credits: long random runs in which every credit pool is exhausted; does everything drain at the end?`,
  hbm: `HBM4 model and controller (rtl/hbm, tb/hbm; brief hbm.md). The owner asked for a model that follows the real HBM4 specification. The JEDEC text itself is not available; values come from papers that quote it.
- Every parameter: open the source that the notes name (texts under ${S}/research) and check number, unit and what it was measured on. A value whose source does not say HBM4 must be marked as scaled or assumed. List each error.
- Write a third, independent rule checker from the parameter table and run it over command traces of the final controller, for both presets.
- The port that the NPU uses (256-byte words, a read accepted after a write to the same address returns the new data, reads return in order): long random runs with addresses that collide on purpose.
- Starvation: attention reads against ring reads and writes; refresh debt under full load; a stream on one bank only; the ring wrapping; queues full in every combination.
- The rate that matters: per HBF channel the package model gives the ring 205 GB/s while attention reads run. Measure what the controller really delivers for that mix, with refresh, and say whether 205 holds for a stack of 2.4 TB/s.`,
  attn: `FP8 attention tile (rtl/attn, tb/attn; brief attn.md).
- Own reference in exact integer arithmetic for the E4M3 products and sums, and own softmax in float64, written before you open the designer's.
- Error of the whole tile against exact attention: random inputs, all scores equal, one dominant score, very negative ones, masks that leave one token or none, 1M tokens of context (running sums that shift again and again). Compare with the accuracy the notes claim.
- Go through the equations of MSA2 in docs/design/attn.md and ${S}/research/m4_main/2612.11484.txt one by one: which does the tile compute, which are left to others, which are missing?
- Job sequences: neighbouring jobs with different token counts, 1 and 128 rows in use, KV memory that answers late, stalls on the outputs, load and drain at the same time as compute.
- Cycles per token and layer and the number of tiles for 2.5 PFLOPS: recompute them from the shapes of the layers (M4: 8 tokens per request, 128 requests; 412.9M MAC per token and layer in projections, 117.4M in attention) and say what share of the peak a tile reaches over a whole layer.`,
  vec: `Vector functions (rtl/vec, tb/vec; brief vec.md).
- SiLU, sigmoid, reciprocal root, rotary angles: exhaustive or dense against float64 over the whole input range, error in units of the last place, monotonic where it has to be, positions up to 1M.
- fp4_quant and swiglu_q4: own reference for both formats from the definitions (E4M3 scale per 16 numbers for MiniMax M4; power-of-two scale per 32 for DeepSeek-V4.1-Flash); ties, zeros, a block of zeros, largest values, saturation.
- router_top4, block_topk, expert_lists: ties, infinite or invalid scores, fewer candidates than k, more tokens per expert than rows, experts without tokens, layers back to back.
- norm_rope: accuracy of the normalisation for very small and very large vectors.
- What DeepSeek-V4.1-Flash needs beyond M4 (six choices per token, scale per 32): built, or missing? Build what is small.`,
  hbf: `One channel of the HBF base die (rtl/hbf, tb/hbf; briefs hbf_read.md and hbf_top.md).
- Specification first: ${S}/spec/spec.txt, chapters 4, 5, 9 and 11. For every "shall" that concerns a channel: built, tested, missing. Look hard at response codes and their extra information, order rules, register reset values and access rights.
- Reads and writes of the same page in every order around the program time; a block being refreshed while its neighbours are read at full rate; writes that stop half way; every error at the worst moment: two pages failing at once, an error in the first and in the last 64 bytes, errors in a burst with several tags.
- Two buffers per bank, the 16,384-command limit, commands of all four ports aimed at one plane, at one plane group, at all planes in the worst order: does every command get exactly one answer?
- Full rate: 192 GB/s sustained for 4 KiB bursts at 2 us and 128 planes, and what the core-die contract (two channels, command slots, transfer times) assumes about the NAND dies. Is that contract possible with the numbers in the sources?
- Thermal states, wear counters, read counters: wrap, threshold hit during a command.`,
  slice: `The NPU's own read lane, weight staging and FP4 tiles (rtl/hbf_rd_lane.sv, rtl/weight_stage.sv, rtl/m4_slice.sv, rtl/mac_tile_fp4.sv, rtl/pe_row_fp4.sv; tb/tb_m4.sv, tb/test_m4.py, tb/m4.py, tb/mutate.py).
The person who coordinates this project wrote them, so nobody else has checked them yet. There is no brief: the comments at the top of each file and ${S}/dev5/NPU_HBF_\uacf5\ub3d9\uc124\uacc4.md section 5 say what they are for.
Work in the clone ${S}/slice_repo (yours alone, newest version), not in this repository. You own exactly these files there.
- Own reference for the arithmetic, from the published formats: FP4 = E2M1 (values 0, 0.5, 1, 1.5, 2, 3, 4, 6 with sign), E4M3 scale per 16 weights (MiniMax M4) and power-of-two scale per 32 weights (DeepSeek-V4.1-Flash, MXFP4). Is every sum exact
  for the longest input (7,168) and the largest values? Can an accumulator overflow with legal data?
- Ring of the staging circuit: pointer wrap at every size, a part that is larger than the space left, ring exactly two experts, parts with several lots next to resident experts, a lot that arrives in the very cycle in which the part is released,
  nil parts next to parts with four lots, layer numbers modulo 4 when five layers are in flight, HBM that accepts a write but delays the read by thousands of cycles, HBM with random gaps on every channel.
- Look for a deadlock: draw the wait-for graph between flash stream, ring, buffer behind HBM, tile A, tile B and the token side, and try to close every cycle in it with traffic.
- Read lane: responses in the worst order, errors on the first and last beat, a retry while the page buffer is full, two outstanding pages per plane, back-pressure from the stage for a long time.
- The headline numbers: 192.0 GB/s per channel. How is the window chosen (tb/test_m4.py)? Count bytes yourself. The behavioural flash channel tb/hbf_ch_model.sv: compare its timing rules with the specification text and with the sources of tR and planes.`,
}

const list = args && args.blocks ? args.blocks : Object.keys(ATTACK)
const results = await parallel(list.map(b => () => agent(
  `You are a verification engineer for a chip project. Another engineer designed the block below; you did not write any of it.
Read first, completely: docs/design/common.md, docs/design/verify.md (what you do and the rules), the briefs named below in docs/design/, and docs/notes/notes_${b === 'hbf' ? 'hbf' : b}.md.

Your block: ${ATTACK[b]}

Tools: export PATH=${S}/eda/bin:$PATH BUILD_ROOT=${S}/build/${b}_v JOBS=1. Repository: this repository. S in the files is ${S}.
The machine is shared and has four processors: one heavy process at a time, nice -n 10. Report honestly. Return the structured result for the block as it is after your work.`,
  { label: `verify:${b}`, phase: 'Verify', model: MODEL, schema: RESULT })))
return results

export const meta = {
  name: 'npu-hbf-decoder-layout',
  description: 'Rebuild the root search of the HBF error-correction decoder with short wires, lay the decoder out, then check it independently',
  phases: [
    { title: 'Decoder', detail: 'local root search, proof of equal function, layout in 7 nm' },
    { title: 'Check', detail: 'a second engineer who did not see the work checks function and layout' },
  ],
}
const S = '$S'
const RESULT = {
  type: 'object',
  properties: {
    summary: { type: 'string', description: 'what is finished and what is not, in at most 12 sentences with numbers' },
    files: { type: 'array', items: { type: 'string' } },
    layout: { type: 'string', description: 'run folder, size in um, cells, routing violations, wire length, clock at TT/SS/FF, hold at TT/SS/FF, power' },
    proven: { type: 'string', description: 'how equal function was shown, which tests ran with which result' },
    open: { type: 'array', items: { type: 'string' } },
  },
  required: ['summary', 'files', 'layout', 'proven', 'open'],
}
const CHECK = {
  type: 'object',
  properties: {
    verdict: { type: 'string', enum: ['accepted', 'accepted with remarks', 'rejected'] },
    findings: { type: 'array', items: { type: 'object', properties: { what: { type: 'string' }, evidence: { type: 'string' }, fixed: { type: 'boolean' } }, required: ['what', 'evidence', 'fixed'] } },
    summary: { type: 'string' },
  },
  required: ['verdict', 'findings', 'summary'],
}
phase('Decoder')
const work = await agent(
  `You are the layout engineer \`dec\`. Your brief is docs/design/lay_dec.md: read it completely, then do it. ` +
  `Real tools and real results only: every number you report comes from a run whose log you name. Your final answer is the structured result.`,
  { label: 'dec: decoder with short wires', phase: 'Decoder', model: '(name of the model)', schema: RESULT })
phase('Check')
const check = await agent(
  `You check the work of another engineer; you have not seen how it was done. Block: the error-correction decoder of the HBF base die, rebuilt so that it can be routed. ` +
  `Brief of that engineer: docs/design/lay_dec.md. Their result: ${JSON.stringify(work)}. ` +
  `Do it yourself, do not trust the report: (1) write your own reference decoder in Python from the definition of the code (primitive polynomial, roots, layout of the word in bch_code_pkg.sv), not from the RTL, and compare it with the new RTL on ` +
  `random words with 0 to 8 wrong cells, on erased words, bursts, back-to-back words and gaps, both values of HOLD; (2) check the proof of the root search with your own 71 patterns; (3) plant at least five bugs in the new structure and see that the ` +
  `tests catch them; (4) open the layout: outline, pins at the places of the pin file, routing violations, set-up and hold at TT, SS and FF from the reports, slews, whether the gate-level run belongs to this netlist and these sources (time stamps, hashes); ` +
  `(5) look at the picture of the layout. Work in ${S}/build/lay_dec_check (tests there get a good share of the processors; one heavy job at a time, at most 2 GB, delete large intermediate files at the end). Repair small faults yourself in ` +
  `lay/rtl_dec and say so; report large ones. Write lay/plan/judged_dec.md (half a page). Stop only programs that you started.`,
  { label: 'check: decoder', phase: 'Check', model: '(name of the model)', schema: CHECK })
return { work, check }

export const meta = {
  name: 'npu-hbf-test-side',
  description: 'HBF base die, second round: IEEE 1500 test port, self test, spare lines for the vertical connections',
  phases: [{ title: 'Build', detail: 'two engineers, one part each', model: '(name of the model)' }],
}

const S = '$S'
const M = 'this repository'
const MODEL = '(name of the model)'

const RESULT = {
  type: 'object',
  properties: {
    owner: { type: 'string' },
    summary: { type: 'string', description: 'what stands now, in at most 180 words' },
    files: { type: 'array', items: { type: 'string' } },
    requirements: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          text: { type: 'string' },
          source: { type: 'string', description: 'section or line of the specification or of the brief' },
          status: { type: 'string', enum: ['met', 'partly', 'not met', 'left out'] },
          evidence: { type: 'string', description: 'test, command, result file' },
        },
        required: ['text', 'source', 'status', 'evidence'],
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
    planted_bugs: { type: 'object', properties: { planted: { type: 'integer' }, caught: { type: 'integer' }, note: { type: 'string' } }, required: ['planted', 'caught', 'note'] },
    interface_changes: { type: 'array', items: { type: 'string' }, description: 'ports that differ from the brief, and why' },
    open_points: { type: 'array', items: { type: 'string' } },
    changes_wanted_elsewhere: { type: 'array', items: { type: 'string' } },
  },
  required: ['owner', 'summary', 'files', 'requirements', 'measurements', 'synthesis', 'planted_bugs', 'interface_changes', 'open_points', 'changes_wanted_elsewhere'],
}

const PART = {
  tp: `the test port: \`hbf_1500\` (and \`hbf_1500_*\`), its connection to registers, resets and temperature sensors, and the small changes that this needs in the die level. Section "Owner tp" of the brief; specification 8.3 to 8.9 (l. 3700-4600), above all 8.5 (l. 3828-4436).
Think about these before you write: which registers must be reachable while the clock of the link does not run; what an instruction does whose answer is not there yet when the host shifts it out; how three clocks meet in one register access; how one update of the instruction register reaches 16 channels.`,
  bist: `self test and repair of a channel: \`hbf_bist\` (and \`hbf_bist_*\`), spare lines with shifting in \`hbf_pins\`, and the core-die side of both in the model. Section "Owner bist" of the brief; specification 4.1, 4.4, 5.2.4.5 (l. 1698-1756).
Think about these before you write: the self test is a client in front of the flash side of the router and must use the normal write path; what happens to the host's commands while it runs; how the lines are tested before the tables that hold the repair can be read (the tables come through the same lines);
what a failed line in the command bus does before it is repaired; how many spare lines the area of the vertical connections allows (section "TSV" in facts files).`,
}

const common = owner => `You are a senior design engineer for a chip project. You own one part of the base die of a High Bandwidth Flash stack: ${PART[owner]}

Your owner name in the brief is "${owner}". Read first, completely: docs/design/common.md (rules, tools, style), docs/design/hbf_test.md (your brief), docs/design/hbf_die.md (the plan of the first round) with docs/design/hbf_die_errata.md (corrections and decisions; they win), all docs/notes/notes_hbf_*.md,
then the parts of the specification that concern you, in the original (${S}/spec/spec.txt; the PDF with its figures is ${S}/spec_pdf/hbf.pdf), and the RTL in ${M}/rtl/hbf that you connect to.
Repository: ${M}. S in the files is ${S}. Tools: export PATH=${S}/eda/bin:$PATH BUILD_ROOT=${S}/build/hbf_${owner} JOBS=1.

How to work:
1. Publish the port lists of your modules in the repository first (complete ports, comments, outputs tied off), so that the other engineer can connect to them. Changes in files of the first round: only what the brief names, first in a copy in ${S}/work_hbf_${owner}, and into the repository once the old tests of that file pass with the change.
   Look at the time stamps before you copy: if somebody has changed the file meanwhile, merge by hand.
2. Get a complete first version standing early, with its functional tests; the owner of the project is waiting for this part. Then harden it: random traffic, faults, planted bugs, synthesis, timing.
3. Never commit, push, stash, checkout, reset or clean. Never stop a process or container that you did not start.
4. The machine has four processors for everybody: one heavy process at a time, nice -n 10, single simulations under two minutes, small sizes (PL_LG 4, short blocks) for function and the full size only where it matters. The disk is nearly full: delete your own build folders when you no longer need them.
5. Report honestly: a number needs the command that produced it; what is missing or doubtful is named.
Leave docs/notes/notes_hbf_${owner}.md in its final state (at most 150 lines; interface at the top) and return the structured result.`

phase('Build')
const parts = await parallel(['tp', 'bist'].map(o => () => agent(common(o), { label: `build:${o}`, phase: 'Build', model: MODEL, schema: RESULT })))
return { parts }

export const meta = {
  name: 'npu-hbf-join',
  description: 'Put the finished parts of the HBF base die together: 16 real channels behind link and adapter, headline rate, life of a stack, faults',
  phases: [{ title: 'Join', detail: 'one engineer builds and tests the whole die', model: '(name of the model)' }],
}
const S = '$S'
const M = 'this repository'
const MODEL = '(name of the model)'
const list = (d) => ({ type: 'array', items: { type: 'string' }, ...(d ? { description: d } : {}) })
const RESULT = {
  type: 'object',
  properties: {
    summary: { type: 'string', description: 'what the die does and what it delivers, in at most 200 words' },
    in_the_path: list('what was real RTL and what was a model when the headline number was measured'),
    measurements: {
      type: 'array',
      items: {
        type: 'object',
        properties: { name: { type: 'string' }, value: { type: 'string' }, kind: { type: 'string', enum: ['measured', 'calculated', 'assumed'] }, command: { type: 'string' }, file: { type: 'string' } },
        required: ['name', 'value', 'kind', 'command', 'file'],
      },
    },
    scenarios: {
      type: 'array',
      items: {
        type: 'object',
        properties: { name: { type: 'string' }, state: { type: 'string', enum: ['passed', 'failed', 'not run'] }, note: { type: 'string' } },
        required: ['name', 'state', 'note'],
      },
    },
    defects: {
      type: 'array',
      items: {
        type: 'object',
        properties: { what: { type: 'string' }, where: { type: 'string' }, state: { type: 'string', enum: ['fixed', 'open'] }, evidence: { type: 'string' } },
        required: ['what', 'where', 'state', 'evidence'],
      },
    },
    requirements_without_test: list(),
    planted_bugs: { type: 'object', properties: { planted: { type: 'integer' }, caught: { type: 'integer' }, note: { type: 'string' } }, required: ['planted', 'caught', 'note'] },
    files: list(), open_points: list(),
  },
  required: ['summary', 'in_the_path', 'measurements', 'scenarios', 'defects', 'requirements_without_test', 'planted_bugs', 'files', 'open_points'],
}
phase('Join')
return await agent(`You are a senior integration engineer for a chip project. The parts of the base die of a High Bandwidth Flash stack are finished, each tested by its own designer. You put them together, make the whole die work and measure what it delivers.
Read first, completely: docs/design/common.md (rules, tools, style), docs/design/hbf_join.md (your task), docs/design/hbf_die.md with docs/design/hbf_die_errata.md (plan and corrections, which win), all notes named there, then the code. Specification: ${S}/spec/spec.txt (OCP HBF v0.7.0).
Repository: ${M}. S in the files is ${S}. Tools: export PATH=${S}/eda/bin:$PATH BUILD_ROOT=${S}/build/hbf_join JOBS=1.
Get the headline number early (one channel through link and adapter, then sixteen), then go through the scenarios. Other engineers verify single parts at the same time: read their notes, tell them by a note in yours if you change something of theirs.
Never commit, push, stash, checkout, reset or clean; never stop a process or container that you did not start. Four processors for everybody: one heavy process at a time, nice -n 10, single simulations under two minutes where possible. Delete your own object folders when you no longer need them (full paths).
Report honestly: a number needs the command that produced it; what is missing or doubtful is named. No names of AI tools or models and no personal data in any file of the repository. Return the structured result.`, { label: 'join:hbf-die', phase: 'Join', model: MODEL, schema: RESULT })

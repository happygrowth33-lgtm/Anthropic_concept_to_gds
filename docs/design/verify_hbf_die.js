export const meta = {
  name: 'npu-hbf-die-verify',
  description: 'Independent check of the HBF base-die parts: own reference from the specification, attacks, planted bugs, reruns, fixes',
  phases: [
    { title: 'Verify', detail: 'one verifier per part who did not write it', model: '(name of the model)' },
  ],
}

const S = '$S'
const M = 'this repository'
const MODEL = '(name of the model)'

const RESULT = {
  type: 'object',
  properties: {
    part: { type: 'string' },
    verdict: { type: 'string', description: 'What can be relied on now and what cannot, in at most 150 words' },
    specification: { type: 'string', description: 'How many requirements of the specification passages were checked, how many are built and tested, built but untested, missing on purpose, wrong before your work' },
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
          name: { type: 'string' }, value: { type: 'string' },
          kind: { type: 'string', enum: ['measured', 'calculated', 'assumed'] },
          command: { type: 'string' }, file: { type: 'string' },
        },
        required: ['name', 'value', 'kind', 'command', 'file'],
      },
    },
    synthesis: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          module: { type: 'string' }, parameters: { type: 'string' }, area_um2: { type: 'number' },
          min_period_ps: { type: 'number' }, ram_bits: { type: 'number' }, note: { type: 'string' },
        },
        required: ['module', 'parameters', 'area_um2', 'min_period_ps', 'ram_bits', 'note'],
      },
    },
    planted_bugs: { type: 'object', properties: { planted: { type: 'integer' }, caught_by_old_tests: { type: 'integer' }, caught_now: { type: 'integer' }, note: { type: 'string' } }, required: ['planted', 'caught_by_old_tests', 'caught_now', 'note'] },
    files_changed: { type: 'array', items: { type: 'string' } },
    open_points: { type: 'array', items: { type: 'string' } },
    changes_wanted_elsewhere: { type: 'array', items: { type: 'string' } },
  },
  required: ['part', 'verdict', 'specification', 'defects', 'measurements', 'synthesis', 'planted_bugs', 'files_changed', 'open_points', 'changes_wanted_elsewhere'],
}

const FILES = {
  wr: 'rtl/hbf/hbf_wr_core.sv and the files it uses (hbf_wr_*.sv), rtl/hbf/hbf_scr.sv, tb/hbf_wr',
  blk: 'rtl/hbf/hbf_blk.sv, rtl/hbf/hbf_cmd.sv and the files they use, tb/hbf_blk',
  csr: 'rtl/hbf/hbf_csr.sv, hbf_route.sv, hbf_log.sv and the files they use, tb/hbf_csr',
  boot: 'rtl/hbf/hbf_boot.sv, hbf_therm.sv and the files they use, tb/hbf_boot (with nand_full.sv)',
  die: 'rtl/hbf/hbf_aon.sv, hbf_rst.sv, hbf_sbreg.sv, hbf_base_die.sv and the files they use, tb/hbf_die',
  top: 'rtl/hbf/hbf_channel.sv and the read path rtl/hbf/hbf_rd_*.sv, hbf_ecc_dec.sv, tb/hbf, tb/hbf_top',
}

const ATTACK = {
  wr: `Write path of one HBF channel.
- Specification: 5.4 with all sub-sections and table 13 (spec.txt l. 2194-2550), 11.5.2 (l. 5140-5258). Write your own model of the protocol in Python from these pages first: what goes in, which answer must come out, when.
- Units (4 KiB collected from 64 single writes or bursts): the same page from two ports at once; the same 64 bytes twice, in the same unit and after it was closed; a burst that starts in the middle or would leave the page; the 65th unit in the cycle in which one becomes
  free; the last part arriving in the very cycle in which the time limit ends; parts of a unit that already failed.
- Page order: pages of one block arriving in every order from different ports; page 0 again while later pages of the old pass wait; a program that fails at page n while n+1 ... n+5 are waiting, being encoded, being programmed; erase that fails with and without a spare block.
- Reads beside writes: a read of the page in every single cycle from the first collected part to 50 cycles after the answer (loop over the offset): new data, 0xA or, before the first part, old data; never old data after the write was answered, never a mixture inside one burst that the specification forbids.
- One host port that never takes its answers: do the other ports and the reads go on? 16,384 IDs, the same ID on two ports, same-ID order on one port.
- Planes: is a plane given back after every outcome? Count the cycles between ownership and use. Two core-die channels, all planes at once, programs that all end in the same cycle.
- Severe heat switching on and off at any time (0x9), limits cfg_* at 0, 1 and maximum, register changed during a unit.
- Scrambler: own implementation from the description; no equal patterns over all 2^23 inputs (hash them all); ones per bit position and per word near one half; what remains of the weakness of the error-correction code (open point 1 in notes_ecc.md).
- Rate: count the bytes yourself; write rate against min(units, planes) x 4 KiB / tPROG for 50, 75, 100 and 200 us.`,
  blk: `Block table, spare blocks, wear levelling, counters, zones, and the command bus to the core dies.
- Specification: 4.4.4-4.4.8 (l. 640-709), 5.2.4.3, 5.2.4.7, 5.2.4.9, 5.7, 11.4 (l. 4824-5284), 9 (l. 4600-4636). Own Python model of the tables from hbf_die.md sections 2 and 3.3 before you open the designer's.
- Invariants, checked after every step of long random runs by reading the whole tables: no physical block belongs to two host blocks; none is lost (free + used + bad + tables = all, always); a block that holds data is never erased while the host may still read it; bad blocks never come back.
- Everything at once: secure erase of a zone while blocks of it are being written, read and rewritten with KEEP; swap of zones with failed, retired, half-written blocks, swap with itself, sixteen swaps in one command; failures on all planes in the same cycle; the last spare of a plane asked for twice.
- Table entry written and looked up in the same cycle, from both core-die channels and from the read core, over all combinations of ports.
- KEEP: reads at next-1, next and next+1 in the cycle in which the program ends; a program that fails with KEEP on: does the host get the complete old block again, with the right error code for the write?
- Counters: exact, also with two reads of the same block in one cycle; at the limit; wrap-around. Wear levelling: spread of the erase cycles after 10^5 rewrites with a hot tenth of the blocks; is the choice really the least worn free block?
- Command bus: longest wait of a read and of a program under full load, starvation, the idle rule of np_idle, switching of own in the middle of traffic, two commands for one plane from different sources, order of data beats and commands.
- Look-ups at one per cycle and core-die channel for 100,000 cycles while transactions run: does one ever wait or come back wrong?`,
  csr: `Registers, ADMIN commands, routing of the four host ports, event log and interrupt of one channel.
- Specification: 5.2.4 (l. 1277-2160), 5.9.2 with table 16 (l. 2710-3464), 5.6 where it concerns ADMIN. Make your own table of every register field (offset, bits, access, reset value, side effect) and of every ADMIN command (opcode, address fields, data, answers, errors) from the text, then
  generate a test from it that runs by mainband and by sideband. List each deviation with the line of the specification.
- AXI order: a flash read and an ADMIN read with the same ID on the same port, in both orders, with the flash read taking 5 us; the same for writes. Which order do the answers have, and what do AXI and the specification ask for?
- Dead-locks: all four ports full of flash commands that cannot finish, then ADMIN commands behind them and on other ports; ADMIN read bursts that the host does not take; write data that arrive long before or after their command; commands of all four AxUSER types mixed at random for a long time: exactly one answer
  each, all beats, right IDs.
- Mainband and sideband write the same register in the same cycle; register read while the hardware changes it (64-bit halves!); write to read-only and reserved places; BUCR with a wrong key; EN switched off and on quickly; a reset request while its answer is held back.
- Log: 65 and more events in successive cycles from every source at once; two lost pages in the same cycle; wrap of the running number and of the time stamp; reading the log while events arrive; is every loss visible in the counters? Interrupt: each cause alone, masked, cleared while a new one arrives.
- Timers: value and unit turned into cycles for all three speed grades, at 0 and at the largest value (width of the product).`,
  boot: `Start-up of the core dies, tables saved in flash, thermal control.
- Specification: 7.2-7.5 (l. 3465-3627), 9.2 (l. 4636-4730), TMON and TTTEMP (table 16), 11.4. Rules that this design adds: hbf_die.md section 2 (6 and 7) and 3.6.
- Power cut at every step: a loop over many cut times during a save, during the erase of the old copy, during the very first start; after each, start again and compare the tables with an independent model of what must survive. Also two cuts in a row, and a cut during the start that follows a cut.
- Damaged copies: every page of the newest copy unreadable, one by one; a wrong length; a wrong check sum; a copy that is older but complete; both table blocks worn out or bad from the factory; more factory-bad blocks in a plane than there are spares. Never may a wrong table be taken as valid: how likely is
  that with this check sum?
- Data of the host after a reset without power loss: programs and erases in flight at the reset, for every phase of them; blocks that were complete must read back; the ones in flight must say so.
- An orderly stop (EN 1 -> 0) with 64 units waiting, with reads in flight, with a save already running; EN back to 1 before the stop has finished.
- The NAND model itself (nand_full.sv): does it notice misuse (program without erase, second program of a page, wrong page order, command to a busy plane, data beat without permission)? Plant such misuse in the RTL and see.
- Thermal control: own model of the stack (first-order, then two time constants), rates and temperature at the limit against the best possible constant rate; step of the ambient temperature by 20 C; noise of 1 step on the sensor; a sensor that is stuck; thresholds given in the wrong order; states change on the
  way up and down; sticky bit; CATTRIP; what happens to commands in flight in severe and at shutdown.`,
  die: `Die level: 16 channels with link and adapter, always-on registers, resets, power-up, register access by sideband, interrupt to the host.
- Specification: 4.5, 5.8 (l. 2584-2660), 5.9.1 (l. 2660-2760), 7 (l. 3465-3627), and the parts of the UCIe text that the design quotes. Own table of the always-on registers from the text, checked by mainband (0x20) and by sideband.
- Clock domains: list every signal that goes from one clock to another and how (two registers, hand-shake, FIFO with Gray code). Any other crossing is a defect; so is a hand-shake whose data can change. Simulate with random phases, with clocks 1.00 : 1.07 and with 1.00 : 0.25, and with a random delay of one cycle in every
  synchroniser (put it into the model of the synchroniser).
- Resets: each type (pins, BUCR 00, 01, 10) for one channel while 15 run at full rate; two in a row; during a register access; during a flit with an error that is being sent again; shorter than 1 us; glitch of 50 ns. What does the host see for commands that were under way?
- Power-up: every step in the wrong order or missing; a voltage out of range; host that sends traffic before READY; second power-up after a cut.
- Sideband: 32- and 64-bit requests, every byte enable, wrong address, parity error, two requests outstanding, requests while the main link is down or in reset, a completion that nobody takes. Interrupt: message while the sideband is busy, two causes shortly after another, lost message.
- 16 channels: where are bytes counted, which window, is the traffic of every channel checked for its data and not only counted? Repeat the main number with your own counter outside the design: 3.072 TB/s for 4 KiB reads at 2 us and 128 planes.`,
  top: `The complete channel and the read path.
- Specification first: chapters 4, 5, 9 and 11. For every "shall" that concerns a channel: built, tested, missing. Look hard at response codes and their extra information (tables 12 and 13), order rules, retry stages, batch bit.
- A day in the life with your own checker outside the design: power-up, tables, write weights block by block on all four ports, read back at full rate, refresh all blocks one after the other with KEEP while the reads go on, fail programs and erases on purpose, use up all spares of one plane, orderly stop, power cut, start again.
  Every byte read must be the newest one written, or the answer must say why not.
- Two buffers per plane: commands of all four ports aimed at one plane, at one plane group, at all planes in the worst order; 16,384 commands outstanding; does every command get exactly one answer? Invalidate (page, block) in the very cycle in which the page is sensed, transferred, decoded, sent.
- Errors: two pages failing at once, an error in the first and in the last 64 bytes, in a burst with several tags, during a refresh; retry by the base die and by the host.
- Rate: 192 GB/s sustained for 4 KiB bursts at 2 us and 128 planes with everything else switched on (scrambling, table look-up, log, thermal control); then with the real NPU reader (rtl/m4_slice.sv) as the client and full-size experts. Count bytes outside the design. What does a refresh of the whole stack in 24 h cost, and what
  does one write cost the reads in latency (published: writing at 0.25 GB/s raises the read p99 from 6 to 90 us, arXiv 2612.04793)?
- What the core-die contract (two channels, command slots, transfer times) assumes about the NAND dies: possible with the numbers in the sources?`,
}

const list = args && args.parts ? args.parts : Object.keys(ATTACK)
const results = await parallel(list.map(b => () => agent(
  `You are a verification engineer for a chip project. Another engineer designed the part below; you did not write any of it.
Read first, completely: docs/design/common.md (rules, tools, style), docs/design/verify.md (what you do), docs/design/hbf_die.md with docs/design/hbf_die_errata.md (plan of the HBF base die and its corrections, which win), docs/notes/notes_hbf_${b}.md
(the designer's notes${b === 'top' ? '; also notes_hbf.md, hbf_read.md and hbf_top.md' : ''}), then the code. Specification: ${S}/spec/spec.txt (OCP HBF v0.7.0).

Your part: ${ATTACK[b]}

You own these files now, and only these: ${FILES[b]}, results/hbf_${b}_*.json, docs/notes/notes_hbf_${b}.md. A defect in somebody else's file: prove it with a small test and report it under changes_wanted_elsewhere. rtl/hbf/hbf_mgt_pkg.sv belongs to the coordinator.
Scratch: ${S}/work_hbf_${b}_v. Tools: export PATH=${S}/eda/bin:$PATH BUILD_ROOT=${S}/build/hbf_${b}_v JOBS=1. Repository: ${M}. S in the files is ${S}.
The machine is shared and has four processors: one heavy process at a time, nice -n 10. Delete your own large build folders when you are done with them (name full paths). Report honestly. Return the structured result for the part as it is after your work.`,
  { label: `verify:hbf-${b}`, phase: 'Verify', model: MODEL, schema: RESULT })))
return results

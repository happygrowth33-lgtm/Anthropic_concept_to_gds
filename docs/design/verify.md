> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# Independent verification of a finished block

You did not write this block and you do not trust it. Read `common.md` (rules, tools, style, report), the block's brief, the designer's
`notes_<block>.md` and the code. S = $S. Repository: `this repository`.
You own the block's folders now (`rtl/<block>`, `tb/<block>`, `results/<block>_*.json`) and may change anything in them; scratch space `$S/work_<block>_v`,
builds in `$S/build/<block>_v`. Other verifiers work on other blocks at the same time: stay out of their folders and out of the shared files.

## What to do
1. **Own reference first.** Before you read the designer's reference model or tests, write your own from the source (specification text, paper, mathematics) and
   compare: yours against theirs, yours against the RTL, on new random cases and on corner values. Every disagreement gets explained.
2. **Requirements.** Take the brief and the source passages line by line. For each requirement: is it built, is it tested, would the test notice if it were wrong?
   Missing or misread ones are findings.
3. **Attack.** Traffic the designer did not think of: long stalls on every port, everything at once, sizes at the limits, orders that the protocol allows but nobody
   expects, reset in the middle, errors at the worst moment. Long random runs with tight buffers against deadlock. Block-specific list: in your task.
4. **Numbers.** Rerun the command behind every measured number in the notes with the final files. Look at how it is measured: steady window, first and last
   transfer, warm-up, what is counted. A number that you cannot reproduce goes out of the notes.
5. **Tests of the tests.** Plant ten bugs of your own, different from the designer's; each must be caught. A bug that slips through means a better test.
6. **Read the RTL line by line** for what tests do not show: width and sign mistakes, counters that wrap, handshakes where valid waits for ready, a combinational path from
   port to port, state without reset that is read too early, assertions that can never fire, behaviour at parameter sizes other than the tested ones.
7. **Synthesis.** Rerun it for the modules you changed, and for the slowest one in any case (7 nm kit, 1,000 ps).
8. **Fix** what is wrong, in RTL or tests, with the smallest change that is right; run everything again. Update `notes_<block>.md` so that it is true for the final
   state, with a short section "Independent check": what was wrong, what was fixed, what stays open.

Rules of the machine: four processors shared by many. One heavy process at a time, always `nice -n 10`, `JOBS=1`, single simulations under about two minutes. Never stop
a process or container that you did not start. Never git commit, push, stash, checkout, reset or clean.

Report honestly: a finding with a failing test counts, a suspicion is named as such. No finding is a possible result, but then say what you tried.
Numbers in the final answer come from runs with the final files.

SUMMARY

The headline speeds of the package simulation repeat to the digit, but may not be printed as they stand.

1. MiniMax M4's 143.0 ms (29.1 tokens per second and user) is a lucky case. With the proposed registers (live 2,3; background 2,2; lead 2) the speed depends on where in an expert's 20 us the choices arrive. 294K tokens fall right; at 286,720 tokens a whole step gives 25.9, at 114K 26.0, on average about 27. With live (3,4), background (1,2), lead 2 I get 29.1 at every length and seed tried; perf:sceptic and late:design ran them in RTL without loss.
2. The circuits as they stand give 26.0 (M4) and 72.6 (V4.1-Flash). CORRECTION: README line 36 has my earlier 61.5; that counts on the 8-bit activations of the model file, which today's tiles cannot take. 72.6 is with 4 bits.
3. New for M4: simulation and calculation let the index send one score per unit. soc.md section 9 promises that only for units of 8 keys or more; M4 has 4. As written, M4 falls to 27.5.
4. V4.1-Flash's 87.6 is sound within 5 %, but counts on five things that are not in the circuits. My own account gives 93.1 against 88.6, both without rewriting.
5. If one page in 100,000 is weak, both fall by about 30 % (20.3 and 63.0). The bound cures that (29.0 and 88.1), but not one page in 1,000 (21.5 and 76.9).
6. The patch of the calculation is right if the second RAM for sums is built.

PRINT THIS (simulated; 128 requests; flash with 2 us and 128 planes, which no maker confirms)

Model, context | per user | package | TB/s per stack | condition | uncertainty
M4, 294K | 29.1 | 3,724 | 2.67 | registers (3,4),(1,2), lead 2; second RAM for sums; index maximum over 4 keys; no heat limit, no weak page | 2 %: with these registers one RTL channel is 1.2 % slower than the simulator (516.1 against 510.1 us, m24.log), my account 1.4 % faster
M4, 114K | 29.2 | 3,733 | 2.68 | the same | the same
V4.1-Flash, 294K | 87.6 | 11,213 | 1.81 | registers (2,3),(2,3), lead 2; eight result ports; HBM pieces of 512 bytes; second RAM; 8-bit activations (soc.md step 13); no heat limit, no weak page | 5 %: no RTL yet for pieces of 512 bytes, my account +5 %; seeds 87.6 to 88.7
V4.1-Flash, 114K | 90.8 | 11,623 | 1.88 | the same | the same
V4.1-Flash, 4-bit activations | 90.2 (114K: 93.7) | 11,551 | 1.86 | the same without step 13 | the same; whole layer in RTL 0.5 % slower (m24.log)
M4, circuits of today | 26.0 (114K: 25.4) | 3,333 | 2.39 | nothing more built | upper value: with this split the simulator is 1 to 3 % too fast for one RTL channel (m24.log), 21 and 23 % in two smaller tests (their report)
V4.1-Flash, circuits of today | 72.6 (114K: 73.9) | 9,296 | 1.50 | 4-bit activations, nothing more built | upper value: 6 % too fast for one RTL channel with this split (m24.log)
For hours at 85 C | 6.4 and 28.3 | 818 and 3,628 | 0.59 and 0.58 | flash held at 0.60 TB/s | that of the heat model
For hours, experts in HBM | 6.9 and 73.8 to 76.3 | 882 and 9,441 to 9,765 | 0.59 and 0.41 to 0.43 | the same; not 90.8 | the same

M4's 29.1 also counts on erases beside programs. The controller's program as written gives 28.6 (V4.1-Flash 87.5). README's "4 %" counts from 29.8, not from 29.1.

FILES (in $S/dbg/soc/work_sim)
REPORT.md; doc_lines.tsv (document lines, values that I sign, logs); rows.py with lists l0, l1, s1 to s33; m24.py (simulator against RTL channels); own/ (my account); calc/ (patched calculation); log/.

NUMBERS (tokens per second and user, 294K; command `python3 rows.py LIST OUT`)
- Without the limit on open lots: V4.1-Flash 89.5, M4 29.1 (l0.log). Made without it: all tables of notes_package_sim.md, results/package_sim.json, section 5 of their report. With it: only sections 1 and 2.2.
- Without rewriting: 88.6 and 29.8 (l0, s20). Every layer played instead of a selection: 87.5 and 29.25 (l1).
- Weak pages, without | with bound: 1 in 100,000: M4 20.3 | 29.0, V4.1-Flash 63.0 | 88.1 (s16); 1 in 10,000: 17.1 | 27.1 and 58.8 | 84.5 (s26); 1 in 1,000: 16.7 | 21.5 and 57.6 | 76.9 (s17).
- V4.1-Flash, one change at a time, 8 bits: blocks of 4 KiB 80.1; no second RAM 83.0; two result ports 79.8, four 86.6; today's registers 74.2; all four 61.5 (s15, s24). With 4 bits (`act = "fp4"` in line 22 of the model file): 72.6 (s32_fp4, s33_fp4). Ring 0.48 of a layer, as now proposed for the tables: 82.6; keep 0.33 (s30, s31).
- M4: no second RAM 28.2; every index score 27.5; both 26.4 (s20, s27).
- Rows of HBM twice as fast: 93.6 and 29.6. No refresh: 89.2 and 29.2 (s19, s27). Attention sure of 128 instead of 224 parts in 256 of a port: 85.3 (s19). Controller 500 instead of 60 us per step: 86.7 (s24). Sending the 121 records of a layer takes 21 of 830 us (from ctl.md); no time between two steps is measured.
- 114 planes: V4.1-Flash 88.6; M4 26.9 with the 85 requests that fit (s19, s20). With 3 us as well: 82.9 and 24.7 (s26).
- Own account: V4.1-Flash 37.71 ms, M4 137.47. Without rows and queues the two programs agree within 1 %, so theirs is right (own.log, s3).
- Shapes: only M4's vocabulary and its dense and draft widths are assumed.

PATCH step_py.patch. Sums: right only with the second RAM, and a row takes 10.1 ns with refresh, not 9. Table matrices and end of step: right. Memory: counts one of two tables (0.16 GB, harmless). It gives 95.8 (main 97.8). The 2.57 ms to the simulation: 30 reuse layers of 65 us (about 30 from ring writes beside attention, 22 rows, 12 rest), end of step 0.39 ms, other layers 0.25 (calc_layers.log, s21).

DOCUMENTS (doc_lines.tsv). All lines claim too much, except M4 with unplanned rewrites (6.7 printed, 8.2 simulated). I change two values of their table: experts in HBM M4 29.8, not 30.1; 1 weak page in 10,000 costs 41 and 33 %, not 20 and 14.

MISSED PLANTED ERRORS. Two change less than 1 % here (s19, s29). No refresh and faster rows change V4.1-Flash by 2 and 7 %, M4 by 0.5 and 2 %. Both unexplained RTL differences were run with today's M4 registers (results/engine_late.json), so they do not touch 29.1.

DONE: all points of task 3.
NOT DONE: weak pages at 114K without the bound (`v41f 2,3,2,3 ctx=114688 retry=0.001`); eight stacks of 8 dies (no such row in the simulator): print 24.8 and 88.2 only as calculated.

FAULTS
- docs/design/soc.md line 232, model/step/chain.py line 333, model/sim/records.py line 244: index, point 3. Test: `m4 3,4,1,2 live_lead=2 x_every=1`. Patch: a group of 8 rows sends two maxima of 4 keys.
- ref/tools/soc/mktable.py line 295: today's registers for every model. Patch: M4 live [3,4], back [1,2], lead 2 (928 of 1,024 lines); V4.1-Flash [2,3], [2,3], 2, ring 0.33.
- Their report, line 149: `ctx=114` means 114 tokens; write 114688.
- README line 36: 61.5, see point 2. Line 37: 22.5 belongs to the old proposal; now 20.3, with the bound 29.0.

QUESTION FOR THE OWNER
Four or eight result ports per attention tile? Two give 79.8, four 86.6, eight 87.6. I would take four: no new way for wires.

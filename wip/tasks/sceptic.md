# Task: sceptic
An engineer has handed in the result below. Your job is to find out what in it is wrong, not to praise it. You work alone and have not seen his reasoning.
Read `$S/dbg/soc/BRIEF.md`, his task sheet and his files. Then:
1. Take the statements that the owner would act on and test each yourself: run the commands again (through the queue `$S/dbg/slot`), recalculate the important numbers on another way, look into the logs that he names. Does the bench really contain what he says it contains (which files are real circuits, which are models)? Would his tests notice an error? Plant two or three of your own.
2. Look for what is missing: conditions, cases that were left out, numbers that only hold at a small size, comparisons with a value that itself was only calculated.
3. Small errors in his files you may repair yourself (say which); large ones you describe with the smallest proof.
Answer per statement: holds, holds with a limit (which), or wrong (proof). Then: may this go into the repository as it is, after named repairs, or not? Do not repeat his long simulations in full when a shorter one can decide it.

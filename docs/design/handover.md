> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.
> `$S` = the designers' scratch folder, which is not in this repository. "l. 2656" = line 2656 of the specification's text (see REVIEW.md).

# Hand-over, 25 December 2026, 21:55 UTC (order of the user, comes before everything else)

The user wants everything committed and pushed NOW, so that another agent on another, bigger machine can go on with the work. This machine (4 cores) is the bottleneck.
Whatever is only in your head or in your folder is lost for that agent. Write it down first, then go on with your work.

**Deadline 22:10 UTC.** Write one file: `scratchpad/handover/notes/<your key>.md` (keys: chan sign read write host link laydie dec npu blk boot die top adapter rules formal architect merge).
English, 40 to 120 lines, facts only, readable for somebody who knows chips but not this project. The repository is PUBLIC: no names of persons, no e-mail, no
session ids, no model names, no absolute paths of this machine (write `lay/...`, `rtl/...`, `tb/...`, `work/<folder>/...`).

1. **What I own**: blocks or tools, files, md5 (first 8 digits) of every circuit file of today's state.
2. **State**: for every block or test list: finished (with the result file), running now (command, how far), broken or open. Numbers with their conditions. Say plainly what is NOT proven.
3. **Next steps in order**: exact command for each, processor minutes and memory it needs (measured here, `CPU time` and `Peak memory` in the logs), what must be true before it may start, how to see that it passed.
4. **Traps**: what cost you time and is not written anywhere yet (tool behaviour, settings, order of steps). One line each.
5. **Files that only my folders hold** and that must go into the repository: one line per file or folder, `<absolute path> -> <place in the repository>`, in a block at the end that starts with the line `## FILES`.
   Circuits that differ from the common set (`merge/repo`) belong here, with one sentence what is different and whether it is tested. No databases, no build folders, nothing over 20 MB.
   (The block `## FILES` is cut off before the text is published, so absolute paths are allowed there and only there.)

Do not start new long runs before the note is written. Do not stop what is running. Do not rename or move files until 22:40, I copy from your folders.
No message to me is needed when the file is there; only if something must not be published.

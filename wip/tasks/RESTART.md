# After the restart of the machine (26 December 2026, 13:53 UTC): rules for everybody

1. At 13:45 UTC the machine was restarted. **All processes and containers ended, all files are still there** (last save on the branch work/cpu-mesh-dma: 13:54 UTC). Docker runs again.
   A build that was being written at 13:45 can be half done: delete the build folder of that one and build it again; everything else can be used as it is.
2. **The workflow that had started you is gone.** Your final answer comes straight to the coordinator, as plain text, in the order of the report that you know: summary (10 to 25 lines); files; numbers (what, value, needed, command, log);
   done and not done, point by point; faults (file and line, smallest test, patch, repaired or not); questions that are really the owner's. Nobody sees anything else of your work.
3. The queue is new: **six places in all on 4 processors** (`dbg/slot`): 2, 3 and 5 only for `/dbg/soc/`, 4 only for `/dbg/soc/work_perf`, 0 and 1 for everybody else (tests of both dies, proof scripts, layout checks). Before the restart 45 jobs shared 4 processors and each took ten times as long as alone.
   So: **one job at a time for each block** (designer and checker share it: say in the mail file who goes next), the most telling run first, no second worker, no list of jobs that goes on after your end time. `JOBS=1`, containers `--cpus 1`.
   One gigabyte per job is no problem, more than 3 GB needs a word here first.
4. **New end times:** mesh and controller 14:40, bus widths, floor plan and attention head 14:40, DMA and base-die side 14:55, package simulation 15:00, speed of a channel 15:30, both dies in one simulation 15:15, complete base die 15:30 UTC.
   What has not run by then is reported as "not done", with the command that would do it. A clear "not done" is worth more than a late answer.
5. The machine rule of the brief stays: never commit, push or stash; write only into your own folders; stop only what you have started.
6. **Stopping a process** (added 14:01 UTC): the machine went down because a search for a process number came back empty and the next command then sent a stop signal to every process of the machine. So: note the number when you start something (`echo $! > file`),
   and before you stop it check that the number is not empty and that its command line (`tr '\0' ' ' < /proc/<number>/cmdline`) lies in your own folder. Never give the output of `pgrep`, `pstree`, `ps` or `lsof` directly to `kill`; no `pkill`, no `killall`.
   A result, a log or a build that was written between 13:44:30 and 13:46 UTC says nothing: repeat it.

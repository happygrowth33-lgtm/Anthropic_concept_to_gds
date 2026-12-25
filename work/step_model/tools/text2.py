"""Sentences of README.md and docs/parts/npu_hbf_design.in.md that change with the second version of the search. python3 text2.py REPOSITORY (changed in place; run before
tools/filldoc.py, after filldoc2.py). The numbers of designs in README.md come from results/explore.json."""
import json
import sys
from pathlib import Path
R = Path(sys.argv[1])
rows = json.loads((R / "results/explore.json").read_text())
user = lambda m, **kw: next(r["real_tok_s_user"] for r in rows if r["model"] == m and all(r[k] == v for k, v in (dict(nand="2us", ctx=294, split=1) | kw).items()))
gain = [100 * (user(m, hbf=6, hbm=6, expert_tiles=1, f8=2.22, n=128) / user(m, hbf=4, hbm=8, expert_tiles=2, f8=1.78, n=128) - 1) for m in ("v41f", "m4")]


def edit(name, *pairs):
    p = R / name
    s = p.read_text()
    for a, b in pairs:
        assert s.count(a) == 1, (name, s.count(a), a[:90])
        print(f"{name}:{s[:s.index(a)].count(chr(10)) + 1}: {b[:200]}")
        s = s.replace(a, b)
    p.write_text(s)


edit("README.md",
     ("6,560 designs were calculated, and 1,666 of them fit along the die edge, on the compute dies and into HBM and HBF. With 128 requests and cool flash, none of them is faster.",
      f"{len(rows):,} designs were calculated, and {sum(not r['fails'] for r in rows):,} of them fit along the die edge, on the compute dies and into HBM and HBF. With 128 requests and cool flash, only one "
      f"package is faster, by {gain[0]:.0f} to {gain[1]:.0f} %: six flash stacks, and one FP4 tile per flash channel in place of two. No circuit is built like that."))
edit("docs/parts/npu_hbf_design.in.md",
     ("| Worn blocks that are written again and do not fit into the pauses | {{m.base.writes}} ms | – |\n",
      "| The flash waits before the first layer for | {{m.base.first}} ms | {{v.base.first}} ms |\n"
      "| It waits in all later layers together for | {{m.base.later}} ms | {{v.base.later}} ms |\n"
      "| Worn blocks that are written again and do not fit into these pauses | {{m.base.writes}} | {{v.base.writes}} |\n"),
     ("With M4, the ring in HBM hides the pauses of attention. What is lost is lost between two steps.",
      "With M4, the ring in HBM hides most of the pauses of attention. What is lost is mostly lost between two steps, and worn blocks are written again in that pause."),
     ("1 to 10 PFLOPS of FP8, 32 to 256 requests", "one or two FP4 tiles per flash channel, 0.2 to 4 PFLOPS of FP8, 32 to 256 requests"),
     ("- **If heat were no limit, more flash stacks would not help.** Six stacks with their FP4 units leave room for only 1 PFLOPS of FP8 on the compute dies.",
      "- **If heat were no limit, more flash stacks would hardly help.** With two FP4 tiles per flash channel, as in today's circuit, six stacks leave room for only 1 PFLOPS of FP8 on the compute dies."),
     ("With 128 requests, no design of this search is faster than the base configuration with experts pinned in spare HBM, for either model. All designs of the search have two FP4 tiles per flash channel, "
      "as the circuit does today. With one tile per channel and attention tiles in the place of the other, six flash stacks would give M4 33.5 tok/s per user, 5 % more than the base configuration with "
      "pinned experts. This is calculated (`python model/whole_step.py minimax-m4 ctx=294000 requests=128 flash=6 hbm=6 fp4=1 tiles=80`); the circuit does not exist.",
      "With 128 requests, no such design is faster than the base configuration with experts pinned in spare HBM, for either model.\n"
      "- **One FP4 tile per flash channel would change that, but not by much.** A tile takes in up to 256 GB/s, more than a channel delivers. If it also computes what waits in HBM, attention tiles get the "
      "place of the second one. In the exact model, with experts in spare HBM, six flash stacks then give M4 {{real.one6.128.m}} instead of {{real.base.128.m}} tok/s per user, and V4.1-Flash "
      "{{real.one6.128.v}} instead of {{real.base.128.v}}. With 64 requests, eight flash stacks give M4 {{real.one8.64.m}} instead of {{real.base.64.m}}: twice the flash for a third more speed. "
      "All of this is only calculated; no circuit is built like that."))

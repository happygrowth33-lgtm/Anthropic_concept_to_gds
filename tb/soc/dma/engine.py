#!/usr/bin/env python3
"""The bench of the whole engine (tb/engine) with another circuit behind the name eng_channel.

  python tb/soc/dma/engine.py lock engine NCH=2 ROWS=4       the channel of today and that of before beside each other: every output the same in every cycle
  python tb/soc/dma/engine.py copies engine NCH=2 ROWS=4 HAD_W=16      with the DMA at work beside the experts (dma_traffic.sv); every sum has to stay right
What comes after the first word goes to tb/engine/run.py as it is.
"""
import importlib.util
import os
import sys
from pathlib import Path

import old
import run

ROOT, HERE = run.ROOT, run.HERE


def main():
    what, *rest = sys.argv[1:]
    spec = importlib.util.spec_from_file_location("eng_run", ROOT / "tb/engine/run.py")
    eng = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(eng)
    folder = Path(os.environ.setdefault("BUILD_ROOT", str(ROOT / "build/soc_dma"))) / f"engine_{what}"
    os.environ["BUILD_ROOT"] = str(folder)
    os.environ.setdefault("RESULTS", str(folder))
    folder.mkdir(parents=True, exist_ok=True)
    get = eng.get_runner

    def runner(name):
        r = get(name)
        build = r.build

        def other(sources, defines, build_args, **kw):
            if what == "lock":
                sources = [f for f in sources if f.name != "eng_channel.sv"]
                sources += old.beside(ROOT, "eng_channel", folder / "src") + old.old_sources(ROOT, folder / "src", run.BEFORE, ["eng_channel"])
                defines = {**defines, "NETLISTS": 1}            # the observers of the bench look for a strip in another place
            elif what == "copies":
                sources = [f for f in sources if f.name != "eng_channel.sv"] + [old.with_dma(ROOT, folder / "src"), HERE / "dma_traffic.sv", *sorted((ROOT / "rtl/soc").glob("chan_*.sv"))]
            return build(sources=sources, defines=defines, build_args=[*build_args, "-Wno-PROCASSINIT"], **kw)
        r.build = other
        return r
    eng.get_runner = runner
    sys.path.insert(1, str(ROOT / "tb/engine"))
    sys.argv = ["run.py", *rest]
    eng.main()


if __name__ == "__main__":
    main()

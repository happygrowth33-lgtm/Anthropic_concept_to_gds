#!/usr/bin/env python3
"""Run the staged small-die correctness check. See README.md for scope and dependencies."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
MODELS = ("demo_a", "demo_b")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", type=Path, default=ROOT / "build/soc_die")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--reuse", action="store_true", help="reuse local builds and DMA readbacks from an unchanged checkout")
    ap.add_argument("--model-engine", action="store_true", help="use numerical experts in place of the RTL engine")
    args = ap.parse_args()
    if args.jobs < 1 or args.seed < 1:
        ap.error("jobs and seed must be positive")
    base = args.work.resolve()
    images = base / "verified"
    logs = base / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    for key in ("BUILD_ONLY", "CASE", "DIE_ENGINE", "FAULT", "KEEP", "KIND", "NAME", "PLUS", "REUSE", "RTL", "WORK", "WORKDIR"):
        env.pop(key, None)
    env.update(
        JOBS=str(args.jobs),
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        RESULTS_DIR=str(logs),
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONOPTIMIZE="0",
    )

    def run(*cmd, **options):
        subprocess.run([sys.executable, "-u", *cmd], cwd=ROOT, env={**env, **options}, check=True)

    dma = dict(BUILD_ROOT=str(base / "build"), WORK=str(base / "work"))
    if args.reuse:
        dma["REUSE"] = "1"
    run("tb/soc/dma/run.py", "startup", "-DLINK", "PL_LG=5", "BLK_LG=4", SEEDS=",".join(map(str, range(1, 257))), **dma)

    def transfer(pair):
        model, ch = pair
        target = images / model / str(args.seed) / f"ch{ch}.bin"
        if args.reuse and target.is_file():
            print("Reusing", target)
            return
        run("tb/soc/die/flash_image.py", images, model, str(ch), "--seed", str(args.seed), **{**dma, "REUSE": "1"})

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(transfer, [(model, ch) for model in MODELS for ch in range(2)]))
    ctl = dict(BUILD_ROOT=str(base / "ctl_build"), FW=str(base / "firmware"), DIE_IMAGES=str(images), SEED=str(args.seed))
    run("sw/ctl/build.py", "--out", ctl["FW"])
    if not args.model_engine:
        # Use the same build as tb/soc/eng/run.py engine, with the demo topology.
        build = base / "eng"
        run(
            "-c",
            "from tb.soc.eng.run import build; print(build('engine', 'demo', NCH=2))",
            BUILD=str(build),
            OBJCACHE=shutil.which("ccache") or "env",
            REUSE="1" if args.reuse else "",
        )
        ctl["DIE_ENGINE"] = str(build / "engine_demo_NCH2/Vtb_eng")
    if args.reuse:
        ctl["KEEP"] = "1"
    run("tb/soc/ctl/run.py", "die", BUILD_ONLY="1", **ctl)

    def check(case):
        label = ("model_" if args.model_engine else "rtl_") + case
        run("tb/soc/ctl/run.py", "die", **{**ctl, "KEEP": "1", "WORKDIR": label, "CASE": case})
        src = base / "ctl_build/tile_MINI1_mesh" / label / f"die_{args.seed}.log"
        dst = logs / f"{label}_{args.seed}.log"
        shutil.copyfile(src, dst)
        report = dst.read_text()
        for check in ["LIVE", "MESH", "NUMBER"] + ([] if args.model_engine else ["ENGINE"]):
            lines = [s for s in report.splitlines() if f" {check} " in s and s.endswith(" PASS")]
            if len(lines) != 1:
                raise RuntimeError(f"{case} needs one passing {check} report in {dst}")
            print(case, check, lines[0].split(check, 1)[1].strip(), flush=True)

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(check, [f"{model}_w{w}" for model in MODELS for w in (1, 2)]))
    print("PASS four staged small-die cases. Logs in", logs)


if __name__ == "__main__":
    main()

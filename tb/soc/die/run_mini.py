#!/usr/bin/env python3
"""Run the staged small-die correctness check. See README.md for scope and dependencies."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import subprocess
import sys

import package_io

ROOT = Path(__file__).resolve().parents[3]
MODELS = ("demo_a", "demo_b")


def check_memory(run, package, images, bench, args):
    """The live two-channel test and 16-channel weight transfer are independent."""
    def stack():
        folder, log = package / "traffic", package / "logs/sim.log"
        inputs = package_io.sources(images, MODELS, args.seed)
        if args.reuse and package_io.matches(folder, inputs):
            print("Rechecking the saved 16-channel responses in", folder, flush=True)
        else:
            pages = package_io.prepare(folder, inputs)
            print(f"Running all 16 channels together, {pages} pages per channel. Log in {log}", flush=True)
            run("tb/hbf_die/run.py", "package", *package_io.PARAMS, **bench, log=log,
                PLUS=f"+package_dir={folder} +package_pages={pages}", JOBS=str((args.jobs + 1) // 2))
        return package_io.publish(folder, inputs, log)

    def live():
        # Both scenarios use the same executable and need separate cold starts.
        built = args.reuse and (package / "build/small/made_from").is_file()
        for scenario, name in [("cold_start_and_layers", "two.log"), ("layers_with_errors", "two-errors.log")]:
            log = package / "logs" / name
            test = f"test_two.{scenario} passed"
            done = f"small: 1 tests, seeds {args.seed}..{args.seed}, failed: none"
            if args.reuse and log.exists():
                report = log.read_text()
                if test in report and done in report:
                    print("Reusing the live two-die result in", log, flush=True)
                    continue
            print("Running", scenario, "with the engine and base die together. Log in", log, flush=True)
            run("tb/two_die/run.py", "small", SOC_PACKAGE="1", **bench, log=log, TESTCASE=scenario,
                REUSE="1" if built else "", JOBS=str(max(1, args.jobs // 2)))
            report = log.read_text()
            if test not in report or done not in report:
                raise RuntimeError(f"missing live two-die result in {log}")
            built = True

    with ThreadPoolExecutor(max_workers=min(args.jobs, 2)) as pool:
        readbacks = pool.submit(stack)
        pool.submit(live).result()
        return readbacks.result()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", type=Path, default=ROOT / "build/soc_die")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--reuse", action="store_true", help="reuse local builds, memory transfers and live two-die results from an unchanged checkout")
    ap.add_argument("--package", action="store_true", help="test all 16 HBF channels and replay expert packets across UCIe")
    ap.add_argument("--model-engine", action="store_true", help="use numerical experts in place of the RTL engine")
    args = ap.parse_args()
    if args.jobs < 1 or args.seed < 1:
        ap.error("jobs and seed must be positive")
    if args.package and args.model_engine:
        ap.error("--package requires RTL expert packets, omit --model-engine")
    base = args.work.resolve()
    package = base / "package"
    if args.package and any(c.isspace() for c in str(base)):
        ap.error("the package runner needs a work path without whitespace")
    images = base / "verified"
    logs = base / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    for key in ("ADAPTER", "AS_READ", "BUILD_ONLY", "CASE", "DIE_ENGINE", "DIE_PACKETS", "FAULT", "KEEP", "KIND",
                "LINK", "MODULE", "NAME", "PATCH", "PLUS", "REUSE", "RTL", "SWAP", "TESTCASE", "WAY_PS", "WORK", "WORKDIR"):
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

    def run(*cmd, log=None, **options):
        command = [sys.executable, "-u", *cmd]
        if log is None:
            subprocess.run(command, cwd=ROOT, env={**env, **options}, check=True)
            return
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("w") as f, subprocess.Popen(command, cwd=ROOT, env={**env, **options},
                                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as proc:
            for line in proc.stdout:
                f.write(line)
                f.flush()
                if " INFO " in line or "Error" in line or "failed:" in line or line.startswith("PACKAGE "):
                    print(line.rstrip(), flush=True)
            if proc.wait():
                raise RuntimeError(f"{cmd[0]} failed, see {log}")

    dma = dict(BUILD_ROOT=str(base / "build"), WORK=str(base / "work"))
    if args.reuse:
        dma["REUSE"] = "1"
    run("tb/soc/dma/run.py", "startup", "-DLINK", "PL_LG=5", "BLK_LG=4", SEEDS=",".join(map(str, range(1, 257))), **dma)

    def transfer(pair):
        model, ch = pair
        target = images / model / str(args.seed) / f"ch{ch}.bin"
        if args.reuse and target.is_file():
            print(f"Reusing {target}")
            return
        run("tb/soc/die/flash_image.py", images, model, str(ch), "--seed", str(args.seed), **{**dma, "REUSE": "1"})

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(transfer, [(model, ch) for model in MODELS for ch in range(2)]))
    if args.package:
        bench = dict(BUILD_ROOT=str(package / "build"), RESULTS=str(package / "results"), SEED=str(args.seed))
        images = check_memory(run, package, images, bench, args)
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
        options = {**ctl, "KEEP": "1", "CASE": case}
        if args.package:
            label = "package_" + label
            trace = package / f"{case}.packets"
            trace.unlink(missing_ok=True)
            options["DIE_PACKETS"] = str(trace)
        run("tb/soc/ctl/run.py", "die", WORKDIR=label, **options)
        src = base / "ctl_build/tile_MINI1_mesh" / label / f"die_{args.seed}.log"
        dst = logs / f"{label}_{args.seed}.log"
        shutil.copyfile(src, dst)
        report = dst.read_text()
        for check in ["LIVE", "MESH", "NUMBER"] + ([] if args.model_engine else ["ENGINE"]):
            lines = [s for s in report.splitlines() if f" {check} " in s and s.endswith(" PASS")]
            if len(lines) != 1:
                raise RuntimeError(f"{case} needs one passing {check} report in {dst}")
            print(f"{case} {check} {lines[0].split(check, 1)[1].strip()}", flush=True)

    cases = [f"{model}_w{w}" for model in MODELS for w in (1, 2)]
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(check, cases))
    if args.package:
        packets = package / "packets"
        run("tb/soc/die/stack_routes.py", str(args.seed), str(packets), log=package / "logs/routes.log",
            BUILD=str(package / "routes"), OBJCACHE=shutil.which("ccache") or "env", REUSE="1" if args.reuse else "")
        counts = package_io.packet_files(packets, [package / f"{case}.packets" for case in cases])
        print(f"UCIe replay, packets by direction {counts}", flush=True)
        log = package / "logs/ucie.log"
        if args.reuse and (package / "build/adapter_TX_LG13/version.txt").is_file():
            bench["REUSE"] = "1"
        run("tb/ucie/adapter/run.py", "package", "TX_LG=13", **bench, PACKAGE_TRAFFIC=str(packets), log=log)
        if sum("PACKAGE side " in s and s.endswith(" PASS") for s in log.read_text().splitlines()) != 2:
            raise RuntimeError(f"missing UCIe results in {log}")
        print("PASS staged package checks in", package)
    print("PASS four staged small-die cases. Logs in", logs)


if __name__ == "__main__":
    main()

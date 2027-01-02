"""One cold start of both dies, then scenes from files, each in a child of its own (os.fork, as in test_two_faults.py).
Two processes stand ready: A after the cold start, B after the flash has been written as well. A job is a file <jobs>/<stage>/<name>.job {file, func, args, fault};
its scene is read from the file only then, so new ones can be written while the dies stand still. <name>.done says how it ended."""
import ctypes
import importlib.util
import json
import os
import signal
import sys
import time
import traceback
import warnings
from pathlib import Path

import cocotb
from cocotb.triggers import Timer

import test_two_faults as h
from test_two import QUICK, up
from two import now

C = ctypes.CDLL(None)
JOBS = Path(os.environ["JOBS_DIR"])
STREAM = int(os.environ.get("STREAM", 705))


def flush():
    sys.stdout.flush()
    C.fflush(None)


async def child(t, job, stage):
    """Never returns."""
    end = 1
    signal.alarm(2 * 3600)
    try:
        if job.get("fault") is not None and hasattr(t.dut, "u_bug"):
            t.dut.u_bug.n.value = job["fault"]
            await Timer(10, "ns")
        spec = importlib.util.spec_from_file_location("scenes_live", job["file"])
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        t0 = now()
        await getattr(m, job["func"])(t, **job.get("args", {}))
        print(f"VERDICT passed, {now() - t0:.0f} ns simulated")
        end = h.PASSED
    except BaseException as e:
        traceback.print_exc()
        print(f"VERDICT {type(e).__name__}: {e}")
    finally:
        flush()
        os._exit(end)


async def serve(t, stage):
    d = JOBS / stage
    d.mkdir(parents=True, exist_ok=True)
    (d / "ready").write_text(f"{now()} ns, {time.strftime('%H:%M:%S', time.gmtime())} UTC\n")
    while not (d / "end").exists():
        todo = sorted(p for p in d.glob("*.job") if not p.with_suffix(".done").exists())
        if not todo:
            time.sleep(1)
            continue
        job, name = json.loads(todo[0].read_text()), todo[0].stem
        flush()
        folder, t0 = Path(f"{stage}_{name}"), time.time()
        pid = os.fork()
        if not pid:
            h.own_files(folder)
            await child(t, job, stage)
        _, status = os.waitpid(pid, 0)
        end = os.waitstatus_to_exitcode(status)
        ru = os.times()
        todo[0].with_suffix(".done").write_text(json.dumps(dict(code=end, passed=end == h.PASSED, seconds=round(time.time() - t0), log=str((folder / "log").resolve()),
                                                                children_cpu=round(ru.children_user), at=now())) + "\n")


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def dies(dut):
    warnings.filterwarnings("ignore", "This process .* is multi-threaded")
    while not (JOBS / "go").exists():
        time.sleep(1)
    if hasattr(dut, "u_bug"):
        dut.u_bug.n.value = 0
    t = await up(dut, STREAM, **QUICK)
    flush()
    pid = os.fork()
    if not pid:
        h.own_files(Path("B"))
        try:
            await t.load()
            flush()
            await serve(t, "B")
        except BaseException as e:
            traceback.print_exc()
            (JOBS / "B").mkdir(parents=True, exist_ok=True)
            (JOBS / "B" / "failed").write_text(f"{type(e).__name__}: {e}\n")
        flush()
        os._exit(0)
    await serve(t, "A")
    os.waitpid(pid, 0)

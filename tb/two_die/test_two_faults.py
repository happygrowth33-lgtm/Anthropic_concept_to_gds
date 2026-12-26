"""Planted faults (faults.py): does a scene of test_two.py find each of them?

One cold start serves for all. For every fault the simulation forks itself: the child switches the fault on and plays the scene that ought to see it, so
that a failed assertion, or a state that nothing leads out of, ends the child only. If the fault is not seen the other scenes are tried. The children with
number 0 have no fault and must pass; the parent, without one as well, writes the flash and plays the first scene after all children have ended."""
import ctypes
import json
import os
import shutil
import signal
import sys
import time
import traceback
import warnings
from pathlib import Path

import cocotb
from cocotb.triggers import Timer

import faults
from test_two import QUICK, errors, layers, lost, up
from two import NCH, now

C = ctypes.CDLL(None)
PASSED = 100                                                            # what a child returns that has played its scene to the end
AT_ONCE = int(os.environ.get("JOBS", 2))


def wanted():
    """Numbers of the faults: FAULT=<n>, <a>-<b>, or a list of these."""
    parts = [[int(s) for s in part.split("-")] for part in os.environ.get("FAULT", f"0-{len(faults.FAULTS)}").split(",")]
    return [k for a in parts for k in range(a[0], a[-1] + 1)]


async def writing(t):
    await t.load()
    await layers(t)


async def reset(t):
    await lost(t, "channel", warned=False)


async def pace(t):
    """The layers with a look at the clock: some faults cost nothing but time. The ring of the staging has room for two layers, so at first only the link and
    the base die decide how fast the words come."""
    past, best = [], [0.0] * NCH

    async def watch():
        while True:
            past.append((now(), [t.get("n_words", c) for c in t.all]))
            if len(past) > 20:
                (t0, a), (t1, b) = past[-21], past[-1]
                best[:] = [max(x, 64 * (b[c] - a[c]) / (t1 - t0)) for c, x in enumerate(best)]
            await Timer(100, "ns")
    task = cocotb.start_soon(watch())
    await layers(t)
    task.cancel()
    t.log(f"from the lanes in the best 2 us: {', '.join(f'{x:.1f}' for x in best)} GB/s")
    assert min(best) > 100, f"only {min(best):.1f} GB/s from the lanes"


SCENES = {f.__name__: f for f in (layers, pace, errors, lost, reset)}   # after the flash has been written


def own_files(folder):
    """A folder for this child with all that the bench reads and writes; the file of the sums is open already."""
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()
    for f in [*Path().glob("flash*.hex"), *Path().glob("hbm*.hex")]:    # nobody writes them any more
        (folder / f.name).symlink_to(f.resolve())
    shutil.copy("sums.txt", folder)
    for fd in os.listdir("/proc/self/fd"):
        try:
            if os.path.samefile(f"/proc/self/fd/{fd}", "sums.txt"):
                os.dup2(os.open(folder / "sums.txt", os.O_WRONLY | os.O_APPEND), int(fd))
        except OSError:
            pass                                                        # not a file, or the list of files itself
    for fd in 1, 2:
        os.dup2(os.open(folder / "log", os.O_WRONLY | os.O_CREAT | os.O_APPEND), fd)
    os.chdir(folder)


async def child(t, k, scene):
    """Never returns: the process ends with the scene, also when an assertion of the circuits ends the simulation and with it this coroutine."""
    end = 1
    signal.alarm(3 * 3600)
    try:
        t.dut.u_bug.n.value = k
        await Timer(10, "ns")
        await scene(t)
        end = PASSED
    except Exception as e:
        traceback.print_exc()
        print(f"VERDICT {type(e).__name__}: {e}")
    finally:
        sys.stdout.flush()
        C.fflush(None)
        os._exit(end)


async def play(t, jobs, save=lambda said: None):
    """Plays (number of the fault, scene) for all jobs in children. Returns {job: why it has failed, "" if it has passed}; `save` gets it after every child."""
    left, running, said = list(jobs), {}, {}
    while left or running:
        if left and len(running) < AT_ONCE:
            k, scene = left.pop(0)
            sys.stdout.flush()
            C.fflush(None)                                              # or the child would print again what waits in the buffers
            folder, pid = Path(f"{k}_{scene.__name__}"), os.fork()
            if not pid:
                own_files(folder)
                await child(t, k, scene)
            running[pid] = (k, scene, folder, time.time())
            continue
        pid, status = os.wait()
        k, scene, folder, t0 = running.pop(pid)
        end = os.waitstatus_to_exitcode(status)
        assert end in (1, PASSED), f"fault {k}, {scene.__name__}: the simulator has ended with code {end}, see {folder / 'log'}"
        said[k, scene] = "" if end == PASSED else faults.why((folder / "log").read_text(errors="replace"))
        t.log(f"fault {k}, {scene.__name__}: {said[k, scene][:300] or 'passed'} ({time.time() - t0:.0f} s, exit code {end})")
        if end == PASSED:
            for line in (folder / "said.txt").read_text().splitlines() if (folder / "said.txt").exists() else []:
                t.log(f"    {line}")
            shutil.rmtree(folder)
        save(said)
    return said


@cocotb.test(timeout_time=10, timeout_unit="ms")
async def hunt(dut):
    """Every fault has to be found by a scene."""
    warnings.filterwarnings("ignore", "This process .* is multi-threaded")                      # the other threads of the simulator only sleep
    dut.u_bug.n.value = 0
    t = await up(dut, 704, **QUICK)
    listed = {k: faults.FAULTS[k - 1] for k in wanted() if k}
    path, said = Path(os.environ["RESULTS"], "two_die_faults.json"), {}

    def save(new):
        """What has been played so far: a hunt that is cut off has not been for nothing."""
        rows = {x["number"]: x for x in (json.loads(path.read_text()) if path.exists() else [])}
        for k, (where, name, file, *_) in {0: ("none", "no fault, all scenes have to pass", ""), **listed}.items():
            tried = {scene.__name__: why for (j, scene), why in (said | new).items() if j == k}
            by = next((s for s, why in tried.items() if why), "")
            if tried:
                rows[k] = dict(number=k, where=where, fault=name, file=file, found_by=by, why=tried.get(by, "")[:300], passed=[s for s, why in tried.items() if not why],
                               seed=int(os.environ["SEED"]))
        path.write_text("[" + ",\n ".join(json.dumps(rows[k]) for k in sorted(rows)) + "]\n")

    first = {k: f[5] for k, f in listed.items()}                        # the scene that ought to see it; before its first use the scene has to pass without a fault
    none = [0] * (0 in wanted())
    write = [k for k, name in first.items() if name == "writing"]
    said |= await play(t, [(k, writing) for k in write and none + write], save)
    await t.load()
    order = []                                                          # as the numbers were given
    for k, name in [(k, first[k]) for k in first if k not in write] + [(0, name) for name in SCENES]:
        order += [(0, SCENES[name])] * (0 in wanted() and (0, SCENES[name]) not in order)
        order += [(k, SCENES[name])] * (k > 0)
    said |= await play(t, order, save)
    for scene in SCENES.values():                                       # what nobody has seen yet
        said |= await play(t, [(k, scene) for k in listed if (k, scene) not in said and not any(why for (j, _), why in said.items() if j == k)], save)
    await layers(t)
    bad = [scene.__name__ for (k, scene), why in said.items() if not k and why]
    for k, (where, name, *_) in listed.items():
        by, why = next(((scene.__name__, why) for (j, scene), why in said.items() if j == k and why), ("", ""))
        bad += [k] * (not by)
        t.log(f"{'found' if by else 'NOT FOUND'} {k:2} {where}: {name}: {by}: {why[:200]}")
    assert not bad, f"scenes that fail without a fault, or faults that no scene finds: {bad}"

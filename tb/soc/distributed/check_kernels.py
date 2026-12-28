"""Compare live RTL kernel use with the independent software run of each table."""
import os
from pathlib import Path
import sys

import numpy as np

from kernels import Kernels

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tb/soc/die"))
from prep import make, soc_ref


class WriteMismatch(AssertionError):
    def __init__(self, location, delta):
        super().__init__(f"unexpected write data at {location}")
        self.location, self.delta = location, delta


def verify(kernels, name, waves=1, seed=1):
    ref = make(name, waves, 2, seed, layers=3)
    mem = soc_ref.load(ref.t, ref.data)
    jobs = soc_ref.Play(ref.t, mem, trace=True)
    jobs.kernels = kernels
    if hasattr(kernels, "bind"):
        kernels.bind(jobs)
    for step in range(2):
        jobs.play(step)
        soc_ref.between_steps(ref.t, mem, {t: (x, ok) for s, _, _, t, x, ok in jobs.log.tokens if s == step})
    assert len(ref.log.writes) == len(jobs.log.writes)
    for want, got in zip(ref.log.writes, jobs.log.writes):
        assert want[:-1] == got[:-1]
        assert want[-1].shape == got[-1].shape
        if not np.array_equal(want[-1], got[-1]):
            raise WriteMismatch(got[:-1], np.bitwise_xor(want[-1], got[-1]))
    assert jobs.log.tokens == ref.log.tokens
    for key in ("matrix", "attention", "norm_rope_unit", "router_top4" if name == "demo_a" else "route6"):
        assert kernels.totals[key], f"no RTL jobs for {key}"
    print(f"{name} {len(jobs.log.writes)} writes, {len(jobs.log.tokens)} token events, {kernels.totals} PASS", flush=True)


def check_routes():
    rng = np.random.default_rng(7)
    kernels = Kernels(os.getenv("BUILD_ROOT", ROOT/"build"))
    try:
        vec = soc_ref.VEC
        for k, count in [(4, 40), (6, 24)]:
            for scale in (0., 1., 10., 100.):
                code = vec.from_bf16(vec.from_float(rng.normal(size=(256, count))*scale))
                bias = rng.integers(-8000000, 8000000, size=count) if scale else np.zeros(count, dtype=int)
                want = vec.route(code, bias, k)
                got = kernels.route(code, bias, k)
                for x, y in zip(want, got):
                    np.testing.assert_array_equal(x, y)
            print(f"Top {k} ties and random inputs, 1024 rows PASS", flush=True)
    finally:
        kernels.close()


if __name__ == "__main__":
    check_routes()
    models = sys.argv[1:] or ("demo_a", "demo_b")
    for name in models:
        kernels = Kernels(os.getenv("BUILD_ROOT", ROOT/"build"))
        try:
            verify(kernels, name)
        finally:
            kernels.close()

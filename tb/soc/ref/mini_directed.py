"""Exercise the three changes that the default mutation stimuli cannot distinguish.

The two-stack fixture and the injected expert output values are unit tests only.
All cases call the actual reference method, first original, then mutated.
"""

import types
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
import numpy as np
import mutate
import soc_ref as original


def mutant(number):
    path = Path(original.__file__)
    src = path.read_text()
    _, old, new = mutate.REF[number]
    assert src.count(old) == 1
    mod = types.ModuleType("negative_control")
    mod.__file__ = str(path)
    exec(compile(src.replace(old, new), str(path), "exec"), mod.__dict__)
    return mod


def code(v):
    return int(np.asarray(v, dtype="<f4").view("<u4")) >> 16


def forward(mod, number):
    # With FP32 accumulation, 2^26 plus one rounds back to 2^26.
    # For the other case the non-selected stack contains a stale value.
    start, terms, per = (2**26, [-(2**26), 1], 0) if number == 5 else (1, [2, 8], 8)
    at = NS(gain=0, r=1, add=10, r_out=20, x=21, choices=22)
    c = NS(D=128, rstep=4, nadd=2, per_stack=per, k=1, cstep=1, atstep=8, astride=4, xstep=2, deps_e=0, deps_m=0)

    def arr(v):
        return np.full((1, 128), code(v), dtype="<u2").view("u1")

    def lines(d, h, base, v, stride, n):
        if base == at.r:
            return arr(start)
        assert base == at.choices
        return np.array([[1 << 45] + [0] * 7], dtype="<u8").view("u1")

    def get(d, h, a, n):
        assert a in (10, 14)
        return arr(terms[(a - 10) // 4]).ravel()

    out = {}

    def store(d, h, base, v, stride, b):
        out[base] = np.ascontiguousarray(b).view("<u2").copy()

    ctx = NS(z=NS(token=lambda h, v: v), no=0, lines=lines, get=get, store=store, gains=lambda *a: np.ones(128))
    # Only the residual before normalization is under test.
    with patch.object(mod.VEC, "norm_rope", return_value=(np.zeros((1, 128)), None, None)):
        mod.Play.prog_forward(ctx, NS(d=0), c, at, mod.U.FLAG["store"], [(0, np.array([0]))])
    return mod.ENG.bf16(out[20]).ravel()


def expert(mod):
    # One token with four distinct experts. Slots 1 and 2 swap in expert order.
    # Inject BF16 down projections at the reduction input. The real gate
    # multiplication, slot selection, FP32 reduction and BF16 store are used.
    experts = [0, 2, 1, 3]
    node = NS(
        d=0,
        h=0,
        id=(0, 0, 1),
        act=np.zeros((1, 128)),
        scale=np.zeros((1, 8)),
        cho=[(0, i, e, code(0.25), i == 3) for i, e in enumerate(experts)],
    )
    out = []
    z = NS(H=1, nch=2, cut=lambda T: (0, 0, T))
    t = NS(D=128, per_stack=4, consts={"exp": 0, "nf": 0, "nr": 4})
    ctx = NS(
        t=t,
        z=z,
        no=0,
        step=0,
        trace=False,
        log=NS(act=[]),
        weights={(0, 0, 0, e): ((), (), ()) for e in experts},
        put=lambda *a: out.append(a[-1]),
    )
    f = dict(lasts=1, abase=0, page=0, res=0, sbase=0, sstep=4, kstep=4)
    vals = [np.full((1, 128), code(y), dtype="<u2") for y in (2**28, 4, -(2**28), 0)]
    with (
        patch.object(mod.M4, "matmul64", return_value=np.zeros((1, 128))),
        patch.object(mod.VEC, "swiglu", return_value=(None, np.zeros((1, 128)))),
        patch.object(mod.VEC, "from_fixed", side_effect=vals),
    ):
        mod.Play.eng_layer(ctx, node, f)
    assert len(out) == 1 and not node.cho
    return mod.ENG.bf16(out[0].view("<u2")).ravel()


for number, expected, bad in ((5, 1, 0), (11, 1, 0), (20, 3, 11)):
    run = expert if number == 11 else lambda m: forward(m, number)
    good, changed = run(original), run(mutant(number))
    assert len(good) == len(changed) == 128
    assert np.all(good == expected) and np.all(changed == bad), (number, good[0], changed[0])
    print(f"PASS {number} expected={expected} reference={good[0]} mutant={changed[0]} lanes={len(good)}")

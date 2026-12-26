"""Random numbers of tools/soc/soc_ref.py (random_data) in the form of plain.py: M sizes and constants, W weights of every layer, S tokens, lengths and lists. Nothing is calculated here."""
import numpy as np

from plain import I


def rebuild(data, cap=1024):
    """-> M, W, S. Lists of old entries get zeros behind them up to `cap` entries: a list may name units that are not there yet."""
    e = data["exp"]
    layers = len(data["wk"])
    D = data["embed"].shape[1]
    R, q = data["num"].shape
    c, k = e["score"]
    moe = data["model"]["moe"]
    slices = data["model"]["run"].get("slices", {}).get("o", 1)         # W_O of model A takes its inputs in slices, each one is rounded
    experts = data["wr"][0].shape[0]
    M = dict(D=D, heads=(data["wq"][0] if "wq" in data else data["wqb"][0]).shape[0] // 256, experts=experts, width=data["g"][0][0][0].shape[0], choices=moe["choices"], stacks=1, slice=-(-data["wo"][0].shape[1] // slices) if "wo" in data else 1 << 20,
             c=int(c), k=int(k), deps=data["deps"], freq=[int(f) for f in data["freq"]], embed=data["embed"], gh=data["gh"], head=data["wh"], exp_h=e["head"])
    W = []
    for a in range(layers):
        w = dict(KV=data["wk"][a], R=data["wr"][a], ga=data["ga"][a], gq=data["gq"][a], gk=data["gk"][a], gm=data["gm"][a], bias=np.asarray(data["bias"][a], I),
                 experts=[(data["g"][a][x], data["u"][a][x], data["d"][a][x]) for x in range(experts)],
                 exp_k=e["kv"], exp_r=e["router"], exp_i=e["exp_i"], exp_out=e["exp_o"], exp_d=e["exp_d"])
        if "wq" in data: w.update(Q=data["wq"][a], O=data["wo"][a], exp_q=e["q"], exp_a=e["att"], exp_o=e["o"])
        else: w.update(QA=data["wqa"][a], gr=data["gr"][a], QB=data["wqb"][a], OA=list(data["woa"][a]), OB=data["wob"][a], exp_qa=e["q_a"], exp_q=e["q_b"], exp_a=e["att"] + e["relay"], exp_oa=e["o_a"], exp_b=e["relay_o"], exp_o=e["o_b"])
        W.append(w)
    old = [{rho: np.concatenate([np.asarray(data["old"][a][rho], I), np.zeros((cap - len(data["old"][a][rho]), 256), I)]) for rho in range(R)} for a in range(layers)]
    pos = (np.asarray(data["len"])[:, None] + np.arange(q)).ravel()     # units behind the token's own one give nothing and need not exist
    lists = [[[int(u) for u in li if u * 16 <= p] for li, p in zip(np.asarray(data["lists"][a]).reshape(R * q, -1), pos)] for a in range(layers)]
    return M, W, dict(num=np.asarray(data["num"], I), len=np.asarray(data["len"], I), old=old, lists=lists)

"""Slacks of the 15 accepted layouts of 26 December from results/layout.json, and what is left with the reviewer's reserve.

  python3 reviews/later_findings/scripts/slacks.py"""
import json
from pathlib import Path
d = json.loads((Path(__file__).resolve().parents[3] / "results/layout.json").read_text())
ACC = ["hbf_wr_ctl","hbf_blk","hbf_cmd","hbf_sbreg","hbf_rd_port","hbf_rd_dir","hbf_ecc_dec","hbf_wr_dir","hbf_sync_all","hbf_die_aon","hbf_base_die_fdi","hbf_sbreg_host","swiglu_lane","fp8_row_core","eng_reduce"]
rows = {}
for e in d:
    if e["node"] == "asap7" and e["block"] in ACC and e.get("setup_reg_ps_TT") is not None:
        rows[(e["block"], e.get("variant"))] = e
g = lambda e, k: e.get(k)
f = lambda v: "-" if v is None else f"{v:.1f}"
print("block variant laid_out_for check | TT wns reg in out thru rule200 | min(reg,rule) minus 40")
for (b, v), e in rows.items():
    r, rule, wns = e["setup_reg_ps_TT"], g(e, "setup_pins_rule_ps_TT"), g(e, "setup_wns_ps_TT")
    crit = min(x for x in (r, rule) if x is not None)
    print(f"{b:18s} {str(v):34s} {e['clock_ps']:5} {g(e,'check_ps_TT'):6} | wns {f(wns):>7} reg {f(r):>7} in {f(g(e,'setup_in_ps_TT')):>7} out {f(g(e,'setup_out_ps_TT')):>7} thru {f(g(e,'setup_thru_ps_TT')):>7} rule {f(rule):>7} | crit-40 {crit-40:7.1f} reg-40 {r-40:7.1f} wns-40 {wns-40:7.1f}")
print()
print("hold: reg TT SS FF | wns TT SS FF | strict reg TT SS FF | strict wns TT SS FF")
for (b, v), e in rows.items():
    h = [g(e, f"hold_reg_wns_ps_{c}") for c in ("TT","SS","FF")]; w = [g(e, f"hold_wns_ps_{c}") for c in ("TT","SS","FF")]
    s = [g(e, f"strict_hold_reg_ps_{c}") for c in ("TT","SS","FF")]; sw = [g(e, f"strict_hold_wns_ps_{c}") for c in ("TT","SS","FF")]
    print(f"{b:18s} {str(v):34s} reg {' '.join(f'{f(x):>7}' for x in h)} | wns {' '.join(f'{f(x):>7}' for x in w)} | strict reg {' '.join(f'{f(x):>7}' for x in s)} | strict wns {' '.join(f'{f(x):>7}' for x in sw)}")
print()
print("strict set-up: reg TT SS FF, wns TT; fmax TT, strict fmax TT, SS")
for (b, v), e in rows.items():
    s = [g(e, f"strict_setup_reg_ps_{c}") for c in ("TT","SS","FF")]
    print(f"{b:18s} {str(v):34s} {' '.join(f'{f(x):>8}' for x in s)} wns_TT {f(g(e,'strict_setup_wns_ps_TT')):>8} fmax {g(e,'fmax_mhz_TT')} strict {g(e,'strict_fmax_mhz_TT')} SS {g(e,'fmax_mhz_SS')} strict {g(e,'strict_fmax_mhz_SS')} FF {g(e,'fmax_mhz_FF')}")
print(len(rows))

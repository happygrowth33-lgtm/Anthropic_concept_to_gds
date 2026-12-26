#!/usr/bin/env python3
"""Build and run one HBM test configuration with Verilator + cocotb.

  python tb/hbm/run.py pc    RATE=9375 PRESET=0      device model: every rule at its limit, random traces against trace_check.py
  python tb/hbm/run.py ctrl  N_PC=8 RATE=9375        controller + models: functional tests against a Python reference
  python tb/hbm/run.py soak  N_PC=1 RATE=9375        long random traffic, every command checked (SEED, US, PRESET)
  python tb/hbm/run.py eff   N_PC=1 RATE=9375        sustained bandwidth per traffic pattern (US, ONLY=<case>,..., KNOBS=w_len=64,...)
  python tb/hbm/run.py pieces N_PC=1 RATE=9375       port K asks for single words: right words, order, order against writes, only what is needed
  python tb/hbm/run.py rates N_PC=1 RATE=9375        port K asks for single words: ns per request alone, beside ring and writes, and the longest waits of port R
  python tb/hbm/run.py m4    ROWS=2 HA_W=17          tb/tb_m4.sv unchanged, HBM = controller + eight models; k_load=1024, k_seq=1 and
                                                     k_share add attention traffic; ATT, RING, SMALL, FUNC as for tb/run.py m4
  python tb/hbm/run.py stage N_PC=1 k_load=1024      weight_stage alone in front of the controller, with bench tb/tb_stage.sv

  TWIN=1 in the environment: the controller of before (old_ctrl.py) runs beside the new one, every output has to be equal in every cycle
  DUT=whole: the controller of before takes the place of the new one (whole_block.sv): the measure for the gain

Settings: RATE (Mb/s per pin: 8000, 9375, 9600, 11000) and PRESET (0 slow, 1 ccdl4, 2 fast), chosen at the
start of the simulation, and the parameters of the bench such as N_PC and WB_LG, which need a program of their own.
"""
import json
import os
import sys
from pathlib import Path

from cocotb_tools.runner import get_results, get_runner

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SETS = {"pc": ("tb_hbm_pc", "test_pc"), "ctrl": ("tb_hbm", "test_ctrl"), "soak": ("tb_hbm", "test_soak"),
        "eff": ("tb_hbm", "test_eff"), "pieces": ("tb_hbm", "test_pieces"), "rates": ("tb_hbm", "test_rates"), "m4": ("tb_m4", "test_m4"), "stage": ("tb_stage", "test_stage")}
SLICE = ("WB_LG", "N_PC")                       # parameters of hbm4_slice.sv for kinds m4 and stage; names in small letters are its run-time options
DUT, TWIN = os.environ.get("DUT", "new"), bool(os.environ.get("TWIN"))
sys.path.insert(0, str(HERE))
WARN = ["-Wall", "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-PINCONNECTEMPTY", "-Wno-BLKSEQ", "-Wno-DECLFILENAME"]


def sources(kind, top):
    model = [HERE / f for f in ("hbm4_pkg.sv", "hbm4_cfg_pkg.sv", "hbm4_pc.sv")]
    rtl = [ROOT / "rtl/hbm/hbm_pkg.sv"]
    if kind == "pc":
        return rtl + model + [HERE / f"{top}.sv"]
    old = []
    if DUT == "whole" or TWIN:
        import old_ctrl
        old = old_ctrl.files(ROOT / "build/hbm/old" if not os.environ.get("BUILD_ROOT") else Path(os.environ["BUILD_ROOT"]) / "old")
    rtl += [HERE / "whole_block.sv"] if DUT == "whole" else sorted(f for f in (ROOT / "rtl/hbm").glob("*.sv") if f.name != "hbm_pkg.sv")
    rtl += old + [ROOT / "rtl/ram_1r1w.sv"]
    bench = model + [HERE / "hbm4_phy.sv"]
    if kind == "stage":
        return rtl + bench + [HERE / "hbm4_slice.sv", HERE / "hbm_model_is_slice.sv", ROOT / "rtl/engine/eng_fifo.sv", ROOT / "rtl/npu_ramfifo.sv", ROOT / "rtl/weight_stage_ctl.sv", ROOT / "rtl/weight_stage.sv", ROOT / "tb/tb_stage.sv"]
    if kind == "m4":                            # hbm4_slice under the name that tb_m4.sv instantiates
        others = [f for f in sorted((ROOT / "rtl").glob("*.sv")) if f.name != "ram_1r1w.sv"] + [ROOT / "rtl/engine/eng_fifo.sv"]
        return rtl + bench + [HERE / "hbm4_slice.sv", HERE / "hbm_model_is_slice.sv", ROOT / "tb/hbf_ch_model.sv", ROOT / "tb/tb_m4.sv"] + others
    return rtl + bench + [HERE / f"{top}.sv"]


def main():
    kind, params = sys.argv[1], dict(a.split("=") for a in sys.argv[2:])
    top, module = SETS[kind]
    if kind == "stage" and not (ROOT / "tb/tb_stage.sv").exists():
        sys.exit("kind stage needs tb/tb_stage.sv and tb/test_stage.py, which this copy of the repository does not have")
    module = os.environ.get("MODULE", module)           # another test on the same bench
    given = dict(params)
    speed = {k: params.pop(k) for k in ("RATE", "PRESET") if k in params}      # chosen at run time, so one program serves all
    slice_params = {k: params.pop(k) for k in list(params) if kind in ("m4", "stage") and k in SLICE}
    options = {k: params.pop(k) for k in list(params) if k.islower()}
    tag = "_".join([kind] + [f"{k}{v}" for k, v in {**params, **slice_params}.items()])
    name = os.environ.get("NAME")
    result = "_".join(["hbm", tag] + [f"{k}{v}" for k, v in {**speed, **options}.items()] + ([name] if name else []))
    folder = (tag.replace(kind, "bench", 1) if top == "tb_hbm" else tag) + ("_whole" if DUT == "whole" else "") + ("_twin" if TWIN else "")      # ctrl, soak, eff ... share one program
    build = Path(os.environ.get("BUILD_ROOT", ROOT / "build/hbm")) / folder
    out = Path(os.environ.get("RESULTS_DIR", ROOT / "results"))
    out.mkdir(exist_ok=True)
    build.mkdir(parents=True, exist_ok=True)
    import hbm4_cfg
    hbm4_cfg.write()
    r = get_runner("verilator")
    # cocotb makes every signal public, which stops Verilator from optimising: expose the bench alone
    vlt = build / "public.vlt"
    vlt.write_text(f'`verilator_config\npublic_flat_rw -module "{top}" -var "*"\n')
    commands = r._build_command
    jobs = os.environ.get("JOBS")
    r._build_command = lambda: [] if os.environ.get("NOBUILD") else [
        [str(vlt) if a == "--public-flat-rw" else jobs if jobs and c[i-1] == "-j" else a for i, a in enumerate(c)] for c in commands()]
    r.build(sources=sources(kind, top), hdl_toplevel=top, build_dir=build, parameters={k: int(v) for k, v in params.items()},
            defines={**({"TWIN": 1} if TWIN else {}), **{f"SLICE_{k}": int(v) for k, v in slice_params.items()}, **({"STAGE_HBM": 1} if kind == "stage" else {})},
            build_args=WARN + ["--assert", "-O3", "-CFLAGS", os.environ.get("SIM_OPT", "-O2")] + os.environ.get("VLT_ARGS", "").split(),
            always=not os.environ.get("REUSE"))         # REUSE=1: build only what is out of date; NOBUILD=1: take the program that is there
    env = {"PYTHONPATH": ":".join(filter(None, [str(HERE), str(ROOT / "tb"), os.environ.get("MODULE_PATH")])), "RESULTS": str(build if kind == "m4" else out), "TAG": result, "WORK": str(build),
           "HBF_PARAMS": ",".join(f"{k}={v}" for k, v in params.items()), "HBM_PARAMS": ",".join(f"{k}={v}" for k, v in given.items())}
    plus = [f"+trace={build}/{name or 'cmd'}.trace", f"+list={build}/list.hex"] + os.environ.get("PLUS", "").split()
    plus += [f"+{'pin_rate' if k == 'RATE' else k.lower()}={v}" for k, v in {**speed, **options}.items()] + [f"+verilator+seed+{os.environ.get('SEED', '1')}"]
    sys.path[:0] = list(filter(None, [str(HERE), str(ROOT / "tb"), os.environ.get("MODULE_PATH")]))
    if kind == "pc":                            # the command list must exist before time zero
        import pc_list
        pc_list.write(build, int(speed.get("RATE", 9375)), pc_list.PRESETS[int(speed.get("PRESET", 0))])
    if kind == "eff":                           # the ring's traffic from the full M4 simulation
        import ring_traces
        ring_traces.write(build / "ring.hex")
        plus.append(f"+profile={build}/ring.hex")
    if kind == "m4":
        import m4
        m4.write_mem(build / "mem.hex", **({"small": True} if os.environ.get("SMALL") else {}))
        plus += [f"+y={build}/y.hex", f"+mem={build}/mem.hex", f"+slice={build}/slice.json"]
        if hasattr(m4, "write_res"):            # experts that stay in HBM
            m4.write_res(build / "res.hex")
            plus.append(f"+res={build}/res.hex")
        (build / "slice.json").unlink(missing_ok=True)
    for old in build.glob("*.trace"):           # the tests read the one that is there
        old.unlink()
    xml = build / "results.xml"
    r.test(hdl_toplevel=top, test_module=module, build_dir=build, extra_env=env, plusargs=plus, results_xml=str(xml))
    n, failed = get_results(xml)
    if kind == "m4" and not failed:             # results of test_m4.py and the totals of the HBM side, without the traces
        file = out / "hbm_m4.json"
        old = json.loads(file.read_text()) if file.exists() else {}
        runs = [{k: v for k, v in e.items() if k != "trace"} for e in json.loads((build / f"{result}.json").read_text())]
        hbm = json.loads((build / "slice.json").read_text())
        gbs = {k: round(hbm[f"words_{k}"] * 256 / hbm["cycles"], 1) for k in ("written", "read", "attention")}
        old[result] = dict(m4=runs, hbm=hbm, hbm_gbs=gbs)
        file.write_text(json.dumps(old, indent=1))
    print(f"{result}: {n} tests, {failed} failed")
    sys.exit(failed != 0 or n == 0)


main()

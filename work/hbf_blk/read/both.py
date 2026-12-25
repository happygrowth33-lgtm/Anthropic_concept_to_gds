"""Random mixes, jobs, arbitrary tables, settings, resets, then a reset in every step: both kinds with one simulator."""
import os, subprocess, sys
rc = 0
for case, kind in (("any_mix|jobs|any_tables|settings_in|resets", "blk"), (".", "reset")):
    rc |= subprocess.run([sys.executable, "tb/hbf_blk/run.py", kind, "PL_LG=4"], env=os.environ | {"KEEP": "1", "SEED": "1", "CASE": case}).returncode
sys.exit(rc)

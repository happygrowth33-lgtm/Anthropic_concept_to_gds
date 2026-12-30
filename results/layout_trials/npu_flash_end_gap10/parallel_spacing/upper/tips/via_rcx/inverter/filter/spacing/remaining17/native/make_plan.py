"""Run the block's actual pin-list generator, stopping before physical placement."""
from pathlib import Path
import sys,shutil,subprocess
if not __debug__:raise SystemExit(2)
src,dest=map(Path,sys.argv[1:])
src=src.resolve()
dest.mkdir(exist_ok=True)
p=dest/'pins';p.mkdir(exist_ok=True)
target=p/'npu_flash_end.txt'
code=(src/'npu_flash_end_pins.tcl').read_text()
commands,ending=code.split('source /proj/flow/pins_window.tcl')
assert ending.strip()=='joints_place' and commands.strip().endswith('close $f')
cmd=commands.replace('/tmp/npu_flash_end_pins.txt',str(target)).replace('/proj/flow/npu_edge_pins.tcl',str(src/'npu_edge_pins.tcl'))
assert '/proj/' not in cmd
tcl=dest/'emit.tcl'
tcl.write_text(cmd)
subprocess.run(['tclsh',tcl],check=True)
shutil.copyfile(src/'pin_sides.py',dest/'pin_sides.py')
print('PIN WINDOWS',len(target.read_text().splitlines()))

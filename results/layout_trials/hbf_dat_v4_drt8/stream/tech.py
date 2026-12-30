"""Create the ORFS ASAP7 RVT layer map with just the four used SRAM views."""
from pathlib import Path
from xml.etree import ElementTree as ET
import sys

RAMS = ('ram2p_2048x128','ram2p_256x14','ram2p_256x29','ram2p_64x64m')
ASAP7 = '/OpenROAD-flow-scripts/flow/platforms/asap7'
TECH = ASAP7 + '/lef/asap7_tech_1x_201209.lef'
SC = ASAP7 + '/lef/asap7sc7p5t_28_R_1x_220121a.lef'

def generate(source, target):
    xml = source.read_text()
    old = '<lef-files>./platforms/asap7/lef/asap7_tech_1x_201209.lef</lef-files>'
    assert xml.count(old) == 1
    inputs = [TECH, SC] + ['/rams/'+name+'.lef' for name in RAMS]
    new = xml.replace(old, ''.join(f'<lef-files>{s}</lef-files>' for s in inputs))
    tree = ET.fromstring(new)
    assert [node.text for node in tree.iter('lef-files')] == inputs
    assert tree.findtext('dbu') == '0.00025'
    target.write_text(new)

if __name__=='__main__':
    generate(*map(Path, sys.argv[1:]))

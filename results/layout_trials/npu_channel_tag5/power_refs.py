"""Append placed child M8 power ports to the channel's signal LEFs."""
import json
import sys
from collections import defaultdict
from pathlib import Path

folder = Path(sys.argv[1])
power = folder/'power'
stats = {}
for name in ('npu_strip', 'npu_flash_end'):
    leaf = name+'.txt'
    data = (power/leaf).read_text().splitlines()
    def signals(lines):
        return sorted(s for s in lines if s.startswith(('PORT ', 'SIZE ')))
    assert signals(data) == signals((folder/leaf).read_text().splitlines())
    groups=defaultdict(list)
    for row in data:
        if not row.startswith(('POWER ','GROUND ')):
            continue
        kind,pin,direction,layer,*raw=row.split()
        assert (kind,pin) in [('POWER','VDD'),('GROUND','VSS')] and direction=='INOUT' and layer=='M8'
        x0,y0,x1,y1=map(int,raw)
        assert x0<x1 and y0<y1
        groups[pin,y0,y1].append((x0,x1))
    s=(folder/(name+'.lef')).read_text()
    suffix='END '+name+'\nEND LIBRARY\n'
    assert s.endswith(suffix)
    output=[s[:-len(suffix)].rstrip()]
    rails=[]
    for pin,kind in [('VDD','POWER'),('VSS','GROUND')]:
        output.extend(['  PIN '+pin,'    DIRECTION INOUT ;','    USE '+kind+' ;'])
        for (net,lo,hi), boxes in sorted(groups.items()):
            if net!=pin:
                continue
            # Some ports contain narrow rectangles at both ends, wholly
            # inside one wider stripe. Collapse only this exact redundancy.
            left, right = min(x for x,y in boxes),max(y for x,y in boxes)
            assert (left,right) in boxes
            row=(left,lo,right,hi)
            coords=' '.join(f'{z/1000:.3f}' for z in row)
            output.extend(['    PORT','      LAYER M8 ;',f'        RECT  {coords} ;','    END'])
            rails.append([pin,*row])
        output.append('  END '+pin)
    assert len(rails)=={'npu_strip':3053,'npu_flash_end':623}[name]
    output.append(suffix.rstrip())
    (power/(name+'.lef')).write_text('\n'.join(output)+'\n')
    (power/(name+'.rails')).write_text(''.join(' '.join(map(str,row))+'\n' for row in rails))
    stats[name]={'supply_boxes':sum(map(len,groups.values())), 'M8_stripes':len(rails),
                 'same_signal_geometry':True, 'VDD':sum(net=='VDD' for net,*r in rails),
                 'VSS':sum(net=='VSS' for net,*r in rails)}
print(stats)
(power/'supply_pins.json').write_text(json.dumps(stats,indent=2)+'\n')

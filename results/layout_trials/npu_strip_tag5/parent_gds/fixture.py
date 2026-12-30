"""Extract both actual placements and clock pairs from the archived routed DEF, without wires."""
from pathlib import Path
import sys


def fixture(source,target):
    instances=[]
    nets=[]
    with source.open() as f:
        header=[next(f) for _ in range(6)]
        for line in f:
            if line.startswith('COMPONENTS '):break
        for line in f:
            if line.startswith('END COMPONENTS'):break
            if line.split()[2] in ('mac_tile_fp4_core','npu_spine'):instances.append(line)
        for line in f:
            if line.startswith('NETS '):break
        for line in f:
            if line.startswith('    - ck_t\\['):
                nets.append(line.partition(' + USE')[0]+' + USE SIGNAL ;\n')
                if len(nets)==2:break
    assert len(nets)==2 and len(instances)==3
    assert sum(' FS ;' in x for x in instances)==1
    target.write_text(''.join(header+['COMPONENTS 3 ;\n']+instances+['END COMPONENTS\nNETS 2 ;\n']+nets+['END NETS\nEND DESIGN\n']))


if __name__=='__main__':fixture(*map(Path,sys.argv[1:]))

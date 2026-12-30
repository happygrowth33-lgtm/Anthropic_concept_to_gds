"""Validate saved comparison checkpoints without treating a running test as passed."""
from pathlib import Path
from collections import Counter
import gzip
import re
import sys
import json
import hashlib

dest = Path(__file__).resolve().parent / 'measured/ten'


def fingerprint(f):
    with f.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def audit(job, tree):
    lineage = json.loads((dest/'lineage.json').read_text())
    assert job.name == lineage['before'] and tree.name == job.name+'.read'
    s = Path('rtl/weight_stage_ctl.sv')
    assert json.loads((job/'sources.json').read_text()) == {str(s):fingerprint(s)}
    # The project's normal small() step drops the compilation tree after success.
    # Keep the exact wrapper and instance tables recorded when the engine finished.
    def evidence(src,archive):
        if src.exists():
            return src.read_text()
        assert (tree/'differ_tests').is_file()
        raw = gzip.decompress((dest/archive).read_bytes())
        if src==tree/s:
            expected=json.loads((dest/'engine_progress.json').read_text())
            assert hashlib.sha256(raw).hexdigest()==expected['wrapper_sha256']
        return raw.decode()
    wrapper = evidence(tree/s,'engine_wrapper.sv.gz')
    rtl = s.read_text().replace('module weight_stage_ctl #(', 'module weight_stage_ctl_rtl #(', 1)
    # gate_test.py wraps the source through endmodule. The file directive follows the generated module.
    module,tail = rtl.rsplit('endmodule',1)
    assert tail.strip()==chr(96)+'default_nettype wire'
    assert wrapper.startswith(module+'endmodule\n')
    il = '1_1_yosys_canonicalize.rtlil'
    assert fingerprint(job/'results/asap7/weight_stage_ctl/base'/il) == lineage['common'][il]
    assert 'running test_speed.speed (1/1)' in (tree/'log.txt').read_text()
    syms = evidence(tree/'build/speed/Vtop__Syms.h','engine_modules.h.gz')
    channels = re.findall(r'Vtop_npu_mid_core__N4\s+TOP__tb_engine__DOT__dut__DOT__ch__BRA__(\d+)__KET__',syms)
    assert channels == ['0','1','2','3']
    assert evidence(tree/'build/speed/Vtop_npu_mid_core__N4.h','engine_mid.h.gz').count('__PVT__u_stage__DOT__rd_n;')==1
    slots = [int(n) for n in re.findall(r'\$fdisplay\(rd_f, "m (\d+) %h"',wrapper)]
    assert slots == list(range(95))
    test = tree/'differ_tests'
    live = not test.is_file()
    src = tree/'differ' if live else test
    raw = src.read_bytes()
    assert raw.endswith(b'\n') and raw.startswith(b'c 1024\n')
    seen = Counter()
    differences = []
    masks = []
    for line in raw.decode().splitlines():
        fields = line.split()
        if fields[0]=='d':
            assert len(fields)==6
            differences.append(line)
        elif fields[0]=='c':
            assert len(fields)==2 and not masks
            tick = int(fields[1])
            masks = list(reversed(slots))
        elif fields[0]=='m':
            assert len(fields)==3 and masks.pop()==int(fields[1])
            assert int(fields[2],16)>=0
            if not masks:
                seen[tick]+=1
        else:
            raise ValueError(line)
    assert not masks and seen
    last = max(seen)
    regular = 1024
    while regular <= last:
        assert seen[regular] == len(channels) or (not live and regular==last and seen[regular]==2*len(channels))
        regular *= 2
    assert seen[last] in (4,8) and (not live or last==regular//2)
    if live:
        assert (job.with_suffix('.read')/'state').read_text().startswith('run:read')
        assert not (tree/'differ_tests').exists()
    proof = dict(scope='Only the comparison stream of the speed test at snapshot time. The four channels have the same clock. Do not sum channels or periodic checkpoints.',
        source=src.name,rtl_sha256=fingerprint(s),rtlil_sha256=lineage['common'][il],
        wrapper_sha256=hashlib.sha256(wrapper.encode()).hexdigest(),stream_sha256=hashlib.sha256(raw).hexdigest(),channels=len(channels),slots=len(slots),
        clock_samples=last,checkpoints=seen,differences=len(differences),directed_stream_finalized=not live)
    (dest/'engine_progress.json').write_text(json.dumps(proof,indent=2)+'\n')
    (dest/'engine_progress.txt.gz').write_bytes(gzip.compress(raw,mtime=0))
    print('Channels',len(channels),'clock samples',last,'differences',len(differences),'finalized',not live)


if __name__=='__main__':
    audit(*map(Path,sys.argv[1:]))

"""Audit the completed directed part of gate_test.py --read without claiming random coverage."""
from pathlib import Path
import hashlib
import csv
import json
import re
import sys

dest=Path(__file__).resolve().parent/'measured'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def run(job,build):
    assert build.name==job.name+'.read' and job.name=='hbf_dat_asap7_1000_cg_v4'
    rtlil=job/'results/asap7/hbf_dat/base/1_1_yosys_canonicalize.rtlil'
    rtl_digest=sha(rtlil)
    assert rtl_digest.startswith('a32128dbeb31')
    sources=json.loads((job/'sources.json').read_text())
    assert len(sources)==17 and all(sha(Path(p))==v for p,v in sources.items())
    logs=(build/'log.txt').read_text(errors='replace')
    assert re.findall(r'TESTS=(\d+) PASS=(\d+) FAIL=(\d+) SKIP=(\d+)',logs)==[('19','19','0','0')]
    names=re.findall(r'cocotb\.regression\s+running (test_hbf_wr\.\w+) \((\d+)/19\)',logs)
    ends=re.findall(r'([\d.]+)ns INFO\s+cocotb\.regression\s+(test_hbf_wr\.\w+) passed',logs)
    assert len(names)==len(ends)==len(set(n for n,i in names))==19
    assert [int(i) for n,i in names]==list(range(1,20))
    assert [n for n,i in names]==[n for _,n in ends]
    lines=(build/'differ_tests').read_text().splitlines()
    clocks=max(int(l.split()[1]) for l in lines if l.startswith('c '))
    mismatch=[l for l in lines if l.startswith('d ')]
    masks={int(l.split()[1]) for l in lines if l.startswith('m ')}
    assert clocks>=1000 and not mismatch
    summary=dict(job=job.name,rtlil_sha256=rtl_digest,files_matching_rtl=len(sources),
                 test=json.loads((job.parent.parent/'jobs'/(build.name+'.json')).read_text())['kv']['SIM'].split('--read -- ')[1],
                 tests=len(names),passed=len(ends),failed=0,skipped=0,clock_samples=clocks,
                 comparison_slots=len(masks),directed_mismatches=len(mismatch),
                 differ_tests_sha256=sha(build/'differ_tests'),bench_log_sha256=sha(build/'log.txt'),
                 scope='Directed tests on the canonical read of v4. Random input results are tracked separately.')
    with (dest/'read_directed.csv').open('w') as f:
        writer=csv.writer(f,lineterminator='\n')
        writer.writerow(['index','bench','status','sim_end_ns'])
        for i,(t,n) in enumerate(ends,1):writer.writerow([i,n,'PASS',t])
    (dest/'read_directed.json').write_text(json.dumps(summary,indent=2)+'\n')
    (dest/'read_directed.log').write_text('\n'.join(l for l in logs.splitlines() if 'cocotb.regression' in l or 'TESTS=' in l)+'\n')
    print(summary)


if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))

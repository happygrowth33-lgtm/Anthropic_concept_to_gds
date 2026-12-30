"""Check the simulation counters against retained raw streams for the current RTLIL."""
import hashlib
import json
from collections import defaultdict
from pathlib import Path
import sys

output=Path(__file__).resolve().parent/'measured'
original=json.loads((output/'read_directed.json').read_text())
job, build=map(Path,sys.argv[1:])
name=job.name
assert name=='hbf_dat_asap7_1000_cg_v4' and build.name==name+'.read'
verify=job.with_name(name+'.read')
assert (verify/'state').read_text().split()[0]=='done'
report=json.loads((verify/'read.json').read_text())


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def sample(path):
    clock=0
    mask=defaultdict(int)
    diff=0
    for line in path.read_text().splitlines():
        parts=line.split()
        if parts[:1]==['c']:
            clock=max(clock,int(parts[1]))
        if parts[:1]==['m']:
            mask[int(parts[1])]|=int(parts[2],16)
        if parts[:1]==['d']:
            diff+=1
    return clock,mask,diff


rtl=job/'results/asap7/hbf_dat/base/1_1_yosys_canonicalize.rtlil'
assert report['read'][name]==sha(rtl)[:12]==original['rtlil_sha256'][:12]
assert sha(build/'differ_tests')==original['differ_tests_sha256']
assert sha(build/'log.txt')==original['bench_log_sha256']
sources=json.loads((job/'sources.json').read_text())
assert len(sources)==17 and all(sha(Path(p))==h and sha(job/'src'/p)==h for p,h in sources.items())
assert report['tests']==report['passed']==original['passed']==19
assert report['failed']==0 and not report['failed_tests']
assert original['skipped']==0
clock, mask, mismatches=sample(build/'differ_tests')
random_clock, random_mask, random_mismatches=sample(build/'differ')
r=report['random']
assert report['clocks']==clock==original['clock_samples']==801268
assert mismatches==len(report['differences'])==0 and report['equal'] is True
assert r['built'] and r['clocks']==random_clock and 1000<=random_clock<=1000000
assert (random_mismatches>0)==bool(r['differences'])
regs=report['registers']
# gate_test.compare orders named registers first, then outputs and array words.
# Count only the register subset when reproducing gate_test.differences.
assert set(mask)==set(random_mask)==set(range(len(mask))) and len(mask)>=regs
old=sum(mask[i].bit_count() for i in range(regs))
both=sum((mask[i]|random_mask[i]).bit_count() for i in range(regs))
assert old==report['bits_seen_at_0_and_1'] and both==report['bits_seen_at_0_and_1_with_random']
assert old<=both<=report['bits']
stationary=sum(not (mask[i]|random_mask[i]) for i in range(regs))
assert stationary==len(report['registers_that_never_moved_with_random'])
summary=dict(job=name,rtlil_sha256=sha(rtl),files_verified=len(sources),directed_passed=report['passed'],
             directed_clocks=clock,random_clocks=random_clock,combined_clocks=clock+random_clock,
             random_input_ceiling=1000000,random_cpu_budget_s=120,directed_mismatches=mismatches,
             random_mismatch_records=random_mismatches,random_distinct_differences=len(r['differences']),
             observed_registers=regs,comparison_slots=len(mask),never_moved_after_both=stationary,observed_bits=report['bits'],
             bits_seen_both_values_directed=old,bits_seen_both_values_combined=both,
             extra_bits_seen_both_values=both-old,read_report_sha256=sha(verify/'read.json'),
             random_trace_sha256=sha(build/'differ'),x_read_at_count=len(report['x_read_at']),
             scope='Functional RTL vs synthesis front-end comparisons only. Directed and randomized clocks are separate runs. Toggling alone does not establish functional coverage.')
(output/'read_complete.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary))

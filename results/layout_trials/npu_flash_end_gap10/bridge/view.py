"""Self-contained viewer for the measured DEF signal centerlines and PDN geometry."""
import csv
import hashlib
import json
import sys
from pathlib import Path

def render(d,target):
    report=json.loads((d/'connectivity.json').read_text())
    drc=json.loads((d/'drc.json').read_text())
    assert drc['rules_checked']==266 and drc['violations']==0 and drc['windows']==22
    assert report['fixed_nets']==3007 and not report['unconnected_targets'] and not report['shorts']
    assert hashlib.sha256((d/'routes.tsv').read_bytes()).hexdigest()==report['sha256']['routes.tsv']
    def records(name):
        with (d/name).open() as f:
            yield from csv.reader(f,delimiter='\t')
    routes=[[r[0].replace('\\',''),*map(int,r[1:6]),r[6]] for r in list(records('routes.tsv'))[1:]]
    rails=[[r[0],r[1],*map(int,r[2:])] for r in records('rails.tsv') if r[1] in ('M5','M6','M7')]
    assert len(routes)==3007 and len(rails)==552
    payload=json.dumps([sorted(routes,key=lambda v:v[1]),rails],separators=(',',':')).replace('<',r'\u003c')
    page=Path(__file__).with_name('viewer.html').read_text()
    assert page.count('/*LAYOUT*/')==1
    target.write_text(page.replace('/*LAYOUT*/',payload))

if __name__=='__main__':render(*map(Path,sys.argv[1:]))

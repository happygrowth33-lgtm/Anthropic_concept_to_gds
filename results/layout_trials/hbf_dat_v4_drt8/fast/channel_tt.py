"""Compare the full TT transition report against Short2 after fresh parasitic extraction."""
from pathlib import Path
import hashlib,json,re,sys


def pin_map(fix,tag):
    nets=json.loads((fix/'fast/measured'/(tag+'-geometry.json')).read_text())['nets']
    pins={p['net']:p['pin'] for p in json.loads((fix/'setup/measured/slews.json').read_text())['pins'] if p['net'] in nets}
    assert len(pins)==12 and all(re.fullmatch(r'[\w.$/\[\]]+',v) for v in pins.values())
    pins['net30864']='wire30865/A'
    return pins


def prepare(fix,tag,original,dest):
    p=pin_map(fix,tag)
    code=['set track_pins {']+[f'  {n} {{{v}}}' for n,v in p.items()]
    code.append(r'''}
foreach {n name} $track_pins {
    set p [get_pins -quiet $name]
    if {[llength $p]!=1} {
        set p [get_pins -quiet [string map [list {[} {\[} {]} {\]}] $name]]
    }
    if {[llength $p]==1} {
        puts "CHANNEL_SLEW $n [get_property $p slew_max]"
    } else {
        puts "CHANNEL_NO_PIN $n"
    }
}''')
    prefix='puts "NEGATIVE_INTERNAL_PATHS"'
    s=original.read_text()
    assert s.count(prefix)==1
    dest.write_text(s.replace(prefix,'\n'.join(code)+'\n'+prefix))


def inputs(d):
    return {p:h for h,p in (row.split('  ',1) for row in (d/'inputs.sha').read_text().splitlines()) if p.endswith(('.lib','.gz','.sdc','signoff.tcl','busy.tcl'))}


def metrics(d):
    t=(d/'run.log').read_text()
    assert t.count('CORNER_DONE')==1 and 'Found 805 unannotated drivers.' in t and 'Found 0 partially unannotated drivers.' in t
    m={k:float(v) for k,v in re.findall(r'^SIGNOFF asap7 hbf_dat TT (\S+) ([-.\d]+)$',t,re.M)}
    bad={k:float(v) for k,v in re.findall(r'^OVER slew (\S+) +[\d.]+ +([\d.]+) +[-.\d]+ \(VIOLATED\)',t,re.M)}
    assert len(bad)==m['slew_violations'] and m['check_ps']==1000
    return t,m,bad


def compare(fix,tag,old,new):
    assert inputs(old)==inputs(new)
    _,base,before=metrics(old)
    t,trial,after=metrics(new)
    assert base['slew_violations']==197
    observed={k:float(v) for k,v in re.findall(r'^CHANNEL_SLEW (\S+) ([\d.]+)$',t,re.M)}
    monitored=pin_map(fix,tag)
    recheck={}
    for n,p in monitored.items():
        if n!='net30864':assert p in before
        if n in observed:assert (p in after)==(observed[n]>320)
        recheck[n]=dict(pin=p,short2_ps=before.get(p,156.834045),trial_ps=observed.get(n,after.get(p)),over_limit=p in after)
    result=dict(approved=False,scope='Full re-extraction on the locally checked layout. TT only. The counts use the full STA violations table. Unavailable direct pin queries are null.',tag=tag,
                short2=base,trial=trial,routes=recheck,cleared=sorted(before.keys()-after.keys()),added=sorted(after.keys()-before.keys()),
                log_sha256=hashlib.sha256(t.encode()).hexdigest())
    (fix/'fast/measured'/(tag+'-tt.json')).write_text(json.dumps(result,indent=2)+'\n')
    print('CHANNEL MEASURED',tag,trial['slew_violations'],trial['setup_reg_ps'],trial['hold_reg_wns_ps'],len(observed))


if __name__=='__main__':
    op,fix,tag,a,b=sys.argv[1:]
    {'prepare':prepare,'compare':compare}[op](Path(fix),tag,Path(a),Path(b))

"""Count individual reported slew violations and their distinct physical nets at SS."""
from pathlib import Path
from collections import Counter,defaultdict
from decimal import Decimal
import re,sys,hashlib,json,csv
if not __debug__:raise RuntimeError()
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def clean(v):
    return v.replace('\\[','[').replace('\\]',']')
def units(v):
    return v.split('_ASAP7')[0]
def route_ports(path):
    cells={};ports={};nets={}
    section=''
    with path.open() as f:
        for line in f:
            if line.startswith('COMPONENTS '):section='cells';continue
            if line.startswith('END COMPONENTS'):section='';continue
            if line.startswith('NETS '):section='nets';continue
            if line.startswith('END NETS'):break
            if section=='cells' and line.startswith('    - '):
                _,inst,master=line.split(maxsplit=3)[:3]
                inst=clean(inst)
                assert inst not in cells
                cells[inst]=master
            if section!='nets':continue
            if line.startswith('    - '):
                net=clean(line.split(maxsplit=3)[1])
                assert net not in nets
                nets[net]=[]
                header=True
            if not header:continue
            head=line.split('+',1)[0]
            if '+' in line:header=False
            for raw,port in re.findall(r'\( (\S+) (\S+) \)',head):
                inst,pin=clean(raw),clean(port)
                ref=inst+'/'+pin
                assert ref not in ports
                ports[ref]=net
                nets[net].append(ref)
    assert len(cells)==358761 and len(nets)==29430
    return cells,ports,nets
def run(folder,phys,out,rtl):
    cells,ports,nets=route_ports(phys/'6_final.def')
    file=folder/'SS/signoff_SS.txt'
    raw=file.read_text()
    rows=re.findall(r'^OVER slew (\S+)\s+([.\d]+)\s+([.\d]+)\s+(-?[.\d]+) \(VIOLATED\)',raw,re.M)
    count,=re.findall(r'^SIGNOFF asap7 npu_flash_end SS slew_violations (\d+)$',raw,re.M)
    assert len(rows)==int(count)==len({r[0] for r in rows})
    data=[];classes=Counter();by_net=defaultdict(list);skipped=[]
    for ref,limit,slew,slack in rows:
        if ref not in ports:
            skipped.append(ref);continue
        net=ports[ref]
        inst,pin=ref.rsplit('/',1)
        family=units(cells[inst])
        classes[family]+=1
        assert Decimal(slew)>=Decimal(limit) and Decimal(slack)<=0
        data.append([ref,net,family,pin,limit,slew,slack])
        by_net[net].append((Decimal(slew),ref))
    assert sorted(skipped)==['u_link/r_resp[0]','u_link/r_resp[1]']
    assert re.search(r'npu_link_host\s+u_link\s*\(\.r_resp\(\)',rtl.read_text())
    netlist=(phys/'6_final.v').read_text()
    dangling,=re.findall(r'\.r_resp\(\{([^}]+)\}\)',netlist)
    names=[p.strip() for p in dangling.split(',')]
    assert names==[f'_NC{i}' for i in range(5,17)]
    for name in names:
        assert f'wire {name};' in netlist and len(re.findall(r'\b'+name+r'\b',netlist))==2
    for ref,limit,slew,slack in rows:
        if ref in skipped:
            inst,pin=ref.rsplit('/',1)
            classes[cells[inst]]+=1
            data.append([ref,'',cells[inst],pin,limit,slew,slack])
    assert len(data)==2336
    report=[]
    histogram=Counter()
    for net,items in by_net.items():
        value,ref=max(items)
        histogram[len(items)]+=1
        refs=nets[net]
        assert all(r in refs for _,r in items)
        report.append([net,len(items),value,ref,len(refs),' '.join(refs)])
    report.sort(key=lambda v:(-v[2],v[0]))
    for name,head,table in [('ss-pins',['pin','net','cell','terminal','limit_ps','slew_ps','slack_ps'],data),
                            ('ss-nets',['net','violation_count','worst_ps','worst_pin','terminals','connected_pins'],report)]:
        with (out/(name+'.csv')).open('w',newline='') as fp:
            w=csv.writer(fp,lineterminator='\n');w.writerow(head);w.writerows(table)
    critical,=re.findall(r'^Startpoint: u_link \([^\n]*\)\nEndpoint: _14340_ \([^\n]*\)([\s\S]*?^\s+-428.1\s+slack \(VIOLATED\))',raw,re.M)
    assert 'u_link/xs[37]' in critical and '_14340_/ENA' in critical
    assert '1017.8 2087.2' in critical and '2637.9   data arrival time' in critical and '2209.7   data required time' in critical
    assert ports['u_link/xs[37]']!=ports['_14340_/ENA']
    values=dict(slew_violations=len(rows),unconnected_output_pins=sorted(skipped),connected_slew_markers=len(rows)-len(skipped),rtl_sha256=sha(rtl),affected_nets=len(by_net),pins_per_net=histogram,
          by_master=dict(classes.most_common()),max_ps=str(report[0][2]),worst_net=report[0][0],
          bridge_neighborhood={n:len(by_net.get(n,())) for n in ('r_pl_data[89]','r_pl_data[90]','r_pl_data[91]')},
          critical_setup={'from':'u_link/xs[37]','to':'_14340_/ENA','type':'clock gating check',
              'arrival_ps':2637.9,'required_ps':2209.7,'slack_ps':-428.1,'link_clock_to_output_ps':1017.8},
          design=sha(phys/'6_final.def'),signoff=sha(file),approved=False)
    (out/'ss.json').write_text(json.dumps(values,indent=2)+'\n')
    print('SS_LINKED',len(rows),len(report),histogram,classes.most_common(6))
if __name__=='__main__':run(*map(Path,sys.argv[1:]))

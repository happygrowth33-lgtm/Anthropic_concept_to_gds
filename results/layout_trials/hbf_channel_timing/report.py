"""Audit TT trials from OpenROAD logs and measured coordinates without rerunning P&R."""
from pathlib import Path
import json,csv,re,sys
from collections import defaultdict
def search(pattern,text):
 m=re.search(pattern,text,re.M)
 assert m,pattern
 return m[1]
def load_paths(section):
 rows=[]
 for rr in section.split('Startpoint: ')[1:]:
  rows.append(dict(start=rr.split()[0],end=rr.split('Endpoint: ')[1].split()[0],slack_ps=float(search(r'(-?\d+\.\d+)\s+slack \(',rr))))
 return sorted(rows,key=lambda r:r['slack_ps'])
def sta(file,stage):
 log=file.read_text()
 assert 'TIMING_DONE '+stage+'\n' in log and '[ERROR' not in log
 sections=dict(re.findall(r'^SECTION (\w+)(.*?)(?=^SECTION |^TIMING_DONE)',log,re.S|re.M))
 assert set(sections)=={'floating','all_max','all_min','reset','parity','boot'}
 result={}
 for label,d in [('setup','max'),('hold','min')]:
  sec=sections['all_'+d]
  w=float(search(r'^worst slack '+d+r' ([-\d.]+)',sec));tns=float(search(r'^tns '+d+r' ([-\d.]+)',sec))
  paths=load_paths(sec)
  assert abs(paths[0]['slack_ps']-w)<.0002
  result[label]={'worst_ps':w,'tns_ps':tns,'worst_path':paths[0],'negative_paths_shown':[p for p in paths if p['slack_ps']<0]}
 for key,pattern in [('reset','u_channel.u_rst_mgt/'),('parity','u_sbreg.u_mux.t_par[1]'),('boot','u_channel.u_boot')]:
  found=[p for p in load_paths(sections[key]) if p['end'].startswith(pattern)]
  assert found,(key,file)
  result[key]=found[0]
 return result
def measure(root):
 d=root/'3_place-cone'
 nets=defaultdict(list)
 for row in csv.DictReader((d/'terminals.tsv').open(),delimiter='\t'):
  nets[row['net']].append(row)
 gates=set('_%d_'%i for i in range(25671,25680))
 ns={k:v for k,v in nets.items() if any(p['instance'] in gates for p in v)}
 core={k for k,v in ns.items() if all(p['instance'] in gates for p in v)}
 assert len(ns)==19 and len(core)==8
 base={k:sum(max(a)-min(a) for a in [[int(p[axis]) for p in v] for axis in ('x','y')]) for k,v in ns.items()}
 def hpwl(spans):
  assert spans.keys()==base.keys()
  return {'all_19_nm':sum(spans.values()),'internal_8_nm':sum(spans[k] for k in core),'longest_internal_nm':max(spans[k] for k in core)}
 rpt={'scope':'Placed TT estimates using the same constraints and long-wire RC. Two provisional child timing models. No routed or extracted timing.',
      'resized':sta(root/'3_4_place_resized-timing/log','3_4_place_resized'),'placed':sta(root/'3_place-timing/log','3_place')}
 rpt['placed']['hpwl']=hpwl(base)
 assert abs(rpt['resized']['setup']['worst_ps']+195.64)<.01
 assert abs(rpt['placed']['setup']['worst_ps']+167.48)<.01
 for case in ['move','size','both']:
  path=root/('3_place-'+case);f=path/'log'
  if not (path/'done').exists():continue
  data=sta(f,'3_place')
  log=f.read_text()
  seen=re.findall('^VERIFIED (\\S+)',log,re.M)
  assert len(seen)==(8 if case=='size' else 9) and set(seen)<=gates
  spans={k:int(v) for k,v in re.findall(r'^SPAN (\S+) (\d+)$',log,re.M)}
  data['hpwl']=hpwl(spans);data['changed_gates']=len(seen)
  data['parity_delta_ps']=round(data['parity']['slack_ps']-rpt['placed']['parity']['slack_ps'],4)
  data['placement_checked']=False
  rpt[case]=data
 check=root/'3_place-check'
 if (check/'done').exists():
  log=(check/'log').read_text()
  assert 'CHECK_DONE 3_place' in log and 'PLACEMENT_CHECK 0\n' in log
  assert (check/'changes.tsv').read_bytes()==(root/'3_place-move/changes.tsv').read_bytes()
  rail={}
  for k,n,c,p in re.findall(r'^SUPPLY (\w+) unbound_pins=(\d+) affected_cells=(\d+) checked_pins=(\d+)',log,re.M):
   rail[k]=dict(unbound_pins=int(n),affected_cells=int(c),checked_pins=int(p))
  assert rail['before']['affected_cells']==536 and rail['after']==dict(unbound_pins=0,affected_cells=0,checked_pins=143736)
  rpt['movement_check']=dict(placement_errors=0,supplies=rail,scope='OpenDB terminal bindings after global_connect. No IR or detailed connectivity claim.')
  if 'move' in rpt:rpt['move']['placement_checked']=True
 branch=root/'3_place-branch'
 if (branch/'done').exists():
  item=sta(branch/'log','3_place')
  ts=(branch/'log').read_text()
  assert len(re.findall('^VERIFIED ',ts,re.M))==12
  span={k:int(v) for k,v in re.findall(r'^SPAN (\S+) (\d+)$',ts,re.M)}
  assert len(span)==26
  item['other_seven_hpwl_nm']=sum(v for k,v in span.items() if k not in base)
  item['hpwl']=hpwl({k:span[k] for k in base})
  item['changed_gates']=12
  verify=root/'3_place-branchcheck'
  item['placement_checked']=False
  if (verify/'done').exists():
   assert (verify/'changes.tsv').read_bytes()==(branch/'changes.tsv').read_bytes()
   checklog=(verify/'log').read_text()
   assert all(s in checklog for s in ['CHECK_DONE 3_place','PLACEMENT_CHECK 0','SUPPLY after unbound_pins=0 affected_cells=0'])
   item['placement_checked']=True
  rpt['branch']=item
 return rpt
if __name__=='__main__':
 result=measure(Path(sys.argv[1]))
 Path(sys.argv[2]).write_text(json.dumps(result,indent=2)+'\n')
 for key,row in result.items():
  if isinstance(row,dict) and 'setup' in row:
   print(key,'WNS',row['setup']['worst_ps'],'TNS',row['setup']['tns_ps'],'min',row['hold']['worst_ps'],'t_par1',row['parity']['slack_ps'])
